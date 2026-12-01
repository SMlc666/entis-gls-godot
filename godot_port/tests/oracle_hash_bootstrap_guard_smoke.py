#!/usr/bin/env python3
"""Structural guard for the manual Oracle hash-only transfer workflow.

Checks the workflow, shared downloader, caller gates, and representative unsafe
mutations. This is not a general YAML security proof or sandbox; it never
fetches the official archive, dispatches a job, launches a runtime, or accesses
game assets.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "official-artifact-hash-bootstrap.yml"
HELPER = ROOT / "godot_port" / "tools" / "download_official_oracle_archive.sh"
CALLER_WORKFLOW = ROOT / ".github" / "workflows" / "asset-free-runtime.yml"


class GuardError(Exception):
    pass


def fail(message: str) -> None:
    raise GuardError(message)


def require(pattern: str, text: str, description: str, flags: int = 0) -> re.Match[str]:
    match = re.search(pattern, text, flags)
    if match is None:
        fail(f"required structure missing: {description}")
    return match


def check_helper_source(source: str) -> None:
    for pattern, description in (
        (r"(?m)^readonly source_url='https://www\.entis\.jp/gls/bin/EntisGLS4\.07\.03\.zip'$", "fixed official HTTPS source"),
        (r"(?m)^readonly max_bytes=4000000000$", "4 GB hard transfer bound"),
        (r"(?m)^readonly total_timeout_seconds=14400$", "four-hour total deadline"),
        (r"(?m)^readonly attempt_timeout_seconds=1200$", "20-minute per-attempt deadline"),
        (r"(?m)^readonly max_attempts=12$", "bounded retry count"),
        (r"(?m)^readonly retry_delay_seconds=10$", "bounded retry delay"),
        (r"(?m)^if \[\[ \"\$archive_parent\" != \"\$runner_temp\" && \"\$archive_parent\" != \"\$runner_temp\"/\* \]\]; then$", "archive path confinement to runner temp"),
        (r"(?m)^if \[\[ -e \"\$archive\" \|\| -L \"\$archive\" \|\| -e \"\$response_headers\" \|\| -L \"\$response_headers\" \]\]; then$", "reject pre-existing and symlink output files"),
        (r"(?m)^trap 'rm -f -- \"\$response_headers\"; if \(\( exit_status != 0 \)\); then rm -f -- \"\$archive\"; fi' EXIT$", "failure cleanup of partial archive"),
        (r'(?m)^ulimit -S -f "\$\(\(max_bytes / 1024\)\)"$', "soft per-file size limit"),
        (r'(?m)^ulimit -H -f "\$\(\(max_bytes / 1024\)\)"$', "hard per-file size limit"),
        (r"(?m)^\s*curl_args=\(curl --fail --silent --show-error --location$", "single guarded curl argument array"),
        (r"(?m)^\s+--proto '=https' --proto-redir '=https' --max-redirs 0$", "HTTPS-only transfer and redirects denied"),
        (r"(?m)^\s+--max-filesize \"\$max_bytes\" --header 'Accept-Encoding: identity'$", "curl size limit and identity encoding"),
        (r"(?m)^\s+--write-out '%\{http_code\}'\)$", "capture status without raw curl output"),
        (r"(?m)^\s*curl_args\+=\(--continue-at - --header \"If-Range: \$resume_validator\"\)$", "resume only with If-Range validator"),
        (r"(?m)^while \(\( attempt < max_attempts \)\); do$", "bounded retry loop"),
        (r"if \(\( remaining_seconds <= 0 \)\); then", "total deadline enforcement"),
        (r"elif \[\[ \"\$http_status\" == 200 \]\]; then", "fresh bytes accepted only from HTTP 200"),
        (r"validator_matches=0", "typed validator type and value matching"),
        (r"resume_validator_type.*last-modified", "Last-Modified validator fallback"),
        (r"elif \[\[ \"\$http_status\" != 206 \]\] \|\| \(\( validator_matches == 0 \)\)", "resumed response status and validator validation"),
        (r"\^bytes\[\[:space:\]\]\(\[0-9\]\+\)-\(\[0-9\]\+\)/\(\[0-9\]\+\)\$", "full Content-Range syntax"),
        (r"if \[\[ \"\$range_start\" != \"\$bytes_before\"", "exact resumed offset validation"),
        (r"range_total_value <= 0 \|\| range_total_value > max_bytes", "range total bounded by max bytes"),
        (r"range_end_value \+ 1 != range_total_value", "complete successful range required"),
        (r"bytes_after != range_total_value", "final size must match range total"),
        (r"is_retryable_failure \"\$curl_status\" \"\$http_status\"", "explicit retryable error allowlist"),
        (r"http_status=000", "invalid/missing status fails closed"),
        (r"raw curl diagnostics suppressed", "raw curl diagnostics withheld"),
        (r"exit_status=0", "successful archive retained for caller inspection"),
        (r"printf '%s\\t%s\\t%s\\t%s\\t%s\\t%s\\t%s\\n'", "bounded TSV metadata output"),
    ):
        require(pattern, source, description)

    require(
        r'if \[\[ "\$http_status" == 000 \]\] && \(\( curl_status != 0 \)\); then\s+# A no-response transport failure cannot be validated as HTTP 206\..*?bytes_after != bytes_before',
        source,
        "resumed no-response failure preserves only unchanged partial bytes",
        re.S,
    )
    if 'digest="$(sha256sum -- "$archive" | cut -d \' \' -f 1)"' not in source:
        fail("hash calculation after validated download missing")
    if '[[ "$1" =~ ^\\"[!#-~]*\\"$ ]]' not in source:
        fail("strong ETag validator missing")
    if "is_valid_last_modified()" not in source or "date -u -d" not in source:
        fail("strict Last-Modified validator validation missing")
    if 'runner_temp="$(realpath -e -- "$RUNNER_TEMP")"' not in source:
        fail("canonical runner-temp root missing")
    if source.count("curl_args=(curl") != 1 or re.search(r"(?m)^\s*curl(?:\s|$)", source):
        fail("expected one guarded curl array and no direct curl invocation")
    if 'http_status="$("${curl_args[@]}" 2>/dev/null)"' not in source:
        fail("raw curl diagnostics must remain suppressed")
    for forbidden in (
        "wget ", "unzip ", "7z ", "python", "godot ", "wine ", "powershell",
        "actions/upload-artifact", "actions/cache", "secrets.", "GITHUB_TOKEN",
        "yosuga.csx", ".noa", ".mei", ".eri", ".mio",
    ):
        if forbidden in source:
            fail(f"forbidden downloader capability marker {forbidden!r}")


def check_workflow_source(source: str) -> None:
    event_start = source.find("\non:\n")
    permissions_start = source.find("\npermissions:", event_start + 1)
    if event_start < 0 or permissions_start < 0:
        fail("could not locate workflow event block")
    event_block = source[event_start + 1 : permissions_start].rstrip("\n")
    require(
        r'\Aon:\n  workflow_dispatch:\n    inputs:\n      confirm_download:\n'
        r'        description: "[^"]+"\n        type: boolean\n'
        r'        required: true\n        default: false\n  workflow_call:\n    inputs:\n'
        r'      confirm_download:\n        description: "[^"]+"\n'
        r"        type: boolean\n        required: true\Z",
        event_block,
        "manual confirmation defaults false and reusable caller confirmation is required",
    )
    if "permissions:\n  contents: read" not in source:
        fail("top-level token permissions must be read-only")
    require(r"(?m)^    permissions:\n      contents: read$", source, "job token permissions are read-only")
    require(r"(?m)^    timeout-minutes: 260$", source, "bounded hash job timeout")
    require(
        r"(?ms)^    if: >-\n"
        r"      inputs\.confirm_download == true &&\n"
        r"      \(\n"
        r"        \(\n"
        r"          github\.ref == 'refs/heads/main' &&\n"
        r"          github\.workflow_ref == 'SMlc666/entis-gls-godot/\.github/workflows/official-artifact-hash-bootstrap\.yml@refs/heads/main'\n"
        r"        \) \|\|\n"
        r"        \(\n"
        r"          github\.ref == 'refs/heads/compat/native-runtime-audit' &&\n"
        r"          github\.workflow_ref == 'SMlc666/entis-gls-godot/\.github/workflows/asset-free-runtime\.yml@refs/heads/compat/native-runtime-audit'\n"
        r"        \)\n"
        r"      \)$",
        source,
        "confirmed dispatch from main or exact same-repository caller ref",
    )
    jobs_start = source.find("\njobs:\n")
    if jobs_start < 0:
        fail("jobs block missing")
    jobs_block = source[jobs_start + len("\njobs:\n") :]
    if re.findall(r"(?m)^  ([A-Za-z0-9_-]+):$", jobs_block) != ["hash-only"]:
        fail("expected exactly one hash-only job")
    if re.findall(r"(?m)^(      - name:.*)$", jobs_block) != [
        "      - name: Check out the reviewed transfer helper without persisted credentials",
        "      - name: Download and hash package (no extraction or execution)",
    ]:
        fail("expected checkout plus one hash-only execution step")
    require(r"(?m)^        uses: actions/checkout@v4$", source, "only the pinned checkout action")
    require(r"(?m)^          persist-credentials: false$", source, "checkout does not persist credentials")
    require(r"(?m)^          fetch-depth: 1$", source, "shallow checkout")
    if 'download_metadata="$(bash godot_port/tools/download_official_oracle_archive.sh "$archive")"' not in source:
        fail("call to shared guarded downloader missing")
    require(
        r"""(?m)^          printf 'ORACLE_ARTIFACT_SHA256=%s \(provisional TOFU\)\\n' "\$digest"$""",
        source,
        "emit parsed provisional digest as one bounded job-log line",
    )
    require(r"(?m)^          trap 'rm -rf -- \"\$download_dir\"' EXIT$", source, "temporary archive deletion")
    for marker in (
        "Provisional TOFU", "SHA-256", "GITHUB_STEP_SUMMARY",
        "not extracted, inspected, installed, built, launched, or executed",
        "secrets.", "GITHUB_TOKEN", "vars.", "GITHUB_OUTPUT", "upload-artifact",
        "actions/cache", "YOSUGA_GAME_DIR", "curl ", "wget ", "godot ", "wine ",
    ):
        if marker in source and marker not in ("Provisional TOFU", "SHA-256", "GITHUB_STEP_SUMMARY", "not extracted, inspected, installed, built, launched, or executed"):
            fail(f"unexpected hash-workflow capability marker {marker!r}")
    if "actions/checkout@v4" not in source or source.count("uses:") != 1:
        fail("workflow may only check out repository code with the reviewed read-only action")
    if "run: |" not in source or source.count("run: |") != 1:
        fail("expected exactly one literal shell run block")


def check_caller_source(source: str) -> None:
    require(
        r'(?ms)^  workflow_dispatch:\n    inputs:\n      hash_only_bootstrap:\n'
        r'        description: "[^"\n]+"\n        type: boolean\n'
        r"        required: true\n        default: false$",
        source,
        "caller hash-only input defaults false",
    )
    require(
        r"(?ms)^  official-artifact-hash-bootstrap:\n"
        r"    name: Official artifact hash-only bootstrap\n"
        r"    if: >-\n"
        r"      github\.event_name == 'workflow_dispatch' &&\n"
        r"      github\.ref == 'refs/heads/compat/native-runtime-audit' &&\n"
        r"      inputs\.hash_only_bootstrap == true &&\n"
        r"      inputs\.oracle_archive_inventory != true &&\n"
        r"      github\.repository == 'SMlc666/entis-gls-godot'\n"
        r"    uses: \.\/\.github\/workflows\/official-artifact-hash-bootstrap\.yml\n"
        r"    with:\n      confirm_download: \$\{\{ inputs\.hash_only_bootstrap \}\}\n"
        r"    permissions:\n      contents: read$",
        source,
        "same-repository manually gated local reusable workflow caller",
    )
    for job in ("synthetic-fixtures", "native-codec-fixtures"):
        match = require(
            rf"(?ms)^  {job}:\n.*?^    if: >-\n(?P<condition>.*?)(?=^    runs-on:)",
            source,
            f"{job} condition",
        )
        condition = match.group("condition")
        if "inputs.hash_only_bootstrap != true" not in condition or "inputs.oracle_archive_inventory != true" not in condition:
            fail(f"{job} does not skip artifact-only dispatches")
    hash_job = source.split("  official-artifact-hash-bootstrap:", 1)[1].split("  official-artifact-inventory:", 1)[0]
    inventory_job = source.split("  official-artifact-inventory:", 1)[1].split("  oracle-metadata-preflight:", 1)[0]
    if "inputs.oracle_archive_inventory != true" not in hash_job or "inputs.hash_only_bootstrap != true" not in inventory_job:
        fail("hash-only and inventory jobs are not mutually exclusive")
    require(
        r"(?ms)^  oracle-metadata-preflight:\n.*?^    if: >-\n"
        r"      github\.event_name == 'pull_request' &&\n"
        r"      github\.event\.action == 'labeled' &&\n"
        r"      github\.event\.label\.name == 'oracle-preflight'",
        source,
        "metadata preflight remains label-only",
    )


def expect_rejected(label: str, checker, source: str) -> None:
    try:
        checker(source)
    except GuardError:
        return
    fail(f"guard accepted unsafe mutation: {label}")


def main() -> None:
    workflow_source = WORKFLOW.read_text(encoding="utf-8")
    helper_source = HELPER.read_text(encoding="utf-8")
    caller_source = CALLER_WORKFLOW.read_text(encoding="utf-8")
    try:
        check_workflow_source(workflow_source)
        check_helper_source(helper_source)
        check_caller_source(caller_source)
        workflow_mutations = [
            ("enable direct branch dispatch", workflow_source.replace("github.workflow_ref == 'SMlc666/entis-gls-godot/.github/workflows/asset-free-runtime.yml@refs/heads/compat/native-runtime-audit'", "true", 1)),
            ("remove explicit confirmation", workflow_source.replace("inputs.confirm_download == true", "true", 1)),
            ("default manual confirmation true", workflow_source.replace("        default: false", "        default: true", 1)),
            ("escalate token permissions", workflow_source.replace("      contents: read", "      contents: write", 1)),
            ("persist checkout token", workflow_source.replace("persist-credentials: false", "persist-credentials: true", 1)),
            ("add upload action", workflow_source.replace("uses: actions/checkout@v4", "uses: actions/upload-artifact@v4", 1)),
            ("launch Godot", workflow_source.replace("set -euo pipefail", "set -euo pipefail\n          godot --headless", 1)),
            ("add push trigger", workflow_source.replace("  workflow_dispatch:\n", "  push:\n  workflow_dispatch:\n", 1)),
            ("remove digest log line", workflow_source.replace('          printf \'ORACLE_ARTIFACT_SHA256=%s (provisional TOFU)\\n\' "$digest"\n', "", 1)),
            ("log captured downloader metadata instead of parsed digest", workflow_source.replace('          printf \'ORACLE_ARTIFACT_SHA256=%s (provisional TOFU)\\n\' "$digest"', '          printf \'ORACLE_ARTIFACT_SHA256=%s (provisional TOFU)\\n\' "$download_metadata"', 1)),
        ]
        helper_mutations = [
            ("follow redirects", helper_source.replace("--max-redirs 0", "--max-redirs 3", 1)),
            ("disable hard file-size limit", helper_source.replace('ulimit -H -f "$((max_bytes / 1024))"', "ulimit -H -f unlimited", 1)),
            ("remove validator matching", helper_source.replace("(( validator_matches == 0 ))", "(( validator_matches != 0 ))", 1)),
            ("route resumed status 000 through HTTP validation", helper_source.replace('if [[ "$http_status" == 000 ]] && (( curl_status != 0 )); then', 'if false; then', 1)),
            ("remove Last-Modified UTC validation", helper_source.replace("date -u -d", "date -d", 1)),
            ("remove range offset validation", helper_source.replace('[[ "$range_start" != "$bytes_before"', '[[ "$range_start" == "$bytes_before"', 1)),
            ("accept truncated range", helper_source.replace("range_end_value + 1 != range_total_value", "range_end_value + 1 == range_total_value", 1)),
            ("remove final size check", helper_source.replace("bytes_after != range_total_value", "bytes_after == range_total_value", 1)),
            ("remove retry bound", helper_source.replace("readonly max_attempts=12", "readonly max_attempts=0", 1)),
            ("remove total deadline", helper_source.replace("readonly total_timeout_seconds=14400", "readonly total_timeout_seconds=0", 1)),
            ("remove per-attempt deadline", helper_source.replace("readonly attempt_timeout_seconds=1200", "readonly attempt_timeout_seconds=0", 1)),
            ("remove curl byte cap", helper_source.replace('--max-filesize "$max_bytes"', "--max-filesize unlimited", 1)),
            ("expose curl diagnostics", helper_source.replace('http_status="$("${curl_args[@]}" 2>/dev/null)"', 'http_status="$("${curl_args[@]}" 2>&1)"', 1)),
            ("remove runner-temp confinement", helper_source.replace('if [[ "$archive_parent" != "$runner_temp" && "$archive_parent" != "$runner_temp"/* ]]; then', "if false; then", 1)),
            ("add external downloader", helper_source.replace("set -euo pipefail", "set -euo pipefail\nwget https://example.invalid/archive.zip", 1)),
            ("execute a runtime", helper_source.replace("set -euo pipefail", "set -euo pipefail\ngodot --headless", 1)),
        ]
        caller_mutations = [
            ("remove caller ref gate", caller_source.replace("      github.ref == 'refs/heads/compat/native-runtime-audit' &&\n", "", 1)),
            ("remove caller confirmation", caller_source.replace("      inputs.hash_only_bootstrap == true &&\n", "      true &&\n", 1)),
            ("use external reusable workflow", caller_source.replace("uses: ./.github/workflows/official-artifact-hash-bootstrap.yml", "uses: attacker/example/.github/workflows/hash.yml@main", 1)),
            ("grant reusable workflow write access", caller_source.replace("      confirm_download: ${{ inputs.hash_only_bootstrap }}\n    permissions:\n      contents: read\n\n  official-artifact-inventory:", "      confirm_download: ${{ inputs.hash_only_bootstrap }}\n    permissions:\n      contents: write\n\n  official-artifact-inventory:", 1)),
            ("run fixture suites on hash dispatch", caller_source.replace("inputs.hash_only_bootstrap != true", "inputs.hash_only_bootstrap == false", 1)),
            ("allow both artifact-only jobs", caller_source.replace("inputs.oracle_archive_inventory != true", "true", 1)),
            ("allow inventory alongside hash-only job", caller_source.replace("inputs.hash_only_bootstrap != true", "true", 1)),
        ]
        for label, mutated in workflow_mutations:
            if mutated == workflow_source:
                fail(f"workflow mutation did not apply: {label}")
            expect_rejected(label, check_workflow_source, mutated)
        for label, mutated in helper_mutations:
            if mutated == helper_source:
                fail(f"helper mutation did not apply: {label}")
            expect_rejected(label, check_helper_source, mutated)
        for label, mutated in caller_mutations:
            if mutated == caller_source:
                fail(f"caller mutation did not apply: {label}")
            expect_rejected(label, check_caller_source, mutated)
    except GuardError as error:
        print(f"FAIL Oracle hash-bootstrap guard: {error}", file=sys.stderr)
        raise SystemExit(1) from error
    count = len(workflow_mutations) + len(helper_mutations) + len(caller_mutations)
    print(f"PASS Oracle hash-bootstrap structure and {count} mutation guards")


if __name__ == "__main__":
    main()
