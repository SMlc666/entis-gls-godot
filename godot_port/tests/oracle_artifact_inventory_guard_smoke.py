#!/usr/bin/env python3
"""Static safety guard for the manually gated CI-only Oracle ZIP inventory."""
from __future__ import annotations

from pathlib import Path
import re
import sys

from oracle_hash_bootstrap_guard_smoke import HELPER, GuardError, check_helper_source

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "official-artifact-inventory.yml"
CALLER = ROOT / ".github" / "workflows" / "asset-free-runtime.yml"
INVENTORY = ROOT / "godot_port" / "tools" / "oracle_archive_inventory.py"


def fail(message: str) -> None:
    raise GuardError(message)


def require(pattern: str, text: str, description: str) -> re.Match[str]:
    match = re.search(pattern, text, re.MULTILINE | re.DOTALL)
    if match is None:
        fail(f"required structure missing: {description}")
    return match


def check_workflow(source: str) -> None:
    event_start = source.find("\non:")
    permissions_start = source.find("\npermissions:", event_start + 1)
    if event_start < 0 or permissions_start < 0:
        fail("workflow event/permissions blocks are missing")
    event_block = source[event_start + 1 : permissions_start].rstrip()
    if "workflow_dispatch:" in event_block or "pull_request:" in event_block or "\n  push:" in event_block:
        fail("inventory workflow must only be callable through its owner-gated caller")
    require(
        r"(?ms)^on:\n  workflow_call:\n    inputs:\n      confirm_inventory:\n"
        r"        description: \"[^\"]+\"\n        type: boolean\n        required: true\Z",
        event_block,
        "reusable workflow requires explicit inventory confirmation",
    )
    if "permissions:\n  contents: read" not in source:
        fail("workflow token permissions must be read-only")
    require(r"(?m)^    runs-on: ubuntu-24\.04$", source, "GitHub-hosted Ubuntu runner")
    require(r"(?m)^    timeout-minutes: 260$", source, "bounded download job timeout with transfer margin")
    require(r"(?m)^    permissions:\n      contents: read$", source, "job token permissions are read-only")
    for required in (
        "inputs.confirm_inventory == true",
        "github.repository == 'SMlc666/entis-gls-godot'",
        "github.actor == 'SMlc666'",
        "github.ref == 'refs/heads/compat/native-runtime-audit'",
        "github.workflow_ref == 'SMlc666/entis-gls-godot/.github/workflows/asset-free-runtime.yml@refs/heads/compat/native-runtime-audit'",
        "ORACLE_ARTIFACT_SHA256: ${{ vars.ORACLE_ARTIFACT_SHA256 }}",
        'download_metadata="$(bash godot_port/tools/download_official_oracle_archive.sh "$archive")"',
        'if [[ "${digest,,}" != "${ORACLE_ARTIFACT_SHA256,,}" ]]; then',
        'timeout --signal=TERM --kill-after=10s 180s',
        'python3 godot_port/tools/oracle_archive_inventory.py "$archive" "$digest"',
        "GITHUB_STEP_SUMMARY",
        "provisional TOFU",
        "No archive member is extracted, decompressed, opened, installed, built, launched, executed, cached, or uploaded.",
        "trap 'rm -rf -- \"$download_dir\"' EXIT",
    ):
        if required not in source:
            fail(f"required inventory workflow contract missing: {required}")
    if source.count("uses:") != 1 or "uses: actions/checkout@v4" not in source:
        fail("workflow may only check out the reviewed repository code")
    if "persist-credentials: false" not in source or "fetch-depth: 1" not in source:
        fail("checkout must be shallow and must not persist credentials")
    if "secrets." in source or "GITHUB_TOKEN" in source or "upload-artifact" in source or "actions/cache" in source:
        fail("inventory workflow must not expose secrets, tokens, caches, or artifacts")
    for forbidden in ("unzip ", "7z ", "tar ", "godot ", "wine ", "powershell", "wget "):
        if forbidden in source:
            fail(f"forbidden inventory workflow capability {forbidden!r}")
    if source.index('if [[ "${digest,,}"') > source.index("python3 godot_port/tools/oracle_archive_inventory.py"):
        fail("digest pin must be checked before archive inventory")


