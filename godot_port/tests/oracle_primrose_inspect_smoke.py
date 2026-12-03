#!/usr/bin/env python3
"""Loopback/synthetic-only regression tests for the Primrose inspector."""
from __future__ import annotations
import http.server
import io
import os
from pathlib import Path
import socketserver
import struct
import sys
import tempfile
import threading
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "godot_port/tools"))
import oracle_primrose_inspect as probe


def pe(machine=0x14c, version=(2, 7, 2, 0), *, fake_signature=False, pad=0):
    data = bytearray(0x400 + pad)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3c, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIH", data, 0x84, machine, 1, 0, 0, 0, 224)
    optional = 0x98
    struct.pack_into("<H", data, optional, 0x10b)
    struct.pack_into("<I", data, optional + 92, 16)
    struct.pack_into("<II", data, optional + 96 + 16, 0x1000, 0x100)
    sh = optional + 224
    data[sh:sh + 8] = b".rsrc\0\0\0"
    struct.pack_into("<IIII", data, sh + 8, 0x200, 0x1000, 0x200, 0x200)
    root = 0x200
    struct.pack_into("<HH", data, root + 12, 0, 1)
    struct.pack_into("<II", data, root + 16, 16, 0x80000018)
    struct.pack_into("<HH", data, root + 0x18 + 12, 0, 1)
    struct.pack_into("<II", data, root + 0x28, 1, 0x80000030)
    struct.pack_into("<HH", data, root + 0x30 + 12, 0, 1)
    struct.pack_into("<II", data, root + 0x40, 0, 0x48)
    key = "VS_VERSION_INFO".encode("utf-16le") + b"\0\0"
    pos = 0x260
    value_pos = (6 + len(key) + 3) & ~3
    struct.pack_into("<HHH", data, pos, value_pos + 52, 52, 0)
    data[pos + 6:pos + 6 + len(key)] = key
    fixed = pos + value_pos
    struct.pack_into("<II", data, fixed, 0xFEEF04BD, 0x00010000)
    ms = (version[0] << 16) | version[1]
    ls = (version[2] << 16) | version[3]
    struct.pack_into("<II", data, fixed + 8, ms, ls)
    struct.pack_into("<IIII", data, root + 0x48, 0x1060, value_pos + 52, 0, 0)
    if fake_signature:
        struct.pack_into("<I", data, 0x288, 0x12345678)  # invalidate VERSIONINFO's fixed info
        struct.pack_into("<II", data, 0x350, 0xFEEF04BD, 0x00010000)
    return bytes(data)


def zipped(entries):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in entries:
            z.writestr(name, body)
    return out.getvalue()


class Handler(http.server.BaseHTTPRequestHandler):
    body = b""
    mode = "ok"
    def log_message(self, *args): pass
    def do_GET(self):
        if self.mode == "redirect":
            self.send_response(302); self.send_header("Location", "http://127.0.0.1/elsewhere"); self.end_headers(); return
        body = self.body
        self.send_response(200)
        self.send_header("Content-Length", str(len(body) + (1 if self.mode == "truncated" else 0)))
        self.end_headers()
        if self.mode == "slow": threading.Event().wait(.15)
        self.wfile.write(body)
        self.wfile.flush()
    def do_HEAD(self):
        self.send_response(200); self.send_header("Content-Length", str(len(self.body))); self.end_headers()


