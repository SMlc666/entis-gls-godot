#!/usr/bin/env python3
"""Bounded selective ZIP member acquisition over validated HTTP ranges.

The default endpoint is fixed. An alternate URL is accepted only for loopback
synthetic tests. This module never downloads the archive as a fallback.
"""
from __future__ import annotations

import argparse
from collections import OrderedDict
import http.client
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

URL = "https://www.entis.jp/gls/bin/EntisGLS4.07.03.zip"
MAX_ARCHIVE = 4_000_000_000
BLOCK = 1024 * 1024
CACHE_BLOCKS = 8
MAX_REQUESTS = 4096
MAX_RECEIVED = 512 * 1024 * 1024
DEADLINE = 30 * 60
MAX_CDIR = 32 * 1024 * 1024
MAX_ENTRIES = 20_000
MAX_SELECTED = 4096
MAX_COMPRESSED = 64 * 1024 * 1024
MAX_MEMBER_OUT = 128 * 1024 * 1024
MAX_TOTAL_OUT = 512 * 1024 * 1024
MAX_CANDIDATE_PATHS = 32
MAX_CANDIDATE_OUTPUT = 8 * 1024
DEPENDENCY_BASENAMES = frozenset(("eritypes.h", "experi.inc", "esl_object.h"))
EXACT_DEPENDENCY_MEMBERS = frozenset((
    "EntisGLS4.07.03/EntisGLS3/erisalib/Include/eritypes.h",
    "EntisGLS4.07.03/EntisGLS3/erisalib/Include/experi.inc",
))
MAX_DEPENDENCY_CANDIDATE_PATHS = 16
MAX_DEPENDENCY_CANDIDATE_OUTPUT = 4 * 1024
MAX_RUNTIME_CANDIDATES = 32
MAX_RUNTIME_CANDIDATE_OUTPUT = 8 * 1024
PROJECT_SUFFIXES = {".sln", ".slnx", ".vcxproj"}
PREFIXES = ("EntisGLS4.07.03/EntisGLS3/GLS3/", "EntisGLS4.07.03/EntisGLS3/ESL/", "EntisGLS4.07.03/Cotopha/Include/")
SUFFIXES = {".sln", ".slnx", ".vcxproj", ".props", ".targets", ".filters", ".rc", ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".asm", ".idl"}
BUILD_METADATA_PREFIX = "EntisGLS4.07.03/Makes/GLS4_VS2022/"
BUILD_METADATA_SUFFIXES = {".sln", ".slnx", ".vcxproj", ".props", ".targets", ".filters", ".rc", ".idl"}
ETAG = re.compile(r'^"[!#-~]*"$')


class ProbeError(Exception):
    pass


def _url_ok(url: str) -> bool:
    try:
        p = urlsplit(url)
        port = p.port
    except (TypeError, ValueError):
        return False
    if p.username is not None or p.password is not None:
        return False
    if p.scheme == "https" and p.hostname == "www.entis.jp" and p.path == "/gls/bin/EntisGLS4.07.03.zip" and not p.query and not p.fragment and port in (None, 443):
        return True
    # Explicitly permit a loopback HTTP endpoint for synthetic tests only.
    return p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost", "::1") and not p.query and not p.fragment


def _validator(headers):
    etag = headers.get("ETag")
    modified = headers.get("Last-Modified")
    if etag is not None and ETAG.fullmatch(etag):
        return ("ETag", etag)
    if modified is not None:
        try:
            from email.utils import parsedate_to_datetime, format_datetime
            dt = parsedate_to_datetime(modified)
            if dt.tzinfo is not None and format_datetime(dt, usegmt=True) == modified:
                return ("Last-Modified", modified)
        except (ValueError, TypeError, OverflowError):
            pass
    raise ProbeError("missing valid strong ETag or canonical Last-Modified")