def check_caller(source: str) -> None:
    require(
        r"(?ms)^  workflow_dispatch:\n    inputs:\n"
        r"      hash_only_bootstrap:\n        description: \"[^\"]+\"\n"
        r"        type: boolean\n        required: true\n        default: false\n"
        r"      oracle_archive_inventory:\n        description: \"[^\"]+\"\n"
        r"        type: boolean\n        required: true\n        default: false$",
        source,
        "both manual Oracle actions default to false",
    )
    for job in ("synthetic-fixtures", "native-codec-fixtures"):
        match = require(
            rf"(?ms)^  {job}:\n.*?^    if: >-\n(?P<condition>.*?)(?=^    runs-on:)",
            source,
            f"{job} dispatch exclusion",
        )
        condition = match.group("condition")
        if "inputs.hash_only_bootstrap != true" not in condition or "inputs.oracle_archive_inventory != true" not in condition:
            fail(f"{job} must skip both metadata-only Oracle dispatch modes")
    require(
        r"(?ms)^  official-artifact-inventory:\n"
        r"    name: Official artifact metadata inventory \(CI only\)\n"
        r"    if: >-\n"
        r"      github\.event_name == 'workflow_dispatch' &&\n"
        r"      github\.ref == 'refs/heads/compat/native-runtime-audit' &&\n"
        r"      inputs\.oracle_archive_inventory == true &&\n"
        r"      inputs\.hash_only_bootstrap != true &&\n"
        r"      github\.repository == 'SMlc666/entis-gls-godot' &&\n"
        r"      github\.actor == 'SMlc666'\n"
        r"    uses: \.\/\.github\/workflows\/official-artifact-inventory\.yml\n"
        r"    with:\n      confirm_inventory: \$\{\{ inputs\.oracle_archive_inventory \}\}\n"
        r"    permissions:\n      contents: read$",
        source,
        "owner-only manual local reusable-workflow caller",
    )


def check_inventory_script(source: str) -> None:
    for required in (
        "MAX_ARCHIVE_BYTES = 4_000_000_000",
        "MAX_MEMBER_COUNT = 100_000",
        "MAX_BUILD_ENTRIES = 80",
        "MAX_SOURCE_ENTRIES = 80",
        "MAX_RUNTIME_BINARY_ENTRIES = 80",
        "MAX_TOP_LEVEL_ENTRIES = 40",
        "MAX_SUFFIX_TYPES = 64",
        "MAX_DISPLAY_NAME = 240",
        "ADDRESS_SPACE_LIMIT = 2 * 1024 * 1024 * 1024",
        "resource.setrlimit(resource.RLIMIT_AS",
        "Path(runner_temp_value).resolve(strict=True)",
        "candidate.is_symlink()",
        "_inside(runner_temp, archive)",
        "zipfile.ZipFile(archive_path, mode=\"r\")",
        "entries = zip_file.infolist()",
        "entry.flag_bits & 0x1",
        "stat.S_ISLNK(unix_mode)",
        "RUNTIME_BINARY_SUFFIXES = {\".dll\", \".exe\", \".so\", \".dylib\"}",
        "BINARY_SUFFIXES = {\".dll\", \".exe\", \".lib\", \".a\", \".so\", \".dylib\"}",
        "def _safe_display_name_parts(name: str) -> tuple[str, bool]:",
        "prefix_limit = MAX_DISPLAY_NAME - len(truncation_suffix)",
        "if escaped_length + len(fragment) > prefix_limit:",
        "return escaped, truncated",
        "display, truncated = _safe_display_name_parts(name)",
        "if truncated:\n        display = display[: -len(\"[truncated]\")]",
        "def _retain_bounded_candidate(candidates: list[tuple[str, str]], name: str, limit: int) -> bool:",
        "if len(candidates) < limit:",
        "candidates.pop()",
        "MAX_BUILD_ENTRIES):",
        "MAX_SOURCE_ENTRIES):",
        "MAX_RUNTIME_BINARY_ENTRIES):",
        "def _suffix_digest(name: str) -> str:",
        "def _safe_suffix_display(name: str) -> str:",
        "def _build_suffix_summary(suffix_items: list[tuple[str, int]]) -> dict[str, int]:",
        "hashlib.sha256()",
        "label = _safe_suffix_display(suffix)",
        "if label in summary:",
        "if candidate not in summary:",
        "summary[label] = count",
        "suffix_summary = _build_suffix_summary(suffix_items)",
        "MAX_TOP_LEVEL_ENTRIES]",
        "MAX_SUFFIX_TYPES]",
        "central-directory metadata only; no member data read or extracted",
    ):
        if required not in source:
            fail(f"required bounded metadata-only parser behavior missing: {required}")
    for forbidden in (
        ".extract(", ".extractall(", ".open(", ".read(", "read_bytes(",
        "subprocess", "Popen(", "os.system(", "urllib", "requests.",
        "http.client", "socket.", "godot", "wine", "powershell",
    ):
        if forbidden in source:
            fail(f"archive inventory parser has forbidden content/network/exec surface {forbidden!r}")


def expect_rejected(label: str, checker, source: str) -> None:
    try:
        checker(source)
    except GuardError:
        return
    fail(f"guard accepted unsafe mutation: {label}")


