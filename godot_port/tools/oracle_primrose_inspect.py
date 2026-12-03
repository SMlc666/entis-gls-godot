#!/usr/bin/env python3
"""Bounded CI-only inspection of the fixed standalone Primrose ZIP (never execute it)."""
from __future__ import annotations

import argparse
import http.client
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import socket
import struct
import tempfile
import threading
import time
import unicodedata
from urllib.parse import urlsplit
import zipfile

URL = "https://www.entis.jp/gls/bin/Primrose2.07.02.zip"
MAX_DOWNLOAD = 20 * 1024 * 1024
MAX_SECONDS = 120
MAX_CDIR = 4 * 1024 * 1024
MAX_ENTRIES = 2048
MAX_CANDIDATES = 4
MAX_MEMBER_UNCOMPRESSED = 24 * 1024 * 1024
MAX_CANDIDATE_TOTAL = 48 * 1024 * 1024
MAX_EXTRACTED_TOTAL = 64 * 1024 * 1024
MAX_PE_READ = 2 * 1024 * 1024
MAX_VERSION_RESOURCE = 1024 * 1024
MAX_SUMMARY = 8 * 1024
MAX_PATHS = 40


class InspectError(Exception):
    pass


def download(url: str = URL, *, timeout: int = MAX_SECONDS, max_bytes: int = MAX_DOWNLOAD) -> bytes:
    """GET only the fixed HTTPS URL (or explicit loopback fixtures); never redirect."""
    parts = urlsplit(url)
    fixed = (parts.scheme == "https" and parts.hostname == "www.entis.jp" and
             parts.path == "/gls/bin/Primrose2.07.02.zip" and parts.port in (None, 443) and
             not parts.username and not parts.password and not parts.query and not parts.fragment)
    loopback = parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1") and not parts.query and not parts.fragment
    if not (fixed or loopback):
        raise InspectError("unexpected download URL")
    deadline = time.monotonic() + timeout
    conn = (http.client.HTTPSConnection(parts.hostname, parts.port or 443, timeout=min(15, timeout))
            if parts.scheme == "https" else http.client.HTTPConnection(parts.hostname, parts.port or 80, timeout=min(15, timeout)))
    timer = threading.Timer(timeout, conn.close)
    timer.daemon = True
    timer.start()
    try:
        conn.request("GET", parts.path or "/", headers={"Accept-Encoding": "identity", "Connection": "close"})
        response = conn.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            raise InspectError("redirect rejected")
        if response.status != 200 or response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise InspectError("download response rejected")
        length = response.getheader("Content-Length")
        if length is not None and (not length.isdecimal() or int(length) > max_bytes):
            raise InspectError("download exceeds byte limit")
        body = bytearray()
        while len(body) <= max_bytes:
            if time.monotonic() > deadline:
                raise InspectError("download time limit exceeded")
            chunk = response.read(min(65536, max_bytes + 1 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
        if len(body) > max_bytes:
            raise InspectError("download exceeds byte limit")
        if length is not None and len(body) != int(length):
            raise InspectError("truncated download")
        return bytes(body)
    except (OSError, http.client.HTTPException, socket.timeout) as exc:
        if time.monotonic() > deadline:
            raise InspectError("download time limit exceeded") from exc
        raise InspectError("download failed or truncated") from exc
    finally:
        timer.cancel()
        timer.join(timeout=0.1)
        conn.close()


def safe_member(name: str) -> bool:
    if not name or "\\" in name or name.startswith("/") or ":" in name:
        return False
    normalized = name[:-1] if name.endswith("/") else name
    if not normalized or any(unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") for ch in name):
        return False
    parts = normalized.split("/")
    return not any(part in ("", ".", "..") for part in parts) and not PurePosixPath(normalized).is_absolute()


def bounded_path(path: str, max_bytes: int = 512) -> str:
    """Render a safe archive path within a UTF-8 byte budget."""
    encoded = path.encode("utf-8")
    if len(encoded) <= max_bytes:
        return path
    suffix = "...[path-truncated]"
    budget = max_bytes - len(suffix.encode("ascii"))
    prefix = encoded[:budget].decode("utf-8", errors="ignore")
    return prefix + suffix


def _read_at(stream, offset: int, size: int, file_size: int) -> bytes:
    if offset < 0 or size < 0 or size > MAX_PE_READ or offset + size > file_size:
        raise InspectError("PE inspection bounds exceeded")
    stream.seek(offset)
    data = stream.read(size)
    if len(data) != size:
        raise InspectError("truncated PE data")
    return data


def _version_info(stream) -> dict:
    file_size = os.fstat(stream.fileno()).st_size
    dos = _read_at(stream, 0, 64, file_size)
    if dos[:2] != b"MZ": raise InspectError("candidate is not a PE image")
    peoff = struct.unpack_from("<I", dos, 0x3c)[0]
    header = _read_at(stream, peoff, 24, file_size)
    if header[:4] != b"PE\0\0": raise InspectError("invalid PE header")
    machine, sections_count, _, _, _, optional_size = struct.unpack_from("<HHIIIH", header, 4)
    if sections_count > 96 or optional_size < 96 or optional_size > 4096: raise InspectError("PE header limits exceeded")
    optional = _read_at(stream, peoff + 24, optional_size, file_size)
    magic = struct.unpack_from("<H", optional, 0)[0]
    directory_base, count_offset = ((96, 92) if magic == 0x10b else (112, 108) if magic == 0x20b else (0, 0))
    if not directory_base or optional_size < directory_base: raise InspectError("unsupported PE optional header")
    count = struct.unpack_from("<I", optional, count_offset)[0]
    resource_rva = resource_size = 0
    if count > 2 and optional_size >= directory_base + 24:
        resource_rva, resource_size = struct.unpack_from("<II", optional, directory_base + 16)
    raw_sections = _read_at(stream, peoff + 24 + optional_size, sections_count * 40, file_size)
    sections = []
    for i in range(sections_count):
        virtual_size, va, raw_size, raw = struct.unpack_from("<IIII", raw_sections, i * 40 + 8)
        sections.append((va, max(virtual_size, raw_size), raw, raw_size))
    def rva_offset(rva, size):
        for va, span, raw, raw_size in sections:
            if va <= rva and rva + size <= va + span and rva - va + size <= raw_size: return raw + rva - va
        raise InspectError("PE resource RVA is unmapped")
    version = evidence = "unavailable"
    if resource_rva and 16 <= resource_size <= MAX_VERSION_RESOURCE:
        resource_end = resource_rva + resource_size
        if resource_end > 0xffffffff:
            raise InspectError("PE resource extent overflow")
        root = rva_offset(resource_rva, 16)
        def resource_offset(relative, size):
            if relative < 0 or size < 0 or relative + size > resource_size:
                raise InspectError("PE resource directory extent exceeded")
            return rva_offset(resource_rva + relative, size)
        def child(offset, relative, identifier):
            if offset != root:
                raise InspectError("invalid PE resource root")
            header = _read_at(stream, resource_offset(relative, 16), 16, file_size)
            named, ids = struct.unpack_from("<HH", header, 12)
            total = named + ids
            if total > 128: raise InspectError("PE resource entry limit exceeded")
            entries = _read_at(stream, resource_offset(relative + 16, total * 8), total * 8, file_size)
            for i in range(total):
                ident, target = struct.unpack_from("<II", entries, i * 8)
                if not ident & 0x80000000 and ident & 0xffff == identifier: return target
            return None
        type_entry = child(root, 0, 16)
        if type_entry is not None and type_entry & 0x80000000:
            name_entry = child(root, type_entry & 0x7fffffff, 1)
            if name_entry is not None and name_entry & 0x80000000:
                lang_entry = child(root, name_entry & 0x7fffffff, 0)
                if lang_entry is not None and not lang_entry & 0x80000000:
                    entry = _read_at(stream, resource_offset(lang_entry & 0x7fffffff, 16), 16, file_size)
                    data_rva, data_size = struct.unpack_from("<II", entry, 0)
                    if 0 < data_size <= MAX_VERSION_RESOURCE and resource_rva <= data_rva and data_rva + data_size <= resource_end:
                        block = _read_at(stream, rva_offset(data_rva, data_size), data_size, file_size)
                        if len(block) >= 6:
                            total_len, value_len, _ = struct.unpack_from("<HHH", block, 0)
                            key_end = 6
                            while key_end + 1 < len(block) and block[key_end:key_end + 2] != b"\0\0": key_end += 2
                            if 6 <= total_len <= len(block) and key_end + 1 < len(block) and block[6:key_end].decode("utf-16le", errors="ignore") == "VS_VERSION_INFO":
                                value_pos = (key_end + 2 + 3) & ~3
                                if value_len >= 52 and value_pos + 52 <= total_len and struct.unpack_from("<II", block, value_pos) == (0xFEEF04BD, 0x00010000):
                                    ms, ls = struct.unpack_from("<II", block, value_pos + 8)
                                    version = f"{ms >> 16}.{ms & 0xffff}.{ls >> 16}.{ls & 0xffff}"
                                    evidence = "PE_VERSIONINFO_VS_FIXEDFILEINFO"
    names = {0x14c: "x86", 0x8664: "x64", 0x1c0: "ARM", 0xaa64: "ARM64"}
    return {"machine": f"0x{machine:04x}", "architecture": names.get(machine, "unknown"), "file_version": version, "version_evidence": evidence}


def _zip_directory_bounds(path: str) -> tuple[int, int]:
    size = os.path.getsize(path)
    with open(path, "rb") as stream:
        tail_size = min(size, 22 + 65535)
        stream.seek(size - tail_size)
        tail = stream.read(tail_size)
    marker = b"PK\x05\x06"
    pos = tail.rfind(marker)
    if pos < 0 or pos + 22 > len(tail): raise InspectError("ZIP end record missing")
    sig, disk, cdir_disk, disk_count, count, cdir_size, cdir_offset, comment_len = struct.unpack_from("<4s4H2LH", tail, pos)
    if pos + 22 + comment_len != len(tail): raise InspectError("invalid ZIP end record")
    if disk or cdir_disk or disk_count != count or count in (0xffff,) or cdir_size == 0xffffffff or cdir_offset == 0xffffffff:
        raise InspectError("multi-disk or ZIP64 archive rejected")
    if count > MAX_ENTRIES: raise InspectError("ZIP entry-count limit exceeded")
    if cdir_size > MAX_CDIR: raise InspectError("ZIP central directory exceeds limit")
    if cdir_offset + cdir_size > size - tail_size + pos: raise InspectError("ZIP central directory bounds invalid")
    return count, cdir_size


def inspect_archive(payload: bytes, *, temp_root: str | None = None) -> str:
    if len(payload) > MAX_DOWNLOAD:
        raise InspectError("archive exceeds download cap")
    root = tempfile.mkdtemp(prefix="oracle-primrose-", dir=temp_root)
    try:
        archive_path = os.path.join(root, "standalone.zip")
        with open(archive_path, "xb") as output:
            output.write(payload)
        declared_count, declared_cdir_size = _zip_directory_bounds(archive_path)
        with zipfile.ZipFile(archive_path) as archive:
            if archive.start_dir > MAX_DOWNLOAD or archive.start_dir + declared_cdir_size > len(payload):
                raise InspectError("ZIP central directory bounds invalid")
            infos = archive.infolist()
            if len(infos) != declared_count:
                raise InspectError("ZIP entry-count mismatch")
            names = [i.filename for i in infos]
            if any(not safe_member(name) for name in names):
                raise InspectError("unsafe ZIP member path")
            folded = [n.casefold() for n in names]
            if len(set(folded)) != len(folded):
                raise InspectError("duplicate ZIP member path")
            candidates = sorted(
                (i for i in infos if not i.is_dir() and PurePosixPath(i.filename).name.casefold() == "primrose2.exe"),
                key=lambda item: (item.filename.casefold(), item.filename),
            )
            if not candidates:
                raise InspectError("no Primrose2.exe candidate found")
            if len(candidates) > MAX_CANDIDATES:
                raise InspectError("candidate count limit exceeded")
            if any(candidate.file_size > MAX_MEMBER_UNCOMPRESSED for candidate in candidates):
                raise InspectError("candidate exceeds extraction cap")
            candidate_expansion = sum(candidate.file_size for candidate in candidates)
            if candidate_expansion > MAX_CANDIDATE_TOTAL:
                raise InspectError("candidate aggregate exceeds extraction cap")
            if sum(item.file_size for item in infos) > MAX_EXTRACTED_TOTAL:
                raise InspectError("archive declared expansion exceeds cap")
            # Inspect every basename match, one at a time, through a fixed
            # temporary filename unrelated to the archive member paths.
            candidate_path = os.path.join(root, "candidate.exe")
            candidate_records = []
            candidate_total = 0
            for candidate_index, candidate in enumerate(candidates, 1):
                total = 0
                with archive.open(candidate) as source, open(candidate_path, "xb") as output:
                    while True:
                        block = source.read(min(65536, MAX_MEMBER_UNCOMPRESSED + 1 - total))
                        if not block:
                            break
                        total += len(block)
                        candidate_total += len(block)
                        if total > MAX_MEMBER_UNCOMPRESSED:
                            raise InspectError("candidate extraction cap exceeded")
                        if candidate_total > MAX_CANDIDATE_TOTAL:
                            raise InspectError(f"candidate aggregate extraction cap exceeded at candidate[{candidate_index}]")
                        output.write(block)
                if total != candidate.file_size:
                    raise InspectError("candidate payload size mismatch")
                if os.path.getsize(candidate_path) != total:
                    raise InspectError("candidate extraction mismatch")
                with open(candidate_path, "rb") as stream:
                    metadata = _version_info(stream)
                candidate_records.append((candidate.filename, candidate.file_size, metadata))
                os.remove(candidate_path)
            candidate_names = {name for name, _, _ in candidate_records}
            paths = []
            for item in infos:
                low = item.filename.casefold()
                if item.filename in candidate_names or low.endswith((".txt", ".md", ".html", ".htm", ".ini", ".dll", ".manifest")):
                    paths.append(item.filename)
            paths = sorted(paths, key=lambda x: (x.casefold(), x))
            selected_count = len(paths)
            candidate_lines = []
            for index, (name, size, metadata) in enumerate(candidate_records, 1):
                candidate_lines.append(
                    f"candidate[{index}]={bounded_path(name)} size={size} "
                    f"pe-machine={metadata['machine']} architecture={metadata['architecture']} "
                    f"file-version={metadata['file_version']} version-evidence={metadata['version_evidence']}"
                )
            lines = ["Primrose standalone inspection (candidates not executed)",
                     "page-label=Primrose 2.07.03; linked-archive=Primrose2.07.02.zip; mismatch=version-label/link-filename",
                     f"candidate-count={len(candidate_records)}",
                     *candidate_lines,
                     "selected-paths:"]
            shown_paths = []
            for path in paths[:MAX_PATHS]:
                rendered = f"  {bounded_path(path)}"
                proposed = shown_paths + [rendered]
                omitted = selected_count - len(proposed)
                marker = [f"paths-truncated=true shown={len(proposed)} omitted={omitted}"] if omitted else []
                candidate_summary = "\n".join(lines + proposed + marker) + "\n"
                if len(candidate_summary.encode("utf-8")) > MAX_SUMMARY:
                    break
                shown_paths = proposed
            omitted = selected_count - len(shown_paths)
            lines.extend(shown_paths)
            if omitted:
                lines.append(f"paths-truncated=true shown={len(shown_paths)} omitted={omitted}")
            summary = "\n".join(lines) + "\n"
            if len(summary.encode("utf-8")) > MAX_SUMMARY:
                raise InspectError("summary fixed metadata exceeds output cap")
            return summary
    finally:
        shutil.rmtree(root, ignore_errors=False)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=URL, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        print(inspect_archive(download(args.url)), end="")
        return 0
    except (InspectError, zipfile.BadZipFile, OSError, RuntimeError) as exc:
        print(f"Primrose inspection failed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