class RemoteZip:
    def __init__(self, url=URL, *, deadline_seconds=DEADLINE, clock=time.monotonic, sleep=time.sleep):
        if not _url_ok(url):
            raise ProbeError("URL is not the fixed endpoint or loopback synthetic server")
        self.url = url
        self.clock, self.sleep = clock, sleep
        self.deadline = clock() + deadline_seconds
        self.cache = OrderedDict()
        self.requests = self.received = 0
        self.size = 0
        self.validator = None
        self._comment_signature_offsets = ()

    def close(self):
        self.cache.clear()

    def _remaining(self):
        remaining = self.deadline - self.clock()
        if remaining <= 0:
            raise ProbeError("30-minute operation deadline exceeded")
        return remaining

    def _check(self):
        self._remaining()

    def _conn(self):
        p = urlsplit(self.url)
        timeout = min(15, self._remaining())
        if p.scheme == "https":
            c = http.client.HTTPSConnection(p.hostname, p.port or 443, timeout=timeout)
        else:
            c = http.client.HTTPConnection(p.hostname, p.port or 80, timeout=timeout)
        return c, (p.path or "/")

    def _request(self, method, headers):
        self._check()
        if self.requests >= MAX_REQUESTS:
            raise ProbeError("request budget exceeded")
        self.requests += 1
        conn, path = self._conn()
        # Socket timeouts limit inactivity; this watchdog enforces the absolute
        # operation deadline when a peer slow-drips headers or body bytes.
        def interrupt():
            sock = conn.sock
            if sock is not None:
                try: sock.shutdown(socket.SHUT_RDWR)
                except OSError: pass
            conn.close()
        watchdog = threading.Timer(max(0.001, self._remaining()), interrupt)
        watchdog.daemon = True
        watchdog.start()
        try:
            conn.request(method, path, headers={"Accept-Encoding": "identity", "Connection": "close", **headers})
            if conn.sock is not None:
                conn.sock.settimeout(min(60, self._remaining()))
            response = conn.getresponse()
            self._check()
            if conn.sock is not None:
                conn.sock.settimeout(min(60, self._remaining()))
            if response.status in (301, 302, 303, 307, 308):
                raise ProbeError("redirect rejected")
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise ProbeError("encoded response rejected")
            return conn, response, watchdog
        except BaseException:
            watchdog.cancel(); watchdog.join(timeout=0.1)
            conn.close()
            raise

    @staticmethod
    def _close_request(conn, response, watchdog):
        watchdog.cancel()
        try:
            response.close()
        finally:
            conn.close()
            watchdog.join(timeout=0.1)

    def head(self):
        last = None
        for attempt in range(3):
            try:
                conn, r, watchdog = self._request("HEAD", {})
                try:
                    if r.status != 200:
                        raise ProbeError("HEAD must return 200")
                    raw = r.getheader("Content-Length")
                    if raw is None or not raw.isdecimal():
                        raise ProbeError("invalid archive Content-Length")
                    self.size = int(raw)
                    if not (1 <= self.size <= MAX_ARCHIVE):
                        raise ProbeError("archive size outside bound")
                    self.validator = _validator(r.headers)
                    return
                finally:
                    self._close_request(conn, r, watchdog)
            except ProbeError:
                raise
            except (OSError, http.client.HTTPException) as e:
                last = e
                if attempt < 2:
                    self._check(); self.sleep(min((0.5, 1.0)[attempt], self._remaining()))
        raise ProbeError("HEAD failed after retries") from last

    def _range(self, start, end):
        if start < 0 or end < start or end >= self.size or end - start + 1 > BLOCK:
            raise ProbeError("invalid range")
        key = start // BLOCK
        if key in self.cache:
            self.cache.move_to_end(key)
            data = self.cache[key]
            return data[start - key * BLOCK:end - key * BLOCK + 1]
        block_start = key * BLOCK
        block_end = min(self.size - 1, block_start + BLOCK - 1)
        last = None
        for attempt in range(3):
            try:
                vname, vvalue = self.validator
                conn, r, watchdog = self._request("GET", {"Range": f"bytes={block_start}-{block_end}", "If-Range": vvalue})
                try:
                    if r.status != 206:
                        raise ProbeError("range response must be 206")
                    expected_cr = f"bytes {block_start}-{block_end}/{self.size}"
                    if r.getheader("Content-Range") != expected_cr:
                        raise ProbeError("incorrect Content-Range")
                    if r.getheader("Content-Length") != str(block_end - block_start + 1):
                        raise ProbeError("incorrect range Content-Length")
                    if r.getheader(vname) != vvalue:
                        raise ProbeError("range validator changed")
                    length = block_end - block_start + 1
                    if self.received + length > MAX_RECEIVED:
                        raise ProbeError("received-byte budget exceeded")
                    data = bytearray()
                    while len(data) < length:
                        self._check()
                        if conn.sock is not None:
                            conn.sock.settimeout(min(60, self._remaining()))
                        chunk = r.read(min(65536, length - len(data)))
                        self._check()
                        if not chunk:
                            raise ProbeError("truncated range body")
                        if self.received + len(chunk) > MAX_RECEIVED:
                            raise ProbeError("received-byte budget exceeded")
                        self.received += len(chunk)
                        data.extend(chunk)
                    if conn.sock is not None:
                        conn.sock.settimeout(min(60, self._remaining()))
                    extra = r.read(1)
                    if extra:
                        if self.received >= MAX_RECEIVED:
                            raise ProbeError("received-byte budget exceeded")
                        self.received += len(extra)
                        raise ProbeError("oversized range body")
                    self._check()
                    self.cache[key] = bytes(data)
                    self.cache.move_to_end(key)
                    while len(self.cache) > CACHE_BLOCKS:
                        self.cache.popitem(last=False)
                    return bytes(data[start - block_start:end - block_start + 1])
                finally:
                    self._close_request(conn, r, watchdog)
            except ProbeError:
                raise
            except (OSError, http.client.HTTPException, socket.timeout) as e:
                last = e
                if attempt < 2:
                    self._check(); self.sleep(min((0.5, 1.0)[attempt], self._remaining()))
        raise ProbeError("range failed after retries") from last

    def read(self, start, length):
        if length < 0 or length > MAX_CDIR + 65557 or start < 0 or start + length > self.size:
            raise ProbeError("read outside bounded archive range")
        out = bytearray()
        while length:
            self._check()
            take = min(length, BLOCK - (start % BLOCK))
            out.extend(self._range(start, start + take - 1))
            start += take; length -= take
        return bytes(out)

    def directory(self):
        # The EOCD is the last candidate whose fixed header and declared comment
        # end exactly at EOF. Signatures inside a comment are candidates too, so
        # validate the entire candidate (including its central directory) before
        # selecting it; a malformed later candidate must not hide an earlier one.
        tail_len = min(self.size, 65557)
        tail_start = self.size - tail_len
        tail = self.read(tail_start, tail_len)
        signature = b"PK\x05\x06"
        search_end = len(tail)
        last_error = None
        while True:
            pos = tail.rfind(signature, 0, search_end)
            if pos < 0:
                break
            search_end = pos
            if pos + 22 > len(tail):
                continue
            comment = struct.unpack_from("<H", tail, pos + 20)[0]
            if pos + 22 + comment != len(tail):
                continue
            try:
                cd_off, cd_size = self._validate_eocd_candidate(tail, pos, tail_start)
            except ProbeError as exc:
                last_error = exc
                continue
            comment_start = tail_start + pos + 22
            comment_bytes = tail[pos + 22:]
            # zipfile performs its own signature scan in the comment. Record the
            # false signatures for _RangeFile to mask in metadata reads only.
            offsets = []
            scan = 0
            while True:
                found = comment_bytes.find(signature, scan)
                if found < 0:
                    break
                offsets.append(comment_start + found)
                scan = found + 1
            self._comment_signature_offsets = tuple(offsets)
            return cd_off, cd_size
        if last_error is not None:
            raise last_error
        raise ProbeError("EOCD not found")

    def _validate_eocd_candidate(self, tail, pos, tail_start):
        disk, cd_disk, disk_n, count, cd_size, cd_off, comment = struct.unpack_from("<HHHHIIH", tail, pos + 4)
        if disk or cd_disk or disk_n != count:
            raise ProbeError("unsupported/malformed EOCD")
        if count == 0xffff or cd_size == 0xffffffff or cd_off == 0xffffffff:
            raise ProbeError("ZIP64 sentinel values are not accepted")
        # ZIP64 locator, if present, occupies exactly the 20 bytes immediately
        # before classic EOCD. Validate its pointed-to record structurally; an
        # EOCD comment may contain these same bytes without being a ZIP64 archive.
        eocd_abs = tail_start + pos
        if pos >= 20 and tail[pos - 20:pos - 16] == b"PK\x06\x07":
            locator = tail[pos - 20:pos]
            _, zip64_disk, zip64_off, disks = struct.unpack("<4sIQI", locator)
            if zip64_disk != 0 or disks != 1 or zip64_off + 56 > eocd_abs - 20:
                raise ProbeError("malformed ZIP64 locator")
            record = self.read(zip64_off, 56)
            sig, record_size, made, needed, disk, cd_disk, disk_n64, count64, cd_size64, cd_off64 = struct.unpack("<4sQHHIIQQQQ", record)
            if sig != b"PK\x06\x06" or record_size < 44 or zip64_off + 12 + record_size != eocd_abs - 20:
                raise ProbeError("malformed ZIP64 EOCD record")
            if disk != 0 or cd_disk != 0 or disk_n64 != count64:
                raise ProbeError("malformed ZIP64 EOCD counts/disks")
            if count64 > MAX_ENTRIES or cd_size64 > MAX_CDIR or cd_off64 + cd_size64 > zip64_off:
                raise ProbeError("ZIP64 central directory exceeds bounds")
            raise ProbeError("ZIP64 EOCD structures are not accepted")
        if count > MAX_ENTRIES or cd_size > MAX_CDIR or cd_off + cd_size > eocd_abs:
            raise ProbeError("central directory exceeds bounds")
        directory = self.read(cd_off, cd_size)
        # Validate fixed-size central records and entry count before ZipFile builds ZipInfo objects.
        i = n = 0
        while i < len(directory):
            if directory[i:i+4] != b"PK\x01\x02" or i + 46 > len(directory):
                raise ProbeError("malformed central directory record")
            fn, ex, cm = struct.unpack_from("<HHH", directory, i + 28)
            comp = struct.unpack_from("<I", directory, i + 20)[0]
            uncomp = struct.unpack_from("<I", directory, i + 24)[0]
            disk_start = struct.unpack_from("<H", directory, i + 34)[0]
            local_off = struct.unpack_from("<I", directory, i + 42)[0]
            if uncomp == 0xffffffff or comp == 0xffffffff or disk_start == 0xffff or local_off == 0xffffffff:
                raise ProbeError("per-entry ZIP64 sentinel values are not accepted")
            size = 46 + fn + ex + cm
            if size > len(directory) - i:
                raise ProbeError("central directory record overrun")
            extra_start = i + 46 + fn
            extra_end = extra_start + ex
            cursor = extra_start
            while cursor < extra_end:
                if extra_end - cursor < 4:
                    raise ProbeError("truncated central-directory extra-field header")
                field_id, field_size = struct.unpack_from("<HH", directory, cursor)
                cursor += 4
                if field_size > extra_end - cursor:
                    raise ProbeError("central-directory extra-field overrun")
                if field_id == 0x0001:
                    raise ProbeError("ZIP64 extra fields are not accepted")
                cursor += field_size
            i += size; n += 1
            if n > MAX_ENTRIES:
                raise ProbeError("central directory entry count exceeds bound")
        if i != len(directory) or n != count:
            raise ProbeError("central directory count mismatch")
        return cd_off, cd_size

    def runtime_inventory(self):
        """Summarize executable/library names and ZIP sizes without opening members."""
        try:
            self.head()
            self.directory()
            with zipfile.ZipFile(_RangeFile(self), "r") as zf:
                entries = zf.infolist()
                if len(entries) > MAX_ENTRIES:
                    raise ProbeError("entry cap exceeded")
                summary = _runtime_candidates(entries)
            summary.update({"requests": self.requests, "received_bytes": self.received})
            return summary
        finally:
            self.close()

    def extract(self, destination=None):
        temp = None
        try:
            self.head()
            self.directory()
            temp = Path(tempfile.mkdtemp(prefix="oracle-probe-", dir=destination))
            # Resolve the newly-created root once so it and all descendant paths
            # use the same Windows canonical spelling (including 8.3 aliases).
            # Keep temp assigned before resolving so the exception path can still
            # remove the directory if canonicalization itself fails.
            temp = temp.resolve(strict=True)
            total_out = selected = 0
            seen = set()
            component_spellings = {}
            # zipfile is given a seekable bounded adapter, not a full archive download.
            with zipfile.ZipFile(_RangeFile(self), "r") as zf:
                entries = zf.infolist()
                if len(entries) > MAX_ENTRIES:
                    raise ProbeError("entry cap exceeded")
                project_candidates = _project_candidates(entries)
                dependency_candidates = _dependency_candidates(entries)
                for info in entries:
                    self._check()
                    normalized, parts = _safe_member(info)
                    suffix = PurePosixPath(normalized).suffix.lower()
                    source_candidate = normalized.startswith(PREFIXES) and suffix in SUFFIXES
                    build_metadata_candidate = normalized.startswith(BUILD_METADATA_PREFIX) and suffix in BUILD_METADATA_SUFFIXES
                    exact_dependency_candidate = normalized in EXACT_DEPENDENCY_MEMBERS
                    if info.is_dir() or not (source_candidate or build_metadata_candidate or exact_dependency_candidate):
                        continue
                    if info.flag_bits & 1 or info.file_size > MAX_MEMBER_OUT or info.compress_size > MAX_COMPRESSED:
                        raise ProbeError("selected member size/encryption bound exceeded")
                    selected += 1
                    if selected > MAX_SELECTED:
                        raise ProbeError("selected member count exceeded")
                    key = normalized.casefold()
                    if key in seen:
                        raise ProbeError("duplicate/case-fold collision")
                    seen.add(key)
                    for index in range(1, len(parts) + 1):
                        folded = tuple(part.casefold() for part in parts[:index])
                        spelling = tuple(parts[:index])
                        prior = component_spellings.setdefault(folded, spelling)
                        if prior != spelling:
                            raise ProbeError("case-fold-colliding path component")
                    target = temp.joinpath(*parts)
                    cursor = temp
                    for part in parts[:-1]:
                        cursor = cursor / part
                        if cursor.exists() or cursor.is_symlink():
                            if cursor.is_symlink() or not cursor.is_dir():
                                raise ProbeError("unsafe destination component")
                        else:
                            cursor.mkdir()
                    _reject_reparse(temp, target.parent)
                    written = 0
                    with zf.open(info, "r") as src, target.open("xb") as out:
                        while True:
                            self._check()
                            chunk = src.read(65536)
                            if not chunk:
                                break
                            if written + len(chunk) > MAX_MEMBER_OUT or total_out + len(chunk) > MAX_TOTAL_OUT:
                                raise ProbeError("actual decompressed-byte cap exceeded")
                            out.write(chunk); written += len(chunk); total_out += len(chunk)
                    if written != info.file_size:
                        raise ProbeError("decompressed size differs from ZIP metadata")
            return temp, {"members": selected, "bytes": total_out, "requests": self.requests, "received_bytes": self.received,
                          "project_candidates": project_candidates,
                          "dependency_candidates": dependency_candidates}
        except BaseException:
            if temp is not None:
                shutil.rmtree(temp, ignore_errors=True)
            raise
        finally:
            self.close()


