#!/usr/bin/env bash
set -euo pipefail

readonly script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
readonly scope_script="$script_dir/../tools/runtime_ci_scope.sh"
readonly temp_root="$(mktemp -d -- "${TMPDIR:-/tmp}/runtime-ci-scope-smoke.XXXXXX")"
trap 'rm -rf -- "$temp_root"' EXIT

repo="$temp_root/repo"
mkdir -p "$repo"
git -C "$repo" init -q
git -C "$repo" config user.name 'Runtime CI scope smoke'
git -C "$repo" config user.email 'runtime-ci-scope@example.invalid'
printf 'fixture\n' > "$repo/README.md"
git -C "$repo" add README.md
git -C "$repo" commit -qm 'base'
base_sha="$(git -C "$repo" rev-parse HEAD)"

printf 'docs only\n' > "$repo/CHANGELOG.md"
git -C "$repo" add CHANGELOG.md
git -C "$repo" commit -qm 'docs only'
docs_sha="$(git -C "$repo" rev-parse HEAD)"

printf 'extends runtime\n' > "$repo/runtime.gd"
git -C "$repo" add runtime.gd
git -C "$repo" commit -qm 'runtime change'
code_sha="$(git -C "$repo" rev-parse HEAD)"

run_case() {
  local label="$1" expected_quick="$2" expected_full="$3" expected_oracle="$4"
  shift 4
  local expected_inventory=false expected_primrose=false
  for assignment in "$@"; do
    [[ "$assignment" == REGRESSION_MODE=oracle-runtime-inventory ]] && expected_inventory=true
    [[ "$assignment" == REGRESSION_MODE=oracle-primrose-inspect ]] && expected_primrose=true
  done
  local output="$temp_root/${label//[^A-Za-z0-9_-]/_}.out"
  : > "$output"
  (
    cd "$repo"
    env GITHUB_OUTPUT="$output" "$@" bash "$scope_script" >/dev/null
  )
  grep -Fxq "run_quick_guards=$expected_quick" "$output"
  grep -Fxq "run_full_regression=$expected_full" "$output"
  grep -Fxq "run_oracle_probe=$expected_oracle" "$output"
  grep -Fxq "run_oracle_inventory=$expected_inventory" "$output"
  grep -Fxq "run_primrose_inspect=$expected_primrose" "$output"
  printf 'PASS scope selection: %s\n' "$label"
}

run_case 'markdown-only pull request' false false false \
  EVENT_NAME=pull_request REGRESSION_MODE=full-regression \
  PR_BASE_SHA="$base_sha" PR_HEAD_SHA="$docs_sha" PUSH_BEFORE_SHA= PUSH_AFTER_SHA=
run_case 'mixed pull request' true true false \
  EVENT_NAME=pull_request REGRESSION_MODE=full-regression \
  PR_BASE_SHA="$base_sha" PR_HEAD_SHA="$code_sha" PUSH_BEFORE_SHA= PUSH_AFTER_SHA=
run_case 'code push' true true false \
  EVENT_NAME=push REGRESSION_MODE= \
  PR_BASE_SHA= PR_HEAD_SHA= PUSH_BEFORE_SHA="$docs_sha" PUSH_AFTER_SHA="$code_sha"
run_case 'empty push diff' false false false \
  EVENT_NAME=push REGRESSION_MODE= \
  PR_BASE_SHA= PR_HEAD_SHA= PUSH_BEFORE_SHA="$base_sha" PUSH_AFTER_SHA="$base_sha"
run_case 'initial push without base' true true false \
  EVENT_NAME=push REGRESSION_MODE= \
  PR_BASE_SHA= PR_HEAD_SHA= PUSH_BEFORE_SHA=0000000000000000000000000000000000000000 PUSH_AFTER_SHA="$code_sha"
run_case 'manual quick guards' true false false \
  EVENT_NAME=workflow_dispatch REGRESSION_MODE=quick-guards \
  PR_BASE_SHA= PR_HEAD_SHA= PUSH_BEFORE_SHA= PUSH_AFTER_SHA=
run_case 'manual full regression' true true false \
  EVENT_NAME=workflow_dispatch REGRESSION_MODE=full-regression \
  PR_BASE_SHA= PR_HEAD_SHA= PUSH_BEFORE_SHA= PUSH_AFTER_SHA=
run_case 'manual oracle probe is isolated' false false true \
  EVENT_NAME=workflow_dispatch REGRESSION_MODE=oracle-probe \
  PR_BASE_SHA= PR_HEAD_SHA= PUSH_BEFORE_SHA= PUSH_AFTER_SHA=
run_case 'manual oracle runtime inventory is isolated' false false false \
  EVENT_NAME=workflow_dispatch REGRESSION_MODE=oracle-runtime-inventory \
  PR_BASE_SHA= PR_HEAD_SHA= PUSH_BEFORE_SHA= PUSH_AFTER_SHA=
run_case 'manual Primrose inspection is isolated' false false false \
  EVENT_NAME=workflow_dispatch REGRESSION_MODE=oracle-primrose-inspect \
  PR_BASE_SHA= PR_HEAD_SHA= PUSH_BEFORE_SHA= PUSH_AFTER_SHA=
if (
  cd "$repo"
  env EVENT_NAME=workflow_dispatch REGRESSION_MODE=unexpected \
    PR_BASE_SHA= PR_HEAD_SHA= PUSH_BEFORE_SHA= PUSH_AFTER_SHA= \
    bash "$scope_script" >/dev/null 2>&1
); then
  echo 'FAIL unsupported manual mode was accepted' >&2
  exit 1
fi
printf 'PASS scope selection: unsupported manual mode fails closed\n'
run_case 'missing history fails safe' true true false \
  EVENT_NAME=pull_request REGRESSION_MODE=full-regression \
  PR_BASE_SHA=1111111111111111111111111111111111111111 PR_HEAD_SHA="$code_sha" \
  PUSH_BEFORE_SHA= PUSH_AFTER_SHA=

printf 'PASS Runtime CI scope smoke (12 cases)\n'
