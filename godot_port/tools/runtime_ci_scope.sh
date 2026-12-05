#!/usr/bin/env bash
set -euo pipefail

# Select stable Runtime CI phases from the event type and changed paths.
# Only Markdown-only diffs skip both test jobs; unknown/missing Git history
# fails safe to the full regression suite.
event_name="${EVENT_NAME:?EVENT_NAME is required}"
regression_mode="${REGRESSION_MODE:-full-regression}"
run_quick_guards=false
run_full_regression=false

select_quick_only() {
  run_quick_guards=true
  run_full_regression=false
}

select_full() {
  run_quick_guards=true
  run_full_regression=true
}

case "$event_name" in
  workflow_dispatch)
    case "$regression_mode" in
      quick-guards) select_quick_only ;;
      full-regression) select_full ;;
      *)
        echo "Unsupported workflow_dispatch regression_mode: $regression_mode" >&2
        exit 2
        ;;
    esac
    ;;
  pull_request)
    base_sha="${PR_BASE_SHA:-}"
    head_sha="${PR_HEAD_SHA:-}"
    ;;
  push)
    base_sha="${PUSH_BEFORE_SHA:-}"
    head_sha="${PUSH_AFTER_SHA:-}"
    ;;
  *)
    echo "Unsupported Runtime CI event: $event_name" >&2
    exit 2
    ;;
esac

if [[ "$event_name" != workflow_dispatch ]]; then
  if [[ -z "$base_sha" || -z "$head_sha" || "$base_sha" =~ ^0+$ ]] || \
     ! git cat-file -e "$base_sha^{commit}" 2>/dev/null || \
     ! git cat-file -e "$head_sha^{commit}" 2>/dev/null; then
    echo 'Changed-file history is unavailable; selecting full regression.' >&2
    select_full
  else
    compare_base="$base_sha"
    # PRs should be classified by what the branch changes, not by unrelated
    # commits on the base branch. Pushes still use their exact old/new tips.
    if [[ "$event_name" == pull_request ]]; then
      if ! compare_base="$(git merge-base --all "$base_sha" "$head_sha")" || \
         [[ -z "$compare_base" || "$compare_base" == *$'\n'* ]]; then
        echo 'A unique PR merge base is unavailable; selecting full regression.' >&2
        compare_base=''
        select_full
      fi
    fi

    if [[ -n "$compare_base" ]]; then
      git diff --check "$compare_base" "$head_sha" --
      if ! changed_path_file="$(mktemp -- "${TMPDIR:-/tmp}/runtime-ci-scope.XXXXXX")"; then
        echo 'Could not stage the changed-file list; selecting full regression.' >&2
        select_full
      else
        trap 'rm -f -- "$changed_path_file"' EXIT
        # A code file renamed to Markdown still removes runtime code. Disable
        # rename folding for classification so both paths are considered.
        if ! git diff --no-renames --name-only -z "$compare_base" "$head_sha" -- > "$changed_path_file" || \
           ! mapfile -d '' -t changed_paths < "$changed_path_file"; then
          echo 'Could not enumerate changed files; selecting full regression.' >&2
          select_full
        elif ((${#changed_paths[@]} == 0)); then
          echo 'No changed paths; selecting no test phases.'
        else
          all_markdown=true
          for path in "${changed_paths[@]}"; do
            case "$path" in
              *.md) ;;
              *) all_markdown=false; break ;;
            esac
          done
          if [[ "$all_markdown" == true ]]; then
            echo 'Markdown-only change; selecting no heavy Runtime CI phases.'
          else
            select_full
          fi
        fi
      fi
    fi
  fi
fi

printf 'run_quick_guards=%s\n' "$run_quick_guards"
printf 'run_full_regression=%s\n' "$run_full_regression"
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
  printf 'run_quick_guards=%s\n' "$run_quick_guards" >> "$GITHUB_OUTPUT"
  printf 'run_full_regression=%s\n' "$run_full_regression" >> "$GITHUB_OUTPUT"
fi