def _project_candidates(entries):
    """Return a bounded, path-only summary of project candidates in the ZIP index."""
    counts = {suffix: 0 for suffix in sorted(PROJECT_SUFFIXES)}
    candidates = []
    total = 0
    for info in entries:
        if info.is_dir():
            continue
        suffix = PurePosixPath(info.filename.replace("\\", "/")).suffix.lower()
        if suffix not in counts:
            continue
        total += 1
        counts[suffix] += 1
        if len(candidates) < MAX_CANDIDATE_PATHS:
            normalized, _ = _safe_member(info)
            candidates.append(normalized)

    truncated = total > len(candidates)
    header = (f"project_candidates total={total} sln={counts['.sln']} "
              f"slnx={counts['.slnx']} vcxproj={counts['.vcxproj']} "
              f"shown={len(candidates)} truncated={str(truncated).lower()}")
    lines = [header]
    used = len((header + "\n").encode("utf-8"))
    bounded = []
    for path in candidates:
        line = f"project_candidate_path={path}"
        size = len((line + "\n").encode("utf-8"))
        # Reserve room for an explicit truncation marker if not all candidates fit.
        marker_size = len("project_candidates_truncated=true\n".encode("utf-8"))
        if used + size + (marker_size if truncated or len(bounded) + 1 < len(candidates) else 0) > MAX_CANDIDATE_OUTPUT:
            truncated = True
            break
        bounded.append(line)
        used += size
    if len(bounded) < total:
        truncated = True
    if truncated:
        marker = "project_candidates_truncated=true"
        marker_size = len((marker + "\n").encode("utf-8"))
        while bounded and used + marker_size > MAX_CANDIDATE_OUTPUT:
            removed = bounded.pop()
            used -= len((removed + "\n").encode("utf-8"))
        lines[0] = header.replace(f"shown={len(candidates)}", f"shown={len(bounded)}").replace(
            f"truncated={str(total > len(candidates)).lower()}", "truncated=true")
        lines.extend(bounded)
        lines.append(marker)
    else:
        lines.extend(bounded)
    output = "\n".join(lines)
    if len((output + "\n").encode("utf-8")) > MAX_CANDIDATE_OUTPUT:
        raise ProbeError("project candidate output bound exceeded")
    return {"count": total, "sln": counts[".sln"], "slnx": counts[".slnx"],
            "vcxproj": counts[".vcxproj"], "lines": lines}