def check(condition, message):
    if not condition: raise AssertionError(message)


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    url = f"http://127.0.0.1:{server.server_port}/fixture.zip"
    try:
        Handler.body = b"abc"
        check(probe.download(url) == b"abc", "loopback download")
        for mode, kwargs in (("redirect", {}), ("ok", {"max_bytes": 2}), ("truncated", {}), ("slow", {"timeout": .02})):
            Handler.mode = mode
            try: probe.download(url, **kwargs)
            except probe.InspectError: pass
            else: raise AssertionError(f"download failure accepted: {mode}")
        Handler.mode = "ok"

        fixture = zipped([("bundle/Primrose2.exe", pe()), ("README.txt", b"fixture"), ("data.dll", b"x")])
        with tempfile.TemporaryDirectory() as tmp:
            summary = probe.inspect_archive(fixture, temp_root=tmp)
            check("architecture=x86" in summary and "file-version=2.7.2.0" in summary, "PE/version evidence")
            check("mismatch=version-label/link-filename" in summary and "candidates not executed" in summary, "version mismatch disclosure")
            check(summary == probe.inspect_archive(fixture, temp_root=tmp), "deterministic summary")
            check(not list(Path(tmp).iterdir()), "successful cleanup")
            try: probe.inspect_archive(fixture[:-7], temp_root=tmp)
            except (probe.InspectError, zipfile.BadZipFile, OSError): pass
            else: raise AssertionError("truncated ZIP was accepted")
            check(not list(Path(tmp).iterdir()), "truncated ZIP cleanup")
            exact_cap = pe(pad=probe.MAX_MEMBER_UNCOMPRESSED - 0x400)
            exact_summary = probe.inspect_archive(zipped([("Primrose2.exe", exact_cap)]), temp_root=tmp)
            check("file-version=2.7.2.0" in exact_summary, "exact extraction cap must be accepted")
            check(not list(Path(tmp).iterdir()), "exact extraction-cap cleanup")
            fake = probe.inspect_archive(zipped([("Primrose2.exe", pe(fake_signature=True))]), temp_root=tmp)
            check("file-version=unavailable" in fake and "VS_FIXEDFILEINFO" not in fake, "unrelated signature is not version evidence")
            outside_extent = bytearray(pe())
            struct.pack_into("<I", outside_extent, 0x98 + 96 + 20, 0x60)
            outside = probe.inspect_archive(zipped([("Primrose2.exe", bytes(outside_extent))]), temp_root=tmp)
            check("file-version=unavailable" in outside, "version payload beyond declared resource extent is rejected")
            check(probe.safe_member("docs/") and probe.safe_member("docs/readme.txt"), "ordinary directory entries accepted")
            for unsafe in ("bad\\nname.txt", "bad\\x1b[31m.txt", "bad\\u200b.txt", "bad\\u2028line.txt", "bad\\u2029paragraph.txt"):
                check(not probe.safe_member(unsafe), "control/format path rejected")
            count_over = bytearray(zipped([("Primrose2.exe", pe())]))
            eocd = count_over.rfind(b"PK\x05\x06")
            struct.pack_into("<HH", count_over, eocd + 8, probe.MAX_ENTRIES + 1, probe.MAX_ENTRIES + 1)
            try: probe.inspect_archive(bytes(count_over), temp_root=tmp)
            except probe.InspectError as exc: check("entry-count" in str(exc), f"entry cap not checked before infolist: {exc}")
            else: raise AssertionError("oversized EOCD entry count accepted")
            cdir_over = bytearray(zipped([("Primrose2.exe", pe())]))
            eocd = cdir_over.rfind(b"PK\x05\x06")
            struct.pack_into("<I", cdir_over, eocd + 12, probe.MAX_CDIR + 1)
            try: probe.inspect_archive(bytes(cdir_over), temp_root=tmp)
            except probe.InspectError as exc: check("central directory" in str(exc), f"CD size cap: {exc}")
            else: raise AssertionError("oversized central-directory declaration accepted")
            for entries, expected in [
                ([ ("../Primrose2.exe", pe()) ], "unsafe"),
                ([ ("a/Primrose2.exe", pe()), ("a/primrose2.exe", pe()) ], "duplicate"),
                ([ ("Primrose2.exe", b"x" * (probe.MAX_MEMBER_UNCOMPRESSED + 1)) ], "cap"),
                ([ ("Primrose2.exe", b"MZ" + b"x" * 90) ], "pe"),
            ]:
                try: probe.inspect_archive(zipped(entries), temp_root=tmp)
                except probe.InspectError as exc: check(expected in str(exc).lower(), f"{expected} rejection: {exc}")
                else: raise AssertionError(f"accepted invalid fixture: {expected}")
                check(not list(Path(tmp).iterdir()), f"failure cleanup: {expected}")
            many = [(f"docs/{i}.txt", b"doc") for i in range(probe.MAX_PATHS + 5)] + [("Primrose2.exe", pe())]
            bounded = probe.inspect_archive(zipped(many), temp_root=tmp)
            check(len(bounded.encode()) <= probe.MAX_SUMMARY and "paths-truncated=true" in bounded, "bounded summary")
            no_selected = probe.inspect_archive(zipped([("Primrose2.exe", pe())] + [(f"payload/{i}.bin", b"x") for i in range(20)]), temp_root=tmp)
            check("paths-truncated=true" not in no_selected, "unselected archive entries do not imply path truncation")
            long_path = "docs/" + "a" * (probe.MAX_SUMMARY + 100) + ".txt"
            long_summary = probe.inspect_archive(zipped([(long_path, b"doc"), ("Primrose2.exe", pe())]), temp_root=tmp)
            check(len(long_summary.encode("utf-8")) <= probe.MAX_SUMMARY and "...[path-truncated]" in long_summary, "oversized safe path is rendered within byte cap")
            long_candidate = "candidate/" + "c" * (probe.MAX_SUMMARY + 200) + "/Primrose2.exe"
            candidate_summary = probe.inspect_archive(zipped([(long_candidate, pe())]), temp_root=tmp)
            check(len(candidate_summary.encode("utf-8")) <= probe.MAX_SUMMARY and "candidate[1]=candidate/" in candidate_summary and "...[path-truncated]" in candidate_summary, "candidate metadata path is deterministically byte-bounded")
            architecture_candidates = [
                ("Cotopha/bin/Primrose2/x86/Primrose2.exe", pe(machine=0x14c)),
                ("Cotopha/bin/Primrose2/x86_64/Primrose2.exe", pe(machine=0x8664)),
            ]
            candidate_fixture = zipped(architecture_candidates)
            multiple_summary = probe.inspect_archive(candidate_fixture, temp_root=tmp)
            check("candidate-count=2" in multiple_summary and "candidate[1]=Cotopha/bin/Primrose2/x86/Primrose2.exe" in multiple_summary and "candidate[2]=Cotopha/bin/Primrose2/x86_64/Primrose2.exe" in multiple_summary, "all architecture candidates are inspected in deterministic path order")
            check("architecture=x86 " in multiple_summary and "architecture=x64 " in multiple_summary and "candidates not executed" in multiple_summary, "per-candidate PE metadata is reported without execution")
            check(not list(Path(tmp).iterdir()), "multi-candidate cleanup")
            saved_candidate_count = probe.MAX_CANDIDATES
            try:
                probe.MAX_CANDIDATES = 1
                try: probe.inspect_archive(candidate_fixture, temp_root=tmp)
                except probe.InspectError as exc: check("candidate count" in str(exc), f"candidate-count bound not checked: {exc}")
                else: raise AssertionError("candidate-count overflow accepted")
            finally:
                probe.MAX_CANDIDATES = saved_candidate_count
            check(not list(Path(tmp).iterdir()), "candidate-count failure cleanup")
            saved_candidate_total = probe.MAX_CANDIDATE_TOTAL
            try:
                probe.MAX_CANDIDATE_TOTAL = sum(len(body) for _, body in architecture_candidates)
                exact_candidate_total = probe.inspect_archive(candidate_fixture, temp_root=tmp)
                check("candidate-count=2" in exact_candidate_total, "exact aggregate candidate cap must be accepted")
                probe.MAX_CANDIDATE_TOTAL -= 1
                try: probe.inspect_archive(candidate_fixture, temp_root=tmp)
                except probe.InspectError as exc: check("candidate aggregate" in str(exc), f"candidate aggregate bound not checked: {exc}")
                else: raise AssertionError("candidate aggregate overflow accepted")
            finally:
                probe.MAX_CANDIDATE_TOTAL = saved_candidate_total
            check(not list(Path(tmp).iterdir()), "candidate aggregate failure cleanup")
            saved_archive_total = probe.MAX_EXTRACTED_TOTAL
            try:
                probe.MAX_EXTRACTED_TOTAL = 1
                try: probe.inspect_archive(candidate_fixture, temp_root=tmp)
                except probe.InspectError as exc: check("archive declared expansion" in str(exc), f"archive expansion bound not checked: {exc}")
                else: raise AssertionError("archive expansion overflow accepted")
            finally:
                probe.MAX_EXTRACTED_TOTAL = saved_archive_total
            check(not list(Path(tmp).iterdir()), "archive expansion failure cleanup")
            near_cap = [(f"docs/{i}/" + "z" * 460 + ".txt", b"doc") for i in range(30)] + [("Primrose2.exe", pe())]
            marker_summary = probe.inspect_archive(zipped(near_cap), temp_root=tmp)
            marker = next((line for line in marker_summary.splitlines() if line.startswith("paths-truncated=")), "")
            marker_fields = dict(field.split("=", 1) for field in marker.split()[1:]) if marker else {}
            shown = int(marker_fields.get("shown", -1))
            omitted = int(marker_fields.get("omitted", -1))
            shown_lines = [line for line in marker_summary.split("selected-paths:", 1)[1].split(marker, 1)[0].splitlines() if line.startswith("  ")] if marker else []
            check(len(marker_summary.encode("utf-8")) <= probe.MAX_SUMMARY and marker.startswith("paths-truncated=true "), "near-cap marker stays within byte budget")
            check(shown == len(shown_lines) and shown + omitted == len(near_cap), "near-cap marker reports exact shown and omitted selected-path counts")
            unicode_long_path = "docs/" + "路径🧪" * 500 + ".txt"
            unicode_summary = probe.inspect_archive(zipped([(unicode_long_path, b"doc"), ("Primrose2.exe", pe())]), temp_root=tmp)
            rendered_unicode = probe.bounded_path(unicode_long_path)
            check(len(unicode_summary.encode("utf-8")) <= probe.MAX_SUMMARY and "...[path-truncated]" in unicode_summary, "multibyte path summary stays byte-bounded")
            check(len(rendered_unicode.encode("utf-8")) <= 512 and rendered_unicode.endswith("...[path-truncated]"), "multibyte path truncation preserves valid UTF-8 within its path budget")
        with tempfile.TemporaryFile() as oversized_pe:
            oversized_pe.write(pe(pad=probe.MAX_MEMBER_UNCOMPRESSED))
            oversized_pe.seek(0)
            metadata = probe._version_info(oversized_pe)
            check(metadata["file_version"] == "2.7.2.0", "large PE parsed using bounded header/resource reads")
        try: probe.download("https://example.invalid/file.zip")
        except probe.InspectError: pass
        else: raise AssertionError("unexpected URL accepted")
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)
    print("PASS Primrose inspector synthetic smoke (download bounds, ZIP safety, PE bounds, summary, cleanup)")

if __name__ == "__main__": main()
