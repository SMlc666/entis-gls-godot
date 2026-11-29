#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUNNER="$SCRIPT_DIR/run_story_save_cross_process_smoke.sh"
FIXTURE_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/yzk-asset-readonly-guard.XXXXXX")"
PRESERVED_ROOTS=()

cleanup() {
  local status=$?
  trap - EXIT
  for path in "${PRESERVED_ROOTS[@]}"; do
    [[ -n "$path" && -d "$path" ]] && rm -rf -- "$path"
  done
  rm -rf -- "$FIXTURE_ROOT"
  exit "$status"
}
trap cleanup EXIT

GAME_DIR="$FIXTURE_ROOT/game"
mkdir -p "$GAME_DIR/system"
printf 'synthetic protected NOA fixture\n' > "$GAME_DIR/data1.noa"
printf 'synthetic protected CSX fixture\n' > "$GAME_DIR/system/yosuga.csx"

run_failure_case() {
  local label="$1"
  local godot_bin="$2"
  local expected_error="$3"
  local output status run_root
  set +e
  output="$(GODOT_BIN="$godot_bin" Y2K_KEEP_TEST_ARTIFACTS=1 "$RUNNER" "$GAME_DIR" 2>&1)"
  status=$?
  set -e
  run_root="$(printf '%s\n' "$output" | sed -n 's/^Test artifacts preserved at: //p' | tail -n 1)"
  [[ -n "$run_root" ]] && PRESERVED_ROOTS+=("$run_root")

  if [[ "$status" -eq 0 ]]; then
    echo "FAIL Runner unexpectedly succeeded in $label case" >&2
    printf '%s\n' "$output" >&2
    return 1
  fi
  if ! grep -q "$expected_error" <<< "$output"; then
    echo "FAIL Runner did not report expected $label error" >&2
    printf '%s\n' "$output" >&2
    return 1
  fi
  if ! grep -q 'PASS original game asset content unchanged on exit (2 entries;' <<< "$output"; then
    echo "FAIL Runner did not re-hash source assets on $label failure path" >&2
    printf '%s\n' "$output" >&2
    return 1
  fi
  if ! grep -q 'PASS original asset permissions/ownership/identity metadata unchanged on exit.' <<< "$output"; then
    echo "FAIL Runner did not compare source metadata on $label failure path" >&2
    printf '%s\n' "$output" >&2
    return 1
  fi
  if [[ -z "$run_root" || ! -f "$run_root/assets-before.sha256" || ! -f "$run_root/assets-after-exit.sha256" \
      || ! -f "$run_root/asset-metadata-before.tsv" || ! -f "$run_root/asset-metadata-after-exit.tsv" ]]; then
    echo "FAIL Runner did not preserve before/after evidence in $label case" >&2
    printf '%s\n' "$output" >&2
    return 1
  fi
  if ! cmp -s "$run_root/assets-before.sha256" "$run_root/assets-after-exit.sha256" \
      || ! cmp -s "$run_root/asset-metadata-before.tsv" "$run_root/asset-metadata-after-exit.tsv"; then
    echo "FAIL Source content or metadata changed in $label case" >&2
    diff -u "$run_root/assets-before.sha256" "$run_root/assets-after-exit.sha256" >&2 || true
    diff -u "$run_root/asset-metadata-before.tsv" "$run_root/asset-metadata-after-exit.tsv" >&2 || true
    return 1
  fi
  printf 'PASS %s failure path rechecked unchanged source content and permission/ownership metadata.\n' "$label"
}

fixture_content_manifest() {
  find "$GAME_DIR" -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum
}

fixture_metadata_manifest() {
  find "$GAME_DIR" -printf '%P\t%y\t%m\t%U\t%G\t%s\t%T@\t%C@\t%D\t%i\t%n\n' | LC_ALL=C sort
}