def _dependency_candidates(entries):
    """Return bounded path-only index matches for the exact unresolved include basenames."""
    candidates = []
    total = 0
    counts = {name: 0 for name in sorted(DEPENDENCY_BASENAMES)}
    for info in entries:
        if info.is_dir():
            continue
        basename = info.filename.replace("\\", "/").rsplit("/", 1)[-1].casefold()
        if basename not in DEPENDENCY_BASENAMES:
            continue
        total += 1
        counts[basename] += 1
        if len(candidates) < MAX_DEPENDENCY_CANDIDATE_PATHS:
            normalized, _ = _safe_member(info)
            candidates.append(normalized)

    truncated = total > len(candidates)
    marker = "dependency_candidates_truncated=true"
    bounded = []
    for path in candidates:
        line = f"dependency_candidate_path={path}"
        proposed_shown = len(bounded) + 1
        proposed_truncated = truncated or proposed_shown < total
        header = (f"dependency_candidates total={total} shown={proposed_shown} "
                  f"truncated={str(proposed_truncated).lower()} "
                  f"eritypes.h={counts['eritypes.h']} experi.inc={counts['experi.inc']} "
                  f"esl_object.h={counts['esl_object.h']}")
        proposed = [header, *bounded, line] + ([marker] if proposed_truncated else [])
        if len(("\n".join(proposed) + "\n").encode("utf-8")) > MAX_DEPENDENCY_CANDIDATE_OUTPUT:
            truncated = True
            break
        bounded.append(line)
    truncated = truncated or len(bounded) < total
    header = (f"dependency_candidates total={total} shown={len(bounded)} "
              f"truncated={str(truncated).lower()} eritypes.h={counts['eritypes.h']} "
              f"experi.inc={counts['experi.inc']} esl_object.h={counts['esl_object.h']}")
    lines = [header, *bounded]
    if truncated:
        lines.append(marker)
    if len(("\n".join(lines) + "\n").encode("utf-8")) > MAX_DEPENDENCY_CANDIDATE_OUTPUT:
        raise ProbeError("dependency candidate output bound exceeded")
    return {"count": total, "shown": len(bounded), "truncated": truncated,
            "eritypes.h": counts["eritypes.h"], "experi.inc": counts["experi.inc"],
            "esl_object.h": counts["esl_object.h"], "lines": lines}


