#!/usr/bin/env python3
"""Loopback-only synthetic tests for oracle_remote_zip_probe.py."""
from __future__ import annotations

from email.utils import formatdate
import io
import os
from pathlib import Path
import random
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import oracle_remote_zip_probe as probe

ETAG = '"synthetic-v1"'
LAST_MOD = formatdate(0, usegmt=True)
GOOD = "EntisGLS4.07.03/EntisGLS3/GLS3/sample.cpp"


def make_zip(names=None, junk=True):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, payload, mode in names or [(GOOD, b"synthetic source\n", 0o100644)]:
            info = zipfile.ZipInfo(name)
            info.external_attr = mode << 16
            z.writestr(info, payload)
        if junk:
            # Incompressible, unselected payload ensures a range reader cannot
            # accidentally pass by retrieving the entire archive in one block.
            rng = random.Random(13)
            z.writestr("unselected/blob.bin", rng.randbytes(12 * 1024 * 1024), compress_type=zipfile.ZIP_STORED)
    return data.getvalue()


def make_zip_with_fake_eocd_comment():
    archive = bytearray(make_zip(junk=False))
    eocd = archive.rfind(b"PK\x05\x06")
    count = struct.unpack_from("<H", archive, eocd + 10)[0]
    cd_size, cd_off = struct.unpack_from("<II", archive, eocd + 12)
    # This later, EOCD-shaped comment payload has a comment length of zero, so
    # its apparent EOCD also lands exactly at EOF. Its count is plausible but
    # inconsistent with the actual one-record central directory.
    fake = struct.pack("<4sHHHHIIH", b"PK\x05\x06", 0, 0, count + 1, count + 1, cd_size, cd_off, 0)
    comment = b"comment-prefix:" + fake
    archive[eocd + 20:eocd + 22] = len(comment).to_bytes(2, "little")
    archive.extend(comment)
    return bytes(archive)


class QuietServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # Malformed-response tests intentionally close the client early.
        pass


class Server:
    def __init__(self, archive=None, *, mode="ok", validator=ETAG):
        self.archive = archive if archive is not None else make_zip()
        self.mode, self.validator = mode, validator
        self.ranges = []
        self.drop_gets = 0
        owner = self
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def log_message(self, *_): pass
            def send_head(self):
                if owner.mode == "slow-head": time.sleep(0.5)
                self.send_response(302 if owner.mode == "redirect" else 200)
                if owner.mode == "redirect":
                    self.send_header("Location", "/elsewhere")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_header("Content-Length", str(len(owner.archive)))
                if owner.validator:
                    self.send_header("ETag" if owner.validator.startswith('"') else "Last-Modified", owner.validator)
                self.end_headers()
            def do_HEAD(self):
                self.send_head()
            def do_GET(self):
                if owner.drop_gets:
                    owner.drop_gets -= 1
                    self.close_connection = True
                    return
                if owner.mode == "redirect":
                    self.send_response(302); self.send_header("Location", "/elsewhere"); self.send_header("Content-Length", "0"); self.end_headers(); return
                value = self.headers.get("Range", "")
                try:
                    a, b = map(int, value.removeprefix("bytes=").split("-"))
                except Exception:
                    self.send_response(400); self.send_header("Content-Length", "0"); self.end_headers(); return
                owner.ranges.append((a, b))
                body = owner.archive[a:b+1]
                if owner.mode == "slow-headers":
                    headers = (f"HTTP/1.1 206 Partial Content\r\nContent-Length: {len(body)}\r\nContent-Range: bytes {a}-{b}/{len(owner.archive)}\r\nETag: {owner.validator}\r\nConnection: close\r\n\r\n").encode()
                    for byte in headers:
                        self.connection.sendall(bytes((byte,))); time.sleep(0.01)
                    return
                self.send_response(200 if owner.mode == "ignore-range" else 206)
                declared_length = len(body) + (1 if owner.mode == "oversize" else -1 if owner.mode == "bad-content-length" else 0)
                self.send_header("Content-Length", str(declared_length))
                if owner.mode != "bad-content-range":
                    self.send_header("Content-Range", f"bytes {a}-{b}/{len(owner.archive)}")
                else:
                    self.send_header("Content-Range", f"bytes {a+1}-{b}/{len(owner.archive)}")
                if owner.validator:
                    val = '"changed"' if owner.mode == "changed-validator" else owner.validator
                    self.send_header("ETag" if val.startswith('"') else "Last-Modified", val)
                if owner.mode == "encoded": self.send_header("Content-Encoding", "gzip")
                self.end_headers()
                if owner.mode == "slow-body":
                    for offset in range(0, len(body), 4096):
                        self.wfile.write(body[offset:offset + 4096]); self.wfile.flush(); time.sleep(0.01)
                    return
                if owner.mode == "short": self.wfile.write(body[:-1])
                elif owner.mode == "oversize": self.wfile.write(body + b"x")
                else: self.wfile.write(body)
        self.http = QuietServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.http.server_port}/archive.zip"
    def close(self):
        self.http.shutdown(); self.http.server_close(); self.thread.join(timeout=2)


