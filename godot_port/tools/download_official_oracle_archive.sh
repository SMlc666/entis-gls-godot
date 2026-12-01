#!/usr/bin/env bash
# Download the fixed EntisGLS 4.07.03 archive with bounded, validator-checked retries.
# This helper never extracts, installs, builds, launches, or executes archive contents.
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo 'Usage: download_official_oracle_archive.sh <archive-path-under-RUNNER_TEMP>' >&2
  exit 2
fi
if [[ -z "${RUNNER_TEMP:-}" ]]; then
  echo 'RUNNER_TEMP must name the runner-owned temporary directory.' >&2
  exit 2
fi

readonly source_url='https://www.entis.jp/gls/bin/EntisGLS4.07.03.zip'
readonly max_bytes=4000000000
readonly total_timeout_seconds=14400
readonly attempt_timeout_seconds=1200
readonly max_attempts=12
readonly retry_delay_seconds=10
runner_temp="$(realpath -e -- "$RUNNER_TEMP")"
archive_parent="$(realpath -e -- "$(dirname -- "$1")")"
if [[ "$archive_parent" != "$runner_temp" && "$archive_parent" != "$runner_temp"/* ]]; then
  echo 'Archive output must remain inside RUNNER_TEMP.' >&2
  exit 2
fi
readonly archive="$archive_parent/$(basename -- "$1")"
readonly response_headers="${archive}.headers"
if [[ -e "$archive" || -L "$archive" || -e "$response_headers" || -L "$response_headers" ]]; then
  echo 'Archive and response-header output paths must be new files.' >&2
  exit 2
fi
trap 'rm -f -- "$response_headers"; if (( exit_status != 0 )); then rm -f -- "$archive"; fi' EXIT
exit_status=1

# Bash ulimit -f uses 1024-byte blocks; both limits are the exact byte cap.
# Keep a hard on-disk bound even if the server omits Content-Length.
ulimit -S -f "$((max_bytes / 1024))"
ulimit -H -f "$((max_bytes / 1024))"

header_value() {
  local wanted="${1,,}"
  awk -v wanted="$wanted" '
    {
      line = $0
      sub(/\r$/, "", line)
      colon = index(line, ":")
      if (colon > 0 && tolower(substr(line, 1, colon - 1)) == wanted) {
        value = substr(line, colon + 1)
        sub(/^[[:space:]]+/, "", value)
        last = value
      }
    }
    END { if (last != "") print last }
  ' "$response_headers"
}
is_strong_etag() {
  [[ "$1" =~ ^\"[!#-~]*\"$ ]]
}
is_valid_last_modified() {
  local value="$1" parsed
  [[ "$value" =~ ^(Mon|Tue|Wed|Thu|Fri|Sat|Sun),[[:space:]][0-9]{2}[[:space:]](Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[[:space:]][0-9]{4}[[:space:]][0-9]{2}:[0-9]{2}:[0-9]{2}[[:space:]]GMT$ ]] || return 1
  parsed="$(date -u -d "$value" '+%a, %d %b %Y %H:%M:%S GMT' 2>/dev/null)" || return 1
  [[ "$parsed" == "$value" ]]
}
response_validator() {
  local etag modified
  etag="$(header_value etag)"
  modified="$(header_value last-modified)"
  if is_strong_etag "$etag"; then
    printf 'etag\t%s\n' "$etag"
  elif is_valid_last_modified "$modified"; then
    printf 'last-modified\t%s\n' "$modified"
  fi
}
is_retryable_failure() {
  local curl_exit="$1" status="$2"
  case "$curl_exit" in
    5|6|7|16|18|28|35|52|55|56|92) return 0 ;;
    22)
      case "$status" in
        408|429|500|502|503|504) return 0 ;;
      esac
      ;;
  esac
  return 1
}

# Each attempt is a separate curl process so --continue-at recalculates the
# current file offset. Resume only with a strong ETag or strictly valid
# Last-Modified date as If-Range; strong ETags take precedence.
: > "$archive"
download_started=$SECONDS
attempt=0
curl_status=0
http_status=000
resume_validator=''
resume_validator_type=''
response_validation_error=0
while (( attempt < max_attempts )); do
  attempt=$((attempt + 1))
  bytes_before="$(stat --format='%s' -- "$archive" 2>/dev/null || printf '0')"
  if (( bytes_before > 0 )) && [[ -z "$resume_validator" ]]; then
    : > "$archive"
    bytes_before=0
  fi
  elapsed_seconds="$((SECONDS - download_started))"
  remaining_seconds="$((total_timeout_seconds - elapsed_seconds))"
  if (( remaining_seconds <= 0 )); then
    curl_status=28
    http_status=000
    break
  fi
  request_timeout="$attempt_timeout_seconds"
  if (( remaining_seconds < request_timeout )); then
    request_timeout="$remaining_seconds"
  fi
  : > "$response_headers"
  curl_args=(curl --fail --silent --show-error --location
    --proto '=https' --proto-redir '=https' --max-redirs 0
    --connect-timeout 20 --max-time "$request_timeout"
    --max-filesize "$max_bytes" --header 'Accept-Encoding: identity'
    --dump-header "$response_headers" --output "$archive"
    --write-out '%{http_code}')
  if (( bytes_before > 0 )); then
    curl_args+=(--continue-at - --header "If-Range: $resume_validator")
  fi
  curl_args+=("$source_url")
  set +e
  http_status="$("${curl_args[@]}" 2>/dev/null)"
  curl_status=$?
  set -e
  if [[ ! "$http_status" =~ ^[0-9]{3}$ ]]; then
    http_status=000
  fi
  bytes_after="$(stat --format='%s' -- "$archive" 2>/dev/null || printf '0')"
  response_validation_error=0
  if (( bytes_before > 0 )); then
    response_etag="$(header_value etag)"
    response_last_modified="$(header_value last-modified)"
    content_range="$(header_value content-range)"
    validator_matches=0
    if [[ "$resume_validator_type" == etag ]] && is_strong_etag "$response_etag" \
        && [[ "$response_etag" == "$resume_validator" ]]; then
      validator_matches=1
    elif [[ "$resume_validator_type" == last-modified ]] && is_valid_last_modified "$response_last_modified" \
        && [[ "$response_last_modified" == "$resume_validator" ]] && ! is_strong_etag "$response_etag"; then
      validator_matches=1
    fi
    if [[ "$http_status" == 000 ]] && (( curl_status != 0 )); then
      # A no-response transport failure cannot be validated as HTTP 206. Keep
      # the existing validator only if this attempt left the partial unchanged.
      if (( bytes_after != bytes_before )); then
        response_validation_error=1
        break
      fi
    elif (( curl_status == 22 )); then
      # --fail suppresses HTTP error bodies; retain partial bytes only if this
      # retryable response did not append any bytes.
      if (( bytes_after != bytes_before )); then
        response_validation_error=1
        break
      fi
    elif [[ "$http_status" != 206 ]] || (( validator_matches == 0 )) \
        || [[ ! "$content_range" =~ ^bytes[[:space:]]([0-9]+)-([0-9]+)/([0-9]+)$ ]]; then
      response_validation_error=1
      break
    else
      range_start="${BASH_REMATCH[1]}"
      range_end="${BASH_REMATCH[2]}"
      range_total="${BASH_REMATCH[3]}"
      if [[ "$range_start" != "$bytes_before" || ${#range_end} -gt 10 \
          || ${#range_total} -gt 10 ]]; then
        response_validation_error=1
        break
      fi
      range_end_value="$((10#$range_end))"
      range_total_value="$((10#$range_total))"
      if (( range_total_value <= 0 || range_total_value > max_bytes \
          || range_end_value < bytes_before || range_end_value >= range_total_value \
          || bytes_after < bytes_before || bytes_after > range_end_value + 1 )); then
        response_validation_error=1
        break
      fi
      if (( curl_status == 0 )) && (( range_end_value + 1 != range_total_value \
          || bytes_after != range_total_value )); then
        response_validation_error=1
        break
      fi
    fi
  elif [[ "$http_status" == 200 ]]; then
    validator="$(response_validator)"
    if [[ -n "$validator" ]]; then
      resume_validator_type="${validator%%$'\t'*}"
      resume_validator="${validator#*$'\t'}"
    else
      resume_validator_type=''
      resume_validator=''
    fi
  elif [[ "$http_status" == 000 ]] && (( curl_status != 0 )); then
    # Preserve an earlier validator only when this transport failure appended
    # no bytes. Otherwise the partial cannot be safely tied to that validator.
    if (( bytes_after != bytes_before )) || [[ -z "$resume_validator" ]]; then
      resume_validator_type=''
      resume_validator=''
    fi
  elif (( curl_status == 22 )) && is_retryable_failure "$curl_status" "$http_status" \
      && (( bytes_after == 0 )); then
    # A transient HTTP error may retry, but cannot contribute bytes or a validator.
    : > "$archive"
    bytes_after=0
    resume_validator_type=''
    resume_validator=''
  else
    # Never preserve bytes from a fresh response that was not HTTP 200.
    response_validation_error=1
    break
  fi
  if (( response_validation_error != 0 )); then
    break
  fi
  if (( curl_status == 0 )); then
    break
  fi
  if ! is_retryable_failure "$curl_status" "$http_status" \
      || (( attempt >= max_attempts || bytes_after >= max_bytes )); then
    break
  fi
  if (( SECONDS - download_started + retry_delay_seconds >= total_timeout_seconds )); then
    break
  fi
  sleep "$retry_delay_seconds"
done
elapsed_seconds="$((SECONDS - download_started))"
bytes="$(stat --format='%s' -- "$archive" 2>/dev/null || printf '0')"
if (( curl_status != 0 || response_validation_error != 0 )); then
  printf 'Official artifact download failed: curl_exit=%s http_status=%s validation_error=%s attempts=%s bytes_written=%s elapsed_seconds=%s; raw curl diagnostics suppressed.\n' \
    "$curl_status" "$http_status" "$response_validation_error" "$attempt" "$bytes" "$elapsed_seconds" >&2
  exit 1
fi
if (( bytes <= 0 || bytes > max_bytes )); then
  echo 'Downloaded file size is outside the configured limit.' >&2
  exit 1
fi
digest="$(sha256sum -- "$archive" | cut -d ' ' -f 1)"
exit_status=0
# TSV fields are fixed metadata only; the caller knows the archive path already.
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
  "$source_url" "$source_url" "$digest" "$bytes" "$attempt" "$http_status" "$elapsed_seconds"
