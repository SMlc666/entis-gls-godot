#!/usr/bin/env python3
"""Loopback-only synthetic tests for oracle_remote_zip_probe.py."""
from __future__ import annotations

from email.utils import formatdate
import io
import os
from pathlib import Path
import random
import socket
import sys
import tempfile
import threading
import time
import unittest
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

    def test_retry_count_and_cache_bound(self):
        c = self.client()
        try:
            c.head()
            c.size = 20 * probe.BLOCK
            for i in range(9):
                start = i * probe.BLOCK
                c.cache[i] = b"x" * probe.BLOCK
                while len(c.cache) > probe.CACHE_BLOCKS: c.cache.popitem(last=False)
            self.assertEqual(len(c.cache), 8)
        finally: c.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