class RangeZipTests(unittest.TestCase):
    def setUp(self):
        self.server = Server()
    def tearDown(self): self.server.close()
    def client(self, **kw): return probe.RemoteZip(self.server.url, **kw)

    def test_fake_eocd_signature_in_comment_directory_and_extraction(self):
        archive = make_zip_with_fake_eocd_comment()
        self.server.close(); self.server = Server(archive)
        directory_client = self.client()
        try:
            directory_client.head()
            self.assertEqual(directory_client.directory()[1], struct.unpack_from("<I", archive, archive.rfind(b"PK\x05\x06") + 12)[0])
            fake_signature = archive.rfind(b"PK\x05\x06")
            self.assertIn(fake_signature, directory_client._comment_signature_offsets)
            self.assertEqual(directory_client.read(fake_signature, 4), b"PK\x05\x06")
            self.assertNotEqual(probe._RangeFile(directory_client).read()[fake_signature:fake_signature + 4], b"PK\x05\x06")
        finally:
            directory_client.close()

        # zipfile independently scans for EOCD signatures, so exercise the full
        # extraction path through the metadata-sanitizing range adapter too.
        extract_client = self.client()
        root = None
        try:
            root, summary = extract_client.extract()
            self.assertEqual((root / GOOD).read_bytes(), b"synthetic source\n")
            self.assertEqual(summary["members"], 1)
        finally:
            extract_client.close()
            if root is not None:
                import shutil; shutil.rmtree(root, ignore_errors=True)

    def test_project_candidates_cover_archive_index_with_bounded_path_only_output(self):
        outside = "EntisGLS4.07.03/Build/Hidden.sln"
        entries = [(outside, b"SOURCE_SECRET_DO_NOT_PRINT", 0o100644)]
        entries.extend((f"elsewhere/project-{index:02d}.vcxproj", b"project source secret", 0o100644)
                       for index in range(40))
        entries.append(("elsewhere/solution.slnx", b"solution source secret", 0o100644))
        esl_object = "Elsewhere/ESL/Include/esl/ESL_OBJECT.H"
        dependency_names = [
            (esl_object, b"esl object payload must not be extracted", 0o100644),
            *[(f"arbitrary/{index:02d}/" + ("深" * 80) + "/" + ("ERITYPES.H" if index % 2 == 0 else "Experi.Inc"),
               b"include payload must not be extracted", 0o100644)
              for index in range(24)],
        ]
        entries.extend(dependency_names)
        archive = make_zip(entries, junk=False)
        self.server.close(); self.server = Server(archive)
        client = self.client()
        root = None
        try:
            root, summary = client.extract()
            report = summary["project_candidates"]
            rendered = "\n".join(report["lines"])
            self.assertEqual((report["count"], report["sln"], report["slnx"], report["vcxproj"]), (42, 1, 1, 40))
            self.assertIn("project_candidate_path=" + outside, rendered)
            self.assertIn("project_candidates_truncated=true", rendered)
            self.assertLessEqual(len(report["lines"]) - 2, probe.MAX_CANDIDATE_PATHS)
            self.assertLessEqual(len((rendered + "\n").encode("utf-8")), probe.MAX_CANDIDATE_OUTPUT)
            self.assertNotIn("SOURCE_SECRET", rendered)
            self.assertNotIn("project source secret", rendered)
            self.assertFalse((root / outside).exists(), "inventory must not extract candidates outside source allowlist")
            self.assertEqual(report["count"], sum(report[key] for key in ("sln", "slnx", "vcxproj")))
            dependencies = summary["dependency_candidates"]
            dependency_rendered = "\n".join(dependencies["lines"])
            self.assertEqual((dependencies["count"], dependencies["truncated"]), (25, True))
            self.assertLessEqual(dependencies["shown"], probe.MAX_DEPENDENCY_CANDIDATE_PATHS)
            self.assertLess(dependencies["shown"], dependencies["count"])
            self.assertEqual((dependencies["eritypes.h"], dependencies["experi.inc"], dependencies["esl_object.h"]), (12, 12, 1))
            self.assertIn("dependency_candidates total=25 shown=", dependency_rendered)
            self.assertIn("esl_object.h=1", dependency_rendered)
            self.assertIn("dependency_candidate_path=Elsewhere/ESL/Include/esl/ESL_OBJECT.H", dependency_rendered)
            self.assertFalse((root / esl_object).exists(), "path-only esl_object.h candidate must remain unextracted")
            self.assertIn("dependency_candidates_truncated=true", dependency_rendered)
            self.assertLessEqual(len(dependencies["lines"]) - 2, probe.MAX_DEPENDENCY_CANDIDATE_PATHS)
            self.assertLessEqual(len((dependency_rendered + "\n").encode("utf-8")),
                                 probe.MAX_DEPENDENCY_CANDIDATE_OUTPUT)
            self.assertFalse(any((root / path).exists() for path, _, _ in dependency_names),
                             "central-directory dependency candidates must remain unextracted")
            self.assertNotIn("include payload", dependency_rendered)
        finally:
            client.close()
            if root is not None:
                import shutil; shutil.rmtree(root, ignore_errors=True)

    def test_metadata_only_runtime_inventory_is_safe_bounded_and_non_extracting(self):
        names = [
            ("Bin/Runtime.EXE", b"runtime payload must not be opened", 0o100644),
            ("Bin/codec.DlL", b"library payload must not be opened", 0o100644),
            ("Setup/installer.exe", b"installer false candidate", 0o100644),
            ("Tools/compiler.exe", b"tool false candidate", 0o100644),
            ("Examples/demo.dll", b"example false candidate", 0o100644),
            ("../unsafe/escape.exe", b"unsafe path must not be displayed", 0o100644),
            ("directory.exe/", b"directory ignored", 0o40755),
            # ZIP external attributes can mark a no-trailing-slash filename as a directory.
            ("directory-attribute.exe", b"directory attribute false candidate", 0o040755),
            ("documentation/readme.txt", b"not a candidate", 0o100644),
        ]
        archive = make_zip(names, junk=False)
        self.server.close(); self.server = Server(archive)
        client = self.client()
        try:
            with mock.patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("member opened")), \
                    mock.patch.object(probe.RemoteZip, "extract", side_effect=AssertionError("archive extraction invoked")):
                summary = client.runtime_inventory()
            rendered = "\n".join(summary["lines"])
            self.assertEqual((summary["count"], summary["exe"], summary["dll"]), (6, 4, 2))
            self.assertEqual(summary["shown"], 5)
            self.assertTrue(summary["truncated"])
            self.assertIn("size=", rendered)
            self.assertIn("compressed_size=", rendered)
            for path in ("Bin/Runtime.EXE", "Bin/codec.DlL", "Setup/installer.exe",
                         "Tools/compiler.exe", "Examples/demo.dll"):
                self.assertIn(path, rendered)
            self.assertNotIn("unsafe/escape", rendered)
            self.assertNotIn("payload", rendered)
            self.assertIn("runtime_candidates_truncated=true", rendered)
            self.assertLessEqual(len((rendered + "\n").encode("utf-8")), probe.MAX_RUNTIME_CANDIDATE_OUTPUT)
            self.assertLessEqual(summary["requests"], probe.MAX_REQUESTS)
            self.assertLessEqual(summary["received_bytes"], probe.MAX_RECEIVED)
            self.assertEqual(sum(end - start + 1 for start, end in self.server.ranges),
                             summary["received_bytes"])
            # The bounded range reader may physically overfetch adjacent payload; only metadata
            # parsing/no member open or decompression is asserted here.
        finally:
            client.close()

    def test_metadata_only_runtime_inventory_reports_exact_zip_declared_sizes(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("Bin/repeated.exe", b"A" * 128, compress_type=zipfile.ZIP_DEFLATED)
            archive.writestr("Bin/incompressible.dll", bytes(range(64)), compress_type=zipfile.ZIP_DEFLATED)
        self.server.close(); self.server = Server(data.getvalue())
        client = self.client()
        try:
            with mock.patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("member opened")), \
                    mock.patch.object(probe.RemoteZip, "extract", side_effect=AssertionError("archive extraction invoked")):
                summary = client.runtime_inventory()
            rows = [line for line in summary["lines"] if line.startswith("runtime_candidate ")]
            self.assertEqual((summary["count"], summary["exe"], summary["dll"], summary["shown"]), (2, 1, 1, 2))
            self.assertEqual(rows, [
                "runtime_candidate suffix=.exe size=128 compressed_size=6 path=Bin/repeated.exe",
                "runtime_candidate suffix=.dll size=64 compressed_size=66 path=Bin/incompressible.dll",
            ])
        finally:
            client.close()

    def test_runtime_inventory_count_cap_is_independent_of_byte_cap(self):
        total = probe.MAX_RUNTIME_CANDIDATES + 7
        infos = []
        for index in range(total):
            suffix = ".exe" if index % 2 == 0 else ".dll"
            info = zipfile.ZipInfo(f"c{index:03d}{suffix}")
            info.file_size = index + 1
            info.compress_size = index + 2
            info.external_attr = 0o100644 << 16
            infos.append(info)

        # Demonstrate that the fixture would fit under the output cap even if
        # every short safe candidate were rendered; only the count cap can trim it.
        exe_count = sum(index % 2 == 0 for index in range(total))
        dll_count = total - exe_count
        all_lines = [f"runtime_candidates total={total} exe={exe_count} dll={dll_count} "
                     f"shown={total} truncated=false"]
        all_lines.extend(
            f"runtime_candidate suffix={'.exe' if index % 2 == 0 else '.dll'} "
            f"size={index + 1} compressed_size={index + 2} path=c{index:03d}{'.exe' if index % 2 == 0 else '.dll'}"
            for index in range(total)
        )
        self.assertLessEqual(len(("\n".join(all_lines) + "\n").encode("utf-8")),
                             probe.MAX_RUNTIME_CANDIDATE_OUTPUT)

        summary = probe._runtime_candidates(infos)
        again = probe._runtime_candidates(infos)
        self.assertEqual(summary, again)
        self.assertEqual((summary["count"], summary["exe"], summary["dll"]), (total, exe_count, dll_count))
        self.assertEqual(summary["shown"], probe.MAX_RUNTIME_CANDIDATES)
        self.assertTrue(summary["truncated"])
        self.assertEqual(summary["lines"][0],
                         f"runtime_candidates total={total} exe={exe_count} dll={dll_count} "
                         f"shown={probe.MAX_RUNTIME_CANDIDATES} truncated=true")
        self.assertEqual(summary["lines"][-1], "runtime_candidates_truncated=true")
        rendered_rows = summary["lines"][1:-1]
        self.assertEqual(len(rendered_rows), probe.MAX_RUNTIME_CANDIDATES)
        self.assertEqual([row.rsplit("path=", 1)[1] for row in rendered_rows],
                         [info.filename for info in infos[:probe.MAX_RUNTIME_CANDIDATES]])

    def test_runtime_inventory_skips_dos_directory_attribute(self):
        info = zipfile.ZipInfo("dos-directory.dll")
        info.file_size = info.compress_size = 0
        info.external_attr = 0x10  # DOS directory attribute, no trailing slash
        summary = probe._runtime_candidates([info])
        self.assertEqual((summary["count"], summary["dll"], summary["shown"]), (0, 0, 0))

    def test_runtime_inventory_candidate_and_byte_caps_truncate_deterministically(self):
        entries = [(f"{'nested/' * 14}candidate-{index:03d}-{'x' * 90}.EXE", b"x", 0o100644)
                   for index in range(probe.MAX_RUNTIME_CANDIDATES + 10)]
        # Build metadata-bearing ZipInfo entries without reading member payloads.
        infos = []
        for name, payload, mode in entries:
            info = zipfile.ZipInfo(name)
            info.file_size = len(payload)
            info.compress_size = len(payload)
            info.external_attr = mode << 16
            infos.append(info)
        summary = probe._runtime_candidates(infos)
        self.assertEqual(summary["count"], probe.MAX_RUNTIME_CANDIDATES + 10)
        self.assertEqual(summary["exe"], summary["count"])
        self.assertLess(summary["shown"], probe.MAX_RUNTIME_CANDIDATES)
        rendered = "\n".join(summary["lines"]) + "\n"
        self.assertLessEqual(len(rendered.encode("utf-8")), probe.MAX_RUNTIME_CANDIDATE_OUTPUT)
        self.assertTrue(summary["truncated"])
        self.assertIn("runtime_candidates_truncated=true", summary["lines"])
        again = probe._runtime_candidates(infos)
        self.assertEqual(summary, again)

    def test_only_exact_ci_confirmed_dependency_members_are_extracted(self):
        include = "EntisGLS4.07.03/EntisGLS3/erisalib/Include/"
        eritypes = include + "eritypes.h"
        experi = include + "experi.inc"
        duplicate = "EntisGLS4.07.03/EntisGLS3/other/eritypes.h"
        unrelated_h = include + "unrelated.h"
        unrelated_inc = include + "unrelated.inc"
        archive = make_zip([(eritypes, b"confirmed header", 0o100644),
                            (experi, b"confirmed assembler include", 0o100644),
                            (duplicate, b"duplicate basename must stay out", 0o100644),
                            (unrelated_h, b"unrelated header must stay out", 0o100644),
                            (unrelated_inc, b"unrelated include must stay out", 0o100644)], junk=False)
        self.server.close(); self.server = Server(archive)
        client = self.client()
        root = None
        try:
            root, summary = client.extract()
            self.assertEqual((root / eritypes).read_bytes(), b"confirmed header")
            self.assertEqual((root / experi).read_bytes(), b"confirmed assembler include")
            self.assertFalse((root / duplicate).exists())
            self.assertFalse((root / unrelated_h).exists())
            self.assertFalse((root / unrelated_inc).exists())
            self.assertEqual(summary["members"], 2)
        finally:
            client.close()
            if root is not None:
                import shutil; shutil.rmtree(root, ignore_errors=True)

    def test_vs2022_build_metadata_prefix_is_narrowly_extracted(self):
        build = probe.BUILD_METADATA_PREFIX
        solution = build + "GLS4_VS2022.sln"
        project = build + "ESL_NEW/ESL_NEW.vcxproj"
        cpp = build + "ESL_NEW/not-allowlisted.cpp"
        outside = "EntisGLS4.07.03/Makes/Other/Unapproved.vcxproj"
        archive = make_zip([(solution, b"synthetic solution", 0o100644),
                            (project, b"synthetic project", 0o100644),
                            (cpp, b"source must stay unselected", 0o100644),
                            (outside, b"outside project must stay unselected", 0o100644)], junk=False)
        self.server.close(); self.server = Server(archive)
        client = self.client()
        root = None
        try:
            root, summary = client.extract()
            self.assertEqual((root / solution).read_bytes(), b"synthetic solution")
            self.assertEqual((root / project).read_bytes(), b"synthetic project")
            self.assertFalse((root / cpp).exists())
            self.assertFalse((root / outside).exists())
            self.assertEqual(summary["members"], 2)
        finally:
            client.close()
            if root is not None:
                import shutil; shutil.rmtree(root, ignore_errors=True)

    def test_selective_ranges_and_extraction(self):
        client = self.client()
        try:
            root, summary = client.extract()
            self.assertEqual((root / GOOD).read_bytes(), b"synthetic source\n")
            self.assertEqual(summary["members"], 1)
            self.assertLess(summary["received_bytes"], len(self.server.archive))
            self.assertGreaterEqual(summary["requests"], 2)
            self.assertEqual(len(client.cache), 0)  # operation teardown drops cached blocks
        finally:
            client.close()
            # Successful extraction ownership belongs to caller; remove fixture output.
            import shutil; shutil.rmtree(root, ignore_errors=True)

    def test_extraction_uses_one_canonical_temp_root(self):
        client = self.client()
        seen = []
        original = probe._reject_reparse

        def check_canonical_root(root, parent):
            # On Windows Path.resolve may switch a long temp path to its 8.3
            # alias. Extraction must derive descendants from that same resolved
            # base before the containment/reparse walk.
            self.assertEqual(root, root.resolve(strict=True))
            parent.relative_to(root)
            seen.append((root, parent))
            return original(root, parent)

        root = None
        try:
            with mock.patch.object(probe, "_reject_reparse", check_canonical_root):
                root, summary = client.extract()
            self.assertTrue(seen)
            self.assertEqual(root, root.resolve(strict=True))
            self.assertEqual((root / GOOD).read_bytes(), b"synthetic source\n")
            self.assertEqual(summary["members"], 1)
        finally:
            client.close()
            if root is not None:
                import shutil; shutil.rmtree(root, ignore_errors=True)

    def test_validator_and_range_rejections(self):
        for mode in ("ignore-range", "bad-content-range", "bad-content-length", "changed-validator", "encoded", "short", "oversize"):
            with self.subTest(mode=mode):
                self.server.close(); self.server = Server(mode=mode)
                c = self.client()
                with self.assertRaises(probe.ProbeError):
                    c.head(); c.read(0, 1)
                c.close()

    def test_no_validator_and_redirect(self):
        for validator in (None, 'W/"weak"', "not-a-date"):
            self.server.close(); self.server = Server(validator=validator)
            c = self.client()
            with self.assertRaises(probe.ProbeError): c.head()
            c.close()
        self.server.close(); self.server = Server(mode="redirect")
        c = self.client()
        with self.assertRaises(probe.ProbeError): c.head()
        c.close()

    def test_canonical_last_modified(self):
        self.server.close(); self.server = Server(validator=LAST_MOD)
        c = self.client()
        try:
            c.head(); self.assertEqual(c.validator, ("Last-Modified", LAST_MOD))
        finally: c.close()

    def test_url_is_fixed_or_loopback(self):
        for url in ("http://example.com/a", "https://evil.example/a", "file:///tmp/x"):
            with self.assertRaises(probe.ProbeError): probe.RemoteZip(url)

    def test_safe_path_forms_and_case_collisions(self):
        bad = ["../x.cpp", "a/../x.cpp", r"..\x.cpp", "/absolute.cpp", "C:\\x.cpp", "\\\\server\\share\\x.cpp"]
        for name in bad:
            info = zipfile.ZipInfo(name)
            with self.subTest(name=name), self.assertRaises(probe.ProbeError): probe._safe_member(info)
        symlink = zipfile.ZipInfo(GOOD); symlink.external_attr = 0o120777 << 16
        with self.assertRaises(probe.ProbeError): probe._safe_member(symlink)
        case_variant = "EntisGLS4.07.03/EntisGLS3/GLS3/SAMPLE.CPP"
        archive = make_zip([(GOOD, b"a", 0o100644), (case_variant, b"b", 0o100644)], junk=False)
        self.server.close(); self.server = Server(archive)
        c = self.client()
        try:
            with self.assertRaises(probe.ProbeError): c.extract()
        finally: c.close()

    def test_crc_and_decompression_caps_and_cleanup(self):
        # A valid ZIP with selected metadata over declared output limit is rejected
        # before extraction; failed extraction leaves no temp directory behind.
        archive = make_zip([(GOOD, b"x" * (probe.MAX_MEMBER_OUT + 1), 0o100644)], junk=False)
        self.server.close(); self.server = Server(archive)
        with tempfile.TemporaryDirectory() as parent:
            c = self.client()
            with self.assertRaises(probe.ProbeError): c.extract(parent)
            c.close(); self.assertEqual(list(Path(parent).iterdir()), [])
        # Corrupt compressed payload; zipfile's read-to-EOF CRC check must fail.
        archive = bytearray(make_zip([(GOOD, b"crc fixture", 0o100644)], junk=False))
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            info = z.getinfo(GOOD); offset = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
        archive[offset] ^= 0x40
        self.server.close(); self.server = Server(bytes(archive))
        c = self.client()
        with self.assertRaises((probe.ProbeError, zipfile.BadZipFile, RuntimeError, OSError)):
            root, _ = c.extract(); import shutil; shutil.rmtree(root, ignore_errors=True)
        c.close()

    def test_central_directory_and_received_byte_budgets(self):
        archive = make_zip(junk=False)
        self.server.close(); self.server = Server(archive)
        old = probe.MAX_CDIR
        try:
            probe.MAX_CDIR = 1
            c = self.client()
            with self.assertRaises(probe.ProbeError): c.head(); c.directory()
            c.close()
        finally: probe.MAX_CDIR = old
        self.server.close(); self.server = Server()
        old = probe.MAX_RECEIVED
        try:
            probe.MAX_RECEIVED = 1
            c = self.client(); c.head()
            with self.assertRaises(probe.ProbeError): c.read(0, 1)
            c.close()
        finally: probe.MAX_RECEIVED = old

    def test_total_decompressed_cap_and_interruption_cleanup(self):
        self.server.close(); self.server = Server(make_zip(junk=False))
        old = probe.MAX_TOTAL_OUT
        try:
            probe.MAX_TOTAL_OUT = 2
            with tempfile.TemporaryDirectory() as parent:
                c = self.client()
                with self.assertRaises(probe.ProbeError): c.extract(parent)
                c.close(); self.assertEqual(list(Path(parent).iterdir()), [])
        finally: probe.MAX_TOTAL_OUT = old
        with tempfile.TemporaryDirectory() as parent:
            c = self.client()
            original = c._check
            ticks = [0]
            def interrupt():
                ticks[0] += 1
                if ticks[0] > 8: raise KeyboardInterrupt()
                original()
            c._check = interrupt
            with self.assertRaises(KeyboardInterrupt): c.extract(parent)
            c.close(); self.assertEqual(list(Path(parent).iterdir()), [])

    def test_archive_size_cap_and_retry_budget(self):
        old = probe.MAX_ARCHIVE
        try:
            probe.MAX_ARCHIVE = 1
            c = self.client()
            with self.assertRaises(probe.ProbeError): c.head()
            c.close()
        finally: probe.MAX_ARCHIVE = old
        self.server.close(); self.server = Server()
        self.server.drop_gets = 2
        c = self.client(sleep=lambda _seconds: None)
        try:
            c.head()
            c.read(0, 1)
            self.assertEqual(c.requests, 4)  # HEAD plus two failures and one success.
        finally: c.close()

    def test_zip64_and_budget_guards(self):
        # EOCD ZIP64 sentinels must be rejected before zipfile builds a list.
        archive = bytearray(make_zip(junk=False))
        e = archive.rfind(b"PK\x05\x06")
        archive[e+10:e+12] = (0xffff).to_bytes(2, "little")
        self.server.close(); self.server = Server(bytes(archive))
        c = self.client()
        with self.assertRaises(probe.ProbeError): c.head(); c.directory()
        c.close()
        old = probe.MAX_ENTRIES
        try:
            probe.MAX_ENTRIES = 0
            c = self.client()
            with self.assertRaises(probe.ProbeError): c.head(); c.directory()
            c.close()
        finally: probe.MAX_ENTRIES = old
        self.assertEqual(probe.MAX_CDIR, 32 * 1024 * 1024)
        self.assertEqual(probe.MAX_ENTRIES, 20_000)
        c = self.client(deadline_seconds=-1)
        with self.assertRaises(probe.ProbeError): c.head()
        c.close()
        c = self.client(); c.requests = probe.MAX_REQUESTS
        with self.assertRaises(probe.ProbeError): c._request("HEAD", {})
        c.close()

    def test_retry_count_and_real_http_lru_eviction(self):
        c = self.client()
        try:
            c.head()
            # Visit nine distinct blocks in the synthetic archive. The first is
            # evicted; revisiting it must issue a real range request and return data.
            starts = [i * probe.BLOCK for i in range(9)]
            expected_ranges = []
            for start in starts:
                end = min(len(self.server.archive) - 1, start + probe.BLOCK - 1)
                expected_ranges.append((start, end))
                length = min(16, len(self.server.archive) - start)
                expected = self.server.archive[start:start + length]
                self.assertEqual(c.read(start, length), expected)
            self.assertEqual(len(c.cache), 8)
            self.assertEqual(c.requests, 10)  # HEAD + nine GETs; no retries
            self.assertEqual(self.server.ranges, expected_ranges)
            self.assertEqual(c.read(0, 16), self.server.archive[:16])
            expected_ranges.append(expected_ranges[0])
            self.assertEqual(c.requests, 11)
            self.assertEqual(self.server.ranges, expected_ranges)
        finally: c.close()

    def test_directory_rejects_zip64_and_bad_extra_tlvs(self):
        base = bytearray(make_zip(junk=False))
        eocd = base.rfind(bytes.fromhex("504b0506"))
        cd_off = struct.unpack_from("<I", base, eocd + 16)[0]

        def inspect(mutated):
            self.server.close(); self.server = Server(bytes(mutated))
            c = self.client()
            try:
                c.head()
                with self.assertRaises(probe.ProbeError): c.directory()
            finally: c.close()

        # ZIP64 extra TLV, truncated TLV header, and payload overrun.
        for extra in (struct.pack("<HH", 1, 0), bytes.fromhex("0100"), struct.pack("<HH", 0x1234, 5) + b"x"):
            mutant = bytearray(base)
            # set extra length and insert the extra bytes after the filename
            fn_len = struct.unpack_from("<H", mutant, cd_off + 28)[0]
            struct.pack_into("<H", mutant, cd_off + 30, len(extra))
            mutant[cd_off + 46 + fn_len:cd_off + 46 + fn_len] = extra
            # Correct central directory size and EOCD offset shift.
            e = mutant.rfind(bytes.fromhex("504b0506"))
            struct.pack_into("<I", mutant, e + 12, struct.unpack_from("<I", mutant, e + 12)[0] + len(extra))
            struct.pack_into("<I", mutant, e + 16, struct.unpack_from("<I", mutant, e + 16)[0])
            inspect(mutant)

        # Every per-entry ZIP64 sentinel is rejected before zipfile sees records.
        for offset, fmt, sentinel in ((24, "<I", 0xffffffff), (20, "<I", 0xffffffff), (34, "<H", 0xffff), (42, "<I", 0xffffffff)):
            with self.subTest(sentinel_offset=offset):
                mutant = bytearray(base); struct.pack_into(fmt, mutant, cd_off + offset, sentinel); inspect(mutant)

        # A real ZIP64 record and locator immediately precede a classic EOCD
        # whose fields remain ordinary. The ZIP64 record points to the original CD.
        mutant = bytearray(base); e = mutant.rfind(bytes.fromhex("504b0506"))
        disk_n, count, cd_size, cd_start = struct.unpack_from("<HHII", mutant, e + 8)
        zip64_off = e
        record = struct.pack("<4sQHHIIQQQQ", b"PK\x06\x06", 44, 45, 45, 0, 0, disk_n, count, cd_size, cd_start)
        locator = struct.pack("<4sIQI", b"PK\x06\x07", 0, zip64_off, 1)
        mutant[e:e] = record + locator
        inspect(mutant)

        # The byte patterns by themselves are legal EOCD comment content.
        comment = bytearray(base); e = comment.rfind(bytes.fromhex("504b0506"))
        comment[e + 20:e + 22] = (8).to_bytes(2, "little")
        comment.extend(bytes.fromhex("504b0607504b0606"))
        self.server.close(); self.server = Server(bytes(comment))
        c = self.client()
        try:
            c.head(); c.directory()
        finally: c.close()

    def test_safe_windows_component_names(self):
        bad = ["foo:bar.cpp", "NUL.cpp", "nul.txt", "COM1.h", "lpt9.asm", "CON .txt", "AUX...", "trailing.", "trailing ", "bad<name.cpp", 'bad"name.cpp', "bad|name.cpp", "bad?name.cpp", "bad*name.cpp", "bad" + chr(1) + ".cpp", "bad\x7f.cpp", "bad\x80.cpp", "bad\x9f.cpp"]
        for name in bad:
            info = zipfile.ZipInfo("safe/" + name)
            with self.subTest(name=name), self.assertRaises(probe.ProbeError): probe._safe_member(info)

    def test_operation_deadline_bounds_headers_body_and_backoff(self):
        for mode in ("slow-headers", "slow-body"):
            self.server.close(); self.server = Server(mode=mode)
            c = self.client(deadline_seconds=2)
            try:
                c.head(); c.deadline = time.monotonic() + 0.12
                connections, timers = [], []
                base_connection = probe.http.client.HTTPConnection
                base_timer = probe.threading.Timer
                class TrackingConnection(base_connection):
                    def __init__(self, *args, **kwargs):
                        super().__init__(*args, **kwargs)
                        connections.append(self)
                class TrackingTimer(base_timer):
                    def __init__(self, *args, **kwargs):
                        super().__init__(*args, **kwargs)
                        timers.append(self)
                started = time.monotonic()
                with mock.patch.object(probe.http.client, "HTTPConnection", TrackingConnection):
                    with mock.patch.object(probe.threading, "Timer", TrackingTimer):
                        with self.assertRaises((probe.ProbeError, socket.timeout, TimeoutError, OSError, probe.http.client.HTTPException)):
                            c.read(0, 1)
                self.assertLess(time.monotonic() - started, 0.8)
                self.assertEqual(c.cache, {})
                self.assertTrue(connections)
                self.assertTrue(all(conn.sock is None for conn in connections), "request connection remained open")
                self.assertTrue(timers)
                self.assertTrue(all(not timer.is_alive() and timer.finished.is_set() for timer in timers), "watchdog timer remained live")
            finally: c.close()
        self.server.close(); self.server = Server()
        self.server.drop_gets = 1
        now = [10.0]
        def clock(): return now[0]
        def advance(seconds): now[0] += seconds
        c = self.client(deadline_seconds=0.25, clock=clock, sleep=advance)
        try:
            c.head()
            with self.assertRaises(probe.ProbeError): c.read(0, 1)
            self.assertEqual(c.requests, 2)
        finally: c.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
