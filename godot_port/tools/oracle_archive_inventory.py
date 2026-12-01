#!/usr/bin/env python3
"""Emit a bounded inventory from ZIP central-directory metadata only.

No member is extracted, decompressed, opened, installed, built, or executed.
The script is intended for the manually gated CI Oracle-inventory job.
"""
from __future__ import annotations

import argparse
from bisect import insort
from collections import Counter
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import resource
import stat
import sys
import zipfile

MAX_ARCHIVE_BYTES = 4_000_000_000
MAX_MEMBER_COUNT = 100_000
MAX_BUILD_ENTRIES = 80
MAX_SOURCE_ENTRIES = 80
MAX_RUNTIME_BINARY_ENTRIES = 80
MAX_TOP_LEVEL_ENTRIES = 40
MAX_SUFFIX_TYPES = 64
MAX_DISPLAY_NAME = 240
ADDRESS_SPACE_LIMIT = 2 * 1024 * 1024 * 1024
BUILD_FILENAMES = {"makefile", "cmakelists.txt", "build.ninja"}
BUILD_SUFFIXES = {".sln", ".slnx", ".vcxproj", ".dsp", ".dsw", ".mak", ".cmake"}
SOURCE_SUFFIXES = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx"}
BINARY_SUFFIXES = {".dll", ".exe", ".lib", ".a", ".so", ".dylib"}
RUNTIME_BINARY_SUFFIXES = {".dll", ".exe", ".so", ".dylib"}


class InventoryError(Exception):
    """Input archive or metadata exceeded the inventory contract."""


def _set_memory_limit() -> None:
    if not hasattr(resource, "RLIMIT_AS"):
        raise InventoryError("address-space limit support is unavailable")
    try:
        _soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        cap = ADDRESS_SPACE_LIMIT if hard == resource.RLIM_INFINITY else min(ADDRESS_SPACE_LIMIT, hard)
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
    except (OSError, ValueError) as error:
        raise InventoryError("could not apply inventory memory ceiling") from error


def _safe_display_name_parts(name: str) -> tuple[str, bool]:
    truncation_suffix = "[truncated]"
    prefix_limit = MAX_DISPLAY_NAME - len(truncation_suffix)
    escaped_parts: list[str] = []
    escaped_length = 0
    truncated = False
    for char in name:
        codepoint = ord(char)
        if codepoint < 0x20 or codepoint == 0x7F or char == "`":
            fragment = f"\\u{codepoint:04x}"
        else:
            fragment = char
        if escaped_length + len(fragment) > prefix_limit:
            truncated = True
            break
        escaped_parts.append(fragment)
        escaped_length += len(fragment)
    escaped = "".join(escaped_parts)
    if truncated:
        escaped += truncation_suffix
    return escaped, truncated


def _safe_display_name(name: str) -> str:
    # Escape control characters and Markdown fences before returning bounded metadata.
    return _safe_display_name_parts(name)[0]


def _retain_bounded_candidate(candidates: list[tuple[str, str]], name: str, limit: int) -> bool:
    """Keep the lexicographically smallest bounded sample; report whether any item was omitted."""
    item = (name.casefold(), name)
    if len(candidates) < limit:
        insort(candidates, item)
        return False
    if item < candidates[-1]:
        insort(candidates, item)
        candidates.pop()
    return True


def _suffix_digest(name: str) -> str:
    digest = hashlib.sha256()
    digest.update(len(name).to_bytes(8, byteorder="big", signed=False))
    for start in range(0, len(name), 1024):
        digest.update(name[start : start + 1024].encode("utf-8", errors="surrogatepass"))
    return digest.hexdigest()


def _safe_suffix_display(name: str) -> str:
    display, truncated = _safe_display_name_parts(name)
    if display == name:
        return display
    marker = f"[safe#{_suffix_digest(name)[:12]}]"
    if truncated:
        display = display[: -len("[truncated]")]
    return display[: MAX_DISPLAY_NAME - len(marker)] + marker


def _build_suffix_summary(suffix_items: list[tuple[str, int]]) -> dict[str, int]:
    summary: dict[str, int] = {}
    for suffix, count in suffix_items[:MAX_SUFFIX_TYPES]:
        label = _safe_suffix_display(suffix)
        if label in summary:
            prefix, truncated = _safe_display_name_parts(suffix)
            if truncated:
                prefix = prefix[: -len("[truncated]")]
            digest = _suffix_digest(suffix)
            collision_index = 0
            while True:
                serial = f"-{collision_index}" if collision_index else ""
                marker = f"[collision#{digest}{serial}]"
                candidate = prefix[: MAX_DISPLAY_NAME - len(marker)] + marker
                if candidate not in summary:
                    label = candidate
                    break
                collision_index += 1
        summary[label] = count
    return summary


def _inside(root: Path, target: Path) -> bool:
    try:
        target.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_archive_path(raw_path: str) -> tuple[Path, int]:
    runner_temp_value = os.environ.get("RUNNER_TEMP", "")
    if not runner_temp_value:
        raise InventoryError("RUNNER_TEMP is required")
    runner_temp = Path(runner_temp_value).resolve(strict=True)
    candidate = Path(raw_path)
    if candidate.is_symlink():
        raise InventoryError("archive path must not be a symlink")
    try:
        archive = candidate.resolve(strict=True)
        metadata = archive.stat()
    except OSError as error:
        raise InventoryError("archive path is unavailable") from error
    if not _inside(runner_temp, archive):
        raise InventoryError("archive must remain inside RUNNER_TEMP")
    if not stat.S_ISREG(metadata.st_mode):
        raise InventoryError("archive must be a regular file")
    if metadata.st_size <= 0 or metadata.st_size > MAX_ARCHIVE_BYTES:
        raise InventoryError("archive size is outside the configured bound")
    return archive, metadata.st_size