def _is_directory(info):
    """Recognize ZIP directory entries by name and Unix/DOS attributes."""
    import stat
    mode = (info.external_attr >> 16) & 0xffff
    dos_attributes = info.external_attr & 0xffff
    return info.is_dir() or stat.S_ISDIR(mode) or bool(dos_attributes & 0x10)


def _runtime_candidates(entries):
    """Bounded central-directory-only .exe/.dll inventory (never reads payloads)."""
    counts = {".dll": 0, ".exe": 0}
    candidates = []
    total = 0
    for info in entries:
        if _is_directory(info):
            continue
        suffix = PurePosixPath(info.filename.replace("\\", "/")).suffix.lower()
        if suffix not in counts:
            continue
        total += 1
        counts[suffix] += 1
        if len(candidates) < MAX_RUNTIME_CANDIDATES:
            try:
                normalized, _ = _safe_member(info)
            except ProbeError:
                continue
            candidates.append((normalized, int(info.file_size), int(info.compress_size), suffix))

    shown = list(candidates)
    truncated = total > len(shown)
    marker = "runtime_candidates_truncated=true"
    while True:
        header = (f"runtime_candidates total={total} exe={counts['.exe']} dll={counts['.dll']} "
                  f"shown={len(shown)} truncated={str(truncated).lower()}")
        lines = [header, *(f"runtime_candidate suffix={suffix} size={size} compressed_size={compressed} path={path}"
                            for path, size, compressed, suffix in shown)]
        if truncated:
            lines.append(marker)
        rendered = "\n".join(lines) + "\n"
        if len(rendered.encode("utf-8")) <= MAX_RUNTIME_CANDIDATE_OUTPUT:
            break
        if not shown:
            raise ProbeError("runtime candidate output bound exceeded")
        shown.pop()
        truncated = True
    return {"count": total, "exe": counts[".exe"], "dll": counts[".dll"],
            "shown": len(shown), "truncated": truncated, "lines": lines}