def main() -> None:
    workflow_source = WORKFLOW.read_text(encoding="utf-8")
    caller_source = CALLER.read_text(encoding="utf-8")
    inventory_source = INVENTORY.read_text(encoding="utf-8")
    helper_source = HELPER.read_text(encoding="utf-8")
    try:
        check_workflow(workflow_source)
        check_caller(caller_source)
        check_inventory_script(inventory_source)
        check_helper_source(helper_source)
        workflow_mutations = [
            ("remove owner actor gate", workflow_source.replace("github.actor == 'SMlc666'", "github.actor == 'other-user'", 1)),
            ("allow pull request trigger", workflow_source.replace("  workflow_call:", "  pull_request:\n  workflow_call:", 1)),
            ("select self-hosted runner", workflow_source.replace("runs-on: ubuntu-24.04", "runs-on: self-hosted", 1)),
            ("skip digest verification", workflow_source.replace('if [[ "${digest,,}" != "${ORACLE_ARTIFACT_SHA256,,}" ]]; then', "if false; then", 1)),
            ("upload proprietary archive", workflow_source.replace("timeout --signal=TERM", "uses: actions/upload-artifact@v4\n          timeout --signal=TERM", 1)),
            ("extract archive members", workflow_source.replace("python3 godot_port/tools/oracle_archive_inventory.py", "unzip \"$archive\" -d \"$download_dir\"\n          python3 godot_port/tools/oracle_archive_inventory.py", 1)),
            ("remove archive cleanup", workflow_source.replace("trap 'rm -rf -- \"$download_dir\"' EXIT", "# cleanup removed", 1)),
        ]
        caller_mutations = [
            ("remove owner actor gate", caller_source.replace("      github.actor == 'SMlc666'\n", "", 1)),
            ("default inventory confirmation true", caller_source.replace("        default: false", "        default: true", 1)),
            ("run inventory on a push", caller_source.replace("github.event_name == 'workflow_dispatch'", "github.event_name == 'push'")),
            ("use external reusable workflow", caller_source.replace("uses: ./.github/workflows/official-artifact-inventory.yml", "uses: attacker/oracle/.github/workflows/inventory.yml@main", 1)),
            ("run fixture suites during inventory", caller_source.replace("inputs.oracle_archive_inventory != true", "inputs.oracle_archive_inventory == false", 1)),
            ("allow inventory alongside hash-only job", caller_source.replace("      inputs.oracle_archive_inventory == true &&\n      inputs.hash_only_bootstrap != true &&\n", "      inputs.oracle_archive_inventory == true &&\n", 1)),
        ]
        inventory_mutations = [
            ("remove memory ceiling", inventory_source.replace("resource.setrlimit(resource.RLIMIT_AS", "# resource limit removed", 1)),
            ("remove runner temp confinement", inventory_source.replace("if not _inside(runner_temp, archive):", "if False:", 1)),
            ("extract members", inventory_source.replace("entries = zip_file.infolist()", "zip_file.extractall(\"/tmp/oracle\")\n            entries = zip_file.infolist()", 1)),
            ("remove build candidate retention bound", inventory_source.replace("build_candidates, _safe_display_name(name), MAX_BUILD_ENTRIES)", "build_candidates, _safe_display_name(name), MAX_MEMBER_COUNT)", 1)),
            ("remove source candidate retention bound", inventory_source.replace("source_candidates, _safe_display_name(name), MAX_SOURCE_ENTRIES)", "source_candidates, _safe_display_name(name), MAX_MEMBER_COUNT)", 1)),
            ("remove runtime-binary candidate retention bound", inventory_source.replace("runtime_binary_candidates, _safe_display_name(name), MAX_RUNTIME_BINARY_ENTRIES)", "runtime_binary_candidates, _safe_display_name(name), MAX_MEMBER_COUNT)", 1)),
            ("remove candidate-list memory cap", inventory_source.replace("if len(candidates) < limit:", "if True:", 1)),
            ("emit raw suffix labels", inventory_source.replace("label = _safe_suffix_display(suffix)", "label = suffix", 1)),
            ("remove suffix collision detection", inventory_source.replace("if label in summary:", "if False:", 1)),
            ("allow colliding suffix overwrite", inventory_source.replace("if candidate not in summary:", "if True:", 1)),
            ("treat literal truncation text as generated marker", inventory_source.replace("if truncated:\n        display = display[: -len(\"[truncated]\")]", "if display.endswith(\"[truncated]\"):\n        display = display[: -len(\"[truncated]\")]", 1)),
            ("remove incremental name-display bound", inventory_source.replace("if escaped_length + len(fragment) > prefix_limit:", "if False:", 1)),
        ]
        for label, mutated in workflow_mutations:
            if mutated == workflow_source:
                fail(f"workflow mutation fixture did not apply: {label}")
            expect_rejected(label, check_workflow, mutated)
        for label, mutated in caller_mutations:
            if mutated == caller_source:
                fail(f"caller mutation fixture did not apply: {label}")
            expect_rejected(label, check_caller, mutated)
        for label, mutated in inventory_mutations:
            if mutated == inventory_source:
                fail(f"inventory mutation fixture did not apply: {label}")
            expect_rejected(label, check_inventory_script, mutated)
    except GuardError as error:
        print(f"FAIL Oracle archive inventory guard: {error}", file=sys.stderr)
        raise SystemExit(1) from error
    count = len(workflow_mutations) + len(caller_mutations) + len(inventory_mutations)
    print(f"PASS Oracle archive inventory structure and {count} mutation guards")


if __name__ == "__main__":
    main()
