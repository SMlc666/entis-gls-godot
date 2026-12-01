#!/usr/bin/env bash
# Synthetic guard tests only: fake metadata and loopback HTTP only; no external network or Oracle/runtime access.
set -euo pipefail

readonly CHECKER="$(cd "$(dirname "${BASH_SOURCE[0]}")/../tools" && pwd)/oracle_metadata_preflight.sh"

unset ORACLE_AUTHORIZATION_REF ORACLE_ARTIFACT_REF ORACLE_ARTIFACT_VERSION \
  ORACLE_ARTIFACT_SHA256 ORACLE_ARTIFACT_PROVENANCE_REF ORACLE_RUNNER_POLICY \
  ORACLE_HARNESS_REVISION ORACLE_SCENARIO_MANIFEST_SHA256 ORACLE_OUTPUT_POLICY_REF

run_checker() {
  local output status
  status=0
  output="$(bash "$CHECKER" 2>&1)" || status=$?
  printf '%s\n' "$status" "$output"
}

assert_contains() {
  [[ "$1" == *"$2"* ]] || { printf 'Expected output marker missing: %s\n' "$2" >&2; exit 1; }
}

assert_not_contains() {
  [[ "$1" != *"$2"* ]] || { printf '%s\n' 'Unexpected value leakage detected.' >&2; exit 1; }
}

# Empty/missing configuration fails closed and names the missing fields only.
result="$(run_checker)"
[[ "${result%%$'\n'*}" == 1 ]]
assert_contains "$result" 'NOT_READY'
assert_contains "$result" 'ORACLE_AUTHORIZATION_REF'
assert_not_contains "$result" 'private-marker-empty'
ORACLE_AUTHORIZATION_REF=''
export ORACLE_AUTHORIZATION_REF
result="$(run_checker)"
[[ "${result%%$'\n'*}" == 1 ]]
assert_contains "$result" 'Missing variable names: ORACLE_AUTHORIZATION_REF'
assert_not_contains "$result" 'private-marker-empty'
unset ORACLE_AUTHORIZATION_REF

# Supply synthetic values, including sentinels that must never appear in output.
export ORACLE_AUTHORIZATION_REF='auth-synthetic-authorization-marker'
export ORACLE_ARTIFACT_REF='artifact://synthetic/fake-object@immutable-001'
export ORACLE_ARTIFACT_VERSION='fake-version-1'
export ORACLE_ARTIFACT_SHA256='0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef'
export ORACLE_ARTIFACT_PROVENANCE_REF='provenance-synthetic-marker'
export ORACLE_RUNNER_POLICY='runner-policy-initial-test'
export ORACLE_HARNESS_REVISION='harness-revision-fake-001'
export ORACLE_SCENARIO_MANIFEST_SHA256='abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789'
export ORACLE_OUTPUT_POLICY_REF='output-policy-synthetic-marker'

# Each digest is independently checked; malformed values do not appear in output.
ORACLE_ARTIFACT_SHA256='not-a-digest-secret-marker'
export ORACLE_ARTIFACT_SHA256
result="$(run_checker)"
[[ "${result%%$'\n'*}" == 1 ]]
assert_contains "$result" 'Invalid variable names: ORACLE_ARTIFACT_SHA256'
assert_not_contains "$result" 'not-a-digest-secret-marker'

ORACLE_ARTIFACT_SHA256='0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef'
export ORACLE_ARTIFACT_SHA256
ORACLE_SCENARIO_MANIFEST_SHA256='bad-manifest-secret-marker'
export ORACLE_SCENARIO_MANIFEST_SHA256
result="$(run_checker)"
[[ "${result%%$'\n'*}" == 1 ]]
assert_contains "$result" 'Invalid variable names: ORACLE_SCENARIO_MANIFEST_SHA256'
assert_not_contains "$result" 'bad-manifest-secret-marker'

# Runner policy is a descriptive reference: token shape passes without
# approving, selecting, or provisioning the named runner policy.
ORACLE_SCENARIO_MANIFEST_SHA256='abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789'
export ORACLE_SCENARIO_MANIFEST_SHA256
ORACLE_RUNNER_POLICY='github-hosted-windows-2025'
export ORACLE_RUNNER_POLICY
result="$(run_checker)"
[[ "${result%%$'\n'*}" == 0 ]]
assert_contains "$result" 'METADATA_PRESENT_ONLY'
assert_not_contains "$result" 'github-hosted-windows-2025'

# Malformed policy syntax is reported by name only, never by its value.
ORACLE_RUNNER_POLICY='invalid runner policy secret marker'
export ORACLE_RUNNER_POLICY
result="$(run_checker)"
[[ "${result%%$'\n'*}" == 1 ]]
assert_contains "$result" 'Invalid variable names: ORACLE_RUNNER_POLICY'
assert_not_contains "$result" 'invalid runner policy secret marker'

# Valid fake metadata means only that metadata has the expected shape.
ORACLE_RUNNER_POLICY='runner-policy-reference-001'
export ORACLE_RUNNER_POLICY
result="$(run_checker)"
[[ "${result%%$'\n'*}" == 0 ]]
assert_contains "$result" 'METADATA_PRESENT_ONLY'
assert_contains "$result" 'not license verification, runner readiness, Oracle execution, or compatibility evidence'
# Every value supplied above is checked. Failure diagnostics intentionally reveal
# neither the leaked value nor its variable name/value pair.
for marker in \
  auth-synthetic-authorization-marker \
  artifact://synthetic/fake-object@immutable-001 \
  fake-version-1 \
  0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef \
  provenance-synthetic-marker \
  runner-policy-reference-001 \
  harness-revision-fake-001 \
  abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789 \
  output-policy-synthetic-marker; do
  assert_not_contains "$result" "$marker"
done

# Narrow heuristic only: catch obvious shell command substitutions/backticks
# and selected command names. This is neither a sandbox nor general proof.
checker_source="$(< "$CHECKER")"
if [[ "$checker_source" =~ \$\( ]] || [[ "$checker_source" == *'`'* ]] || \
   [[ "$checker_source" =~ (^|[[:space:]])(curl|wget|git|godot|wine|powershell\.exe|Invoke-WebRequest)([[:space:]]|$) ]]; then
  printf '%s\n' 'Unexpected command-launch/network/runtime surface in checker.' >&2
  exit 1
fi

# Static policy guard only: it never dispatches the workflow or accesses assets.
TEST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 "$TEST_DIR/oracle_hash_bootstrap_guard_smoke.py"
python3 "$TEST_DIR/oracle_hash_bootstrap_transfer_smoke.py"
python3 "$TEST_DIR/oracle_artifact_inventory_guard_smoke.py"
python3 "$TEST_DIR/oracle_archive_inventory_smoke.py"

printf '%s\n' 'Oracle metadata preflight, hash-bootstrap, and archive-inventory synthetic guards passed.'
