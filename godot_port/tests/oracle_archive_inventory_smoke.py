#!/usr/bin/env python3
"""Exercise ZIP central-directory inventory using synthetic archives only."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

ROOT = Path(__file__).resolve().parents[2]
INVENTORY_SCRIPT = ROOT / "godot_port" / "tools" / "oracle_archive_inventory.py"
EXPECTED_DIGEST = "0123456789abcdef" * 4


def run_inventory(archive: Path, runner_temp: Path, digest: str = EXPECTED_DIGEST) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["RUNNER_TEMP"] = str(runner_temp)
    return subprocess.run(
        [sys.executable, str(INVENTORY_SCRIPT), str(archive), digest],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=20,
        check=False,
    )


def main() -> None:
    inventory_symbols = runpy.run_path(str(INVENTORY_SCRIPT), run_name="oracle_inventory_smoke_module")
    unsafe_suffix = "`"
    colliding_label = inventory_symbols["_safe_suffix_display"](unsafe_suffix)
    collision_summary = inventory_symbols["_build_suffix_summary"](
        sorted([(unsafe_suffix, 1), (colliding_label, 2)])
    )
    if len(collision_summary) != 2 or sorted(collision_summary.values()) != [1, 2]:
        raise AssertionError("colliding sanitized suffix labels overwrote a count")
    if any(len(label) > 240 for label in collision_summary):
        raise AssertionError("colliding suffix labels were not length-bounded")
    collision_label = next(label for label in collision_summary if label != colliding_label)
    chained_summary = inventory_symbols["_build_suffix_summary"](
        sorted([(unsafe_suffix, 1), (colliding_label, 2), (collision_label, 3)])
    )
    if len(chained_summary) != 3 or sorted(chained_summary.values()) != [1, 2, 3]:
        raise AssertionError("suffix collision fallback did not avoid a second label collision")

    scratch_parent = Path(os.environ.get("RUNNER_TEMP") or "/home").resolve(strict=True)
    if not str(scratch_parent).startswith("/home/") and scratch_parent != Path("/home"):
        raise SystemExit(f"FAIL inventory smoke scratch path must be under /home: {scratch_parent}")

    with TemporaryDirectory(prefix="yzk-oracle-inventory-", dir=str(scratch_parent)) as root_name:
        root = Path(root_name)
        runner_temp = root / "runner-temp"
        runner_temp.mkdir()
        archive = runner_temp / "synthetic-sdk.zip"
        with zipfile.ZipFile(archive, mode="w", compression=zipfile.ZIP_STORED) as fixture:
            fixture.writestr("EntisGLS/Cotopha.sln", "fixture-content-must-not-leak")
            fixture.writestr("EntisGLS/Cotopha/Source/sample.cpp", "synthetic source")
            fixture.writestr("EntisGLS/Cotopha/Include/sample.hpp", "synthetic header")
            fixture.writestr("EntisGLS/bin/sample.exe", "synthetic executable")
            fixture.writestr("EntisGLS/bin/sample.dylib", "synthetic shared library")
            long_binary_name = "binary/" + ("`" * 500) + ".exe"
            fixture.writestr(long_binary_name, "synthetic executable")
            suffix_attack_name = "suffix.bad" + ("`" * 500)
            fixture.writestr(suffix_attack_name, "suffix attack payload")
            fixture.writestr("marker.bad`[truncated]", "marker suffix payload")
            fixture.writestr("docs/readme.txt", "fixture-content-must-not-leak")
            fixture.writestr("SDK/CMakeLists.txt", "synthetic build file")
            fixture.writestr("A!bad\nname.vcxproj", "synthetic build file")
            fixture.writestr("A!quote```path.sln", "synthetic build file")
            link = zipfile.ZipInfo("SDK/metadata-link.sln")
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            fixture.writestr(link, "target-name-only")
            for index in range(90):
                fixture.writestr(f"projects/p{index:03d}/project.vcxproj", "synthetic project")
            for index in range(70):
                fixture.writestr(f"extensions/item.ext{index:03d}", "synthetic extension")
            for index in range(45):
                fixture.writestr(f"root{index:03d}/plain.data", "synthetic data")
            for index in range(85):
                fixture.writestr(f"EntisGLS/Source/unit{index:03d}.cpp", "synthetic source")
                fixture.writestr(f"EntisGLS/bin/worker{index:03d}.dll", "synthetic executable")

        before_digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        result = run_inventory(archive, runner_temp)
        if result.returncode != 0:
            raise AssertionError(f"inventory rejected valid synthetic ZIP: {result.stderr}")
        if any(secret in result.stdout for secret in (
            "fixture-content-must-not-leak",
            "synthetic source",
            "synthetic executable",
            "synthetic shared library",
            "suffix attack payload",
            "marker suffix payload",
        )):
            raise AssertionError("inventory exposed member contents")
        if "\\u0060" not in result.stdout or "\\u000a" not in result.stdout:
            raise AssertionError(f"Markdown/control characters were not escaped in member names: {result.stdout!r}")

        try:
            json_text = result.stdout.split("```json\n", 1)[1].split("\n```", 1)[0]
            inventory = json.loads(json_text)
        except (IndexError, json.JSONDecodeError) as error:
            raise AssertionError(f"inventory did not emit bounded JSON metadata: {error}") from error

        if inventory["archive_sha256"] != EXPECTED_DIGEST:
            raise AssertionError("inventory did not bind the caller-verified digest")
        if inventory["archive_size_bytes"] != archive.stat().st_size:
            raise AssertionError("inventory reported the wrong archive size")
        if inventory["central_directory_member_count"] != 13 + 90 + 70 + 45 + 85 + 85:
            raise AssertionError("inventory reported the wrong central-directory member count")
        if inventory["source_file_count"] != 87 or inventory["binary_or_library_count"] != 88:
            raise AssertionError("source/binary metadata counts are incorrect")
        if len(inventory["source_member_name_candidates"]) != 80 or not inventory["source_member_name_candidates_truncated"]:
            raise AssertionError("source member-name listing did not obey its output bound")
        if "EntisGLS/Cotopha/Source/sample.cpp" not in inventory["source_member_name_candidates"]:
            raise AssertionError("source member-name listing omitted the fixture source path")
        if len(inventory["runtime_binary_member_name_candidates"]) != 80 or not inventory["runtime_binary_member_name_candidates_truncated"]:
            raise AssertionError("runtime binary name listing did not obey its output bound")
        if "EntisGLS/bin/sample.exe" not in inventory["runtime_binary_member_name_candidates"]:
            raise AssertionError("runtime binary listing omitted the fixture executable path")
        if "EntisGLS/bin/sample.dylib" not in inventory["runtime_binary_member_name_candidates"]:
            raise AssertionError("runtime binary listing omitted the fixture shared-library path")
        long_candidate = next((
            name for name in inventory["runtime_binary_member_name_candidates"]
            if name.startswith("binary/")
        ), None)
        if long_candidate is None or "\\u0060" not in long_candidate or "[truncated]" not in long_candidate:
            raise AssertionError("long binary member name was not safely escaped and truncated")
        all_candidate_names = (
            inventory["build_entrypoint_candidates"]
            + inventory["source_member_name_candidates"]
            + inventory["runtime_binary_member_name_candidates"]
            + [item["name"] for item in inventory["top_level_member_counts"]]
        )
        if any(len(name) > 240 for name in all_candidate_names):
            raise AssertionError("candidate member name exceeded the display-length bound")
        if inventory["symlink_metadata_count"] != 1:
            raise AssertionError("symlink metadata was not counted")
        if len(inventory["build_entrypoint_candidates"]) != 80:
            raise AssertionError("build candidate listing did not obey its output bound")
        if not inventory["build_entrypoint_candidates_truncated"]:
            raise AssertionError("candidate truncation indicator was missing")
        suffix_labels = inventory["file_suffix_counts"]
        if len(suffix_labels) > 64:
            raise AssertionError("extension count output exceeded its bound")
        if any("```" in label or len(label) > 240 for label in suffix_labels):
            raise AssertionError("suffix labels were not escaped and length-bounded")
        if not any(label.startswith(".bad") and "[safe#" in label for label in suffix_labels):
            raise AssertionError("unsafe long suffix label was not hashed after truncation")
        if not any(".bad\\u0060[truncated][safe#" in label for label in suffix_labels):
            raise AssertionError("literal [truncated] suffix text was mistaken for the truncation marker")
        if len(inventory["top_level_member_counts"]) > 40:
            raise AssertionError("top-level directory output exceeded its bound")
        if "central-directory metadata only" not in inventory["inspection_scope"]:
            raise AssertionError("inventory did not state its metadata-only scope")
        if hashlib.sha256(archive.read_bytes()).hexdigest() != before_digest:
            raise AssertionError("inventory modified the synthetic archive")

        outside_archive = root / "outside.zip"
        outside_archive.write_bytes(archive.read_bytes())
        outside = run_inventory(outside_archive, runner_temp)
        if outside.returncode == 0 or "inside RUNNER_TEMP" not in outside.stderr:
            raise AssertionError("inventory accepted an archive outside RUNNER_TEMP")

        malformed = runner_temp / "malformed.zip"
        malformed.write_text("not a ZIP", encoding="utf-8")
        malformed_result = run_inventory(malformed, runner_temp)
        if malformed_result.returncode == 0 or "central-directory metadata" not in malformed_result.stderr:
            raise AssertionError("inventory accepted malformed ZIP metadata")

        invalid_digest = run_inventory(archive, runner_temp, "not-a-digest")
        if invalid_digest.returncode == 0 or "64 hexadecimal" not in invalid_digest.stderr:
            raise AssertionError("inventory accepted an invalid expected SHA-256")

    print("PASS bounded synthetic ZIP central-directory inventory; no extraction or member reads")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, subprocess.TimeoutExpired, zipfile.BadZipFile) as error:
        print(f"FAIL Oracle archive inventory smoke: {error}", file=sys.stderr)
        raise SystemExit(1) from error