def _build_inventory(archive_path: Path, archive_size: int, expected_sha256: str) -> dict[str, object]:
    if len(expected_sha256) != 64 or any(char not in "0123456789abcdefABCDEF" for char in expected_sha256):
        raise InventoryError("expected SHA-256 must be 64 hexadecimal characters")

    _set_memory_limit()
    try:
        with zipfile.ZipFile(archive_path, mode="r") as zip_file:
            entries = zip_file.infolist()
    except (OSError, zipfile.BadZipFile, zipfile.LargeZipFile, MemoryError) as error:
        raise InventoryError("could not read bounded ZIP central-directory metadata") from error

    if len(entries) > MAX_MEMBER_COUNT:
        raise InventoryError("ZIP member count exceeds the configured bound")

    suffix_counts: Counter[str] = Counter()
    top_level_counts: Counter[str] = Counter()
    build_candidates: list[tuple[str, str]] = []
    source_candidates: list[tuple[str, str]] = []
    runtime_binary_candidates: list[tuple[str, str]] = []
    build_candidates_truncated = False
    source_candidates_truncated = False
    runtime_binary_candidates_truncated = False
    source_count = 0
    binary_count = 0
    directory_count = 0
    encrypted_count = 0
    symlink_count = 0
    total_uncompressed_bytes = 0

    for entry in entries:
        name = entry.filename
        normalized = name.replace("\\", "/")
        suffix = PurePosixPath(normalized.rstrip("/")).suffix.lower()
        if entry.is_dir():
            directory_count += 1
        else:
            suffix_counts[suffix or "[no-extension]"] += 1
            total_uncompressed_bytes += entry.file_size
            if suffix in SOURCE_SUFFIXES:
                source_count += 1
                if _retain_bounded_candidate(source_candidates, _safe_display_name(name), MAX_SOURCE_ENTRIES):
                    source_candidates_truncated = True
            if suffix in BINARY_SUFFIXES:
                binary_count += 1
            if suffix in RUNTIME_BINARY_SUFFIXES:
                if _retain_bounded_candidate(runtime_binary_candidates, _safe_display_name(name), MAX_RUNTIME_BINARY_ENTRIES):
                    runtime_binary_candidates_truncated = True
            basename = PurePosixPath(normalized.rstrip("/")).name.lower()
            if suffix in BUILD_SUFFIXES or basename in BUILD_FILENAMES:
                if _retain_bounded_candidate(build_candidates, _safe_display_name(name), MAX_BUILD_ENTRIES):
                    build_candidates_truncated = True
        if normalized:
            top_level = normalized.split("/", 1)[0]
            if top_level:
                top_level_counts[top_level] += 1
        if entry.flag_bits & 0x1:
            encrypted_count += 1
        unix_mode = (entry.external_attr >> 16) & 0xFFFF
        if stat.S_ISLNK(unix_mode):
            symlink_count += 1

    build_entries = [name for _sort_key, name in build_candidates]
    source_entries = [name for _sort_key, name in source_candidates]
    runtime_binary_entries = [name for _sort_key, name in runtime_binary_candidates]
    top_level = [
        {"name": _safe_display_name(name), "members": count}
        for name, count in sorted(top_level_counts.items(), key=lambda item: item[0].casefold())[:MAX_TOP_LEVEL_ENTRIES]
    ]
    suffix_items = sorted(suffix_counts.items())
    suffix_summary = _build_suffix_summary(suffix_items)
    return {
        "archive_sha256": expected_sha256.lower(),
        "archive_size_bytes": archive_size,
        "central_directory_member_count": len(entries),
        "directory_entry_count": directory_count,
        "encrypted_member_count": encrypted_count,
        "symlink_metadata_count": symlink_count,
        "total_uncompressed_size_bytes_from_metadata": total_uncompressed_bytes,
        "source_file_count": source_count,
        "source_member_name_candidates": source_entries,
        "source_member_name_candidates_truncated": source_candidates_truncated,
        "binary_or_library_count": binary_count,
        "runtime_binary_member_name_candidates": runtime_binary_entries,
        "runtime_binary_member_name_candidates_truncated": runtime_binary_candidates_truncated,
        "file_suffix_counts": suffix_summary,
        "additional_suffix_type_count": max(0, len(suffix_items) - MAX_SUFFIX_TYPES),
        "top_level_member_counts": top_level,
        "build_entrypoint_candidates": build_entries,
        "build_entrypoint_candidates_truncated": build_candidates_truncated,
        "inspection_scope": "ZIP central-directory metadata only; no member data read or extracted",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="downloaded archive under RUNNER_TEMP")
    parser.add_argument("expected_sha256", help="digest already verified by the workflow")
    args = parser.parse_args()

    try:
        archive, archive_size = _validate_archive_path(args.archive)
        inventory = _build_inventory(archive, archive_size, args.expected_sha256)
    except InventoryError as error:
        print(f"Oracle ZIP inventory rejected input: {error}", file=sys.stderr)
        return 1

    json_text = json.dumps(inventory, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    print("## Official Oracle archive metadata inventory")
    print()
    print("> Provisional SHA-256 pin confirms byte identity to the reviewed download only; it is not publisher-authenticated provenance or compatibility evidence.")
    print()
    print("```json")
    print(json_text)
    print("```")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