run_symlink_path_case() {
  local direct_path="$FIXTURE_ROOT/game-link"
  local parent_path="$FIXTURE_ROOT/parent-link/game"
  local label input_path content_before metadata_before content_after metadata_after output status run_root
  ln -s "$GAME_DIR" "$direct_path"
  ln -s "$FIXTURE_ROOT" "$FIXTURE_ROOT/parent-link"

  for label in direct parent-component; do
    if [[ "$label" == "direct" ]]; then
      input_path="$direct_path"
    else
      input_path="$parent_path"
    fi
    content_before="$(fixture_content_manifest)"
    metadata_before="$(fixture_metadata_manifest)"
    set +e
    output="$(GODOT_BIN="/definitely/missing/godot" Y2K_KEEP_TEST_ARTIFACTS=1 "$RUNNER" "$input_path" 2>&1)"
    status=$?
    set -e
    run_root="$(printf '%s\n' "$output" | sed -n 's/^Test artifacts preserved at: //p' | tail -n 1)"
    [[ -n "$run_root" ]] && PRESERVED_ROOTS+=("$run_root")
    content_after="$(fixture_content_manifest)"
    metadata_after="$(fixture_metadata_manifest)"

    if [[ "$status" -eq 0 ]] || ! grep -Fq 'FAIL Refusing symlinked game-directory path component:' <<< "$output" \
        || grep -q 'Test artifacts preserved at:' <<< "$output" \
        || grep -q 'PASS original game asset content unchanged on exit' <<< "$output"; then
      echo "FAIL $label symlinked game-directory path was not rejected before baseline/runtime setup" >&2
      printf '%s\n' "$output" >&2
      return 1
    fi
    if [[ "$content_before" != "$content_after" || "$metadata_before" != "$metadata_after" ]]; then
      echo "FAIL $label symlink rejection changed the synthetic target tree" >&2
      diff -u <(printf '%s\n' "$content_before") <(printf '%s\n' "$content_after") >&2 || true
      diff -u <(printf '%s\n' "$metadata_before") <(printf '%s\n' "$metadata_after") >&2 || true
      return 1
    fi
    printf 'PASS %s symlinked game-directory input rejected before runtime; synthetic target content and metadata unchanged.\n' "$label"
  done
}

run_failure_case "missing-Godot preflight" "/definitely/missing/godot" "Godot executable not found"
run_failure_case "child-exit" "/bin/false" "Story save child exited with status"
run_symlink_path_case
if [[ "$EUID" -eq 0 ]]; then
  set +e
  output="$(Y2K_TEST_USER=__yzk_missing_user__ Y2K_KEEP_TEST_ARTIFACTS=1 "$RUNNER" "$GAME_DIR" 2>&1)"
  status=$?
  set -e
  run_root="$(printf '%s\n' "$output" | sed -n 's/^Test artifacts preserved at: //p' | tail -n 1)"
  [[ -n "$run_root" ]] && PRESERVED_ROOTS+=("$run_root")
  if [[ "$status" -eq 0 ]] || ! grep -q 'Test user does not exist' <<< "$output" \
      || ! grep -q 'PASS original game asset content unchanged on exit (2 entries;' <<< "$output" \
      || ! grep -q 'PASS original asset permissions/ownership/identity metadata unchanged on exit.' <<< "$output"; then
    echo "FAIL Missing-test-user preflight did not preserve/check the source asset baseline" >&2
    printf '%s\n' "$output" >&2
    exit 1
  fi
  if [[ -z "$run_root" || ! -f "$run_root/assets-before.sha256" || ! -f "$run_root/assets-after-exit.sha256" \
      || ! -f "$run_root/asset-metadata-before.tsv" || ! -f "$run_root/asset-metadata-after-exit.tsv" ]] \
      || ! cmp -s "$run_root/assets-before.sha256" "$run_root/assets-after-exit.sha256" \
      || ! cmp -s "$run_root/asset-metadata-before.tsv" "$run_root/asset-metadata-after-exit.tsv"; then
    echo "FAIL Missing-test-user preflight did not preserve identical source manifests" >&2
    printf '%s\n' "$output" >&2
    exit 1
  fi
  printf 'PASS missing-test-user preflight rechecked unchanged source content and metadata.\n'
fi