def _safe_member(info):
    import stat
    mode = (info.external_attr >> 16) & 0xffff
    if stat.S_ISLNK(mode):
        raise ProbeError("symlink entry rejected")
    name = info.filename.replace("\\", "/")
    if name.startswith("/") or name.startswith("//") or re.match(r"^[A-Za-z]:", name):
        raise ProbeError("absolute/drive/UNC path rejected")
    parts = name.rstrip("/").split("/")
    if not parts or any(p in ("", ".", "..") for p in parts):
        raise ProbeError("unsafe path component")
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update(f"COM{i}" for i in range(1, 10))
    reserved.update(f"LPT{i}" for i in range(1, 10))
    for part in parts:
        if part.endswith((".", " ")):
            raise ProbeError("trailing dot/space in path component")
        if any(unicodedata.category(ch) == "Cc" or ch in '<>:"/\\\\|?*' for ch in part):
            raise ProbeError("Windows-invalid character in path component")
        device_base = part.split(".", 1)[0].rstrip(". ").upper()
        if device_base in reserved:
            raise ProbeError("Windows reserved device name")
    return "/".join(parts), parts


def _reject_reparse(root, parent):
    import stat
    root = root.resolve()
    current = root
    for part in parent.relative_to(root).parts:
        current /= part
        st = current.lstat()
        if stat.S_ISLNK(st.st_mode) or (hasattr(st, "st_file_attributes") and st.st_file_attributes & 0x400):
            raise ProbeError("symlink/reparse destination rejected")


class _RangeFile:
    def __init__(self, remote): self.remote, self.pos = remote, 0
    def seek(self, offset, whence=0):
        if whence == 0: self.pos = offset
        elif whence == 1: self.pos += offset
        elif whence == 2: self.pos = self.remote.size + offset
        else: raise ValueError("bad whence")
        if self.pos < 0: raise OSError("negative seek")
        return self.pos
    def tell(self): return self.pos
    def read(self, n=-1):
        if n is None or n < 0: n = self.remote.size - self.pos
        n = min(n, self.remote.size - self.pos)
        start = self.pos
        data = bytearray(self.remote.read(start, n))
        end = start + len(data)
        # This is a metadata-only view for zipfile's EOCD scan. The remote
        # archive and extraction payload reads remain byte-for-byte unchanged.
        for signature_start in self.remote._comment_signature_offsets:
            left = max(start, signature_start)
            right = min(end, signature_start + 4)
            if left < right:
                data[left - start:right - start] = b"\x00" * (right - left)
        self.pos += len(data)
        return bytes(data)
    def readable(self): return True
    def seekable(self): return True


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination")
    parser.add_argument("--runtime-inventory", action="store_true",
                        help="list bounded .exe/.dll paths and ZIP sizes without extracting members")
    args = parser.parse_args(argv)
    remote = RemoteZip()
    try:
        if args.runtime_inventory:
            summary = remote.runtime_inventory()
            print(f"metadata_only=true requests={summary['requests']} received_bytes={summary['received_bytes']}")
            print("range reads are block-aligned; received bytes may include adjacent member payload bytes")
            for line in summary["lines"]:
                print(line)
            return 0
        root, summary = remote.extract(args.destination)
        print(f"members={summary['members']} bytes={summary['bytes']} requests={summary['requests']} received_bytes={summary['received_bytes']}")
        for line in summary["project_candidates"]["lines"]:
            print(line)
        for line in summary["dependency_candidates"]["lines"]:
            print(line)
        print(f"extraction_root={root}")
    except (ProbeError, OSError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        print(f"probe failed: {type(exc).__name__}: {exc}")
        return 1
    finally:
        remote.close()
    return 0

if __name__ == "__main__": raise SystemExit(main())
