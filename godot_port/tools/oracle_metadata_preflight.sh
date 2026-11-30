#!/usr/bin/env bash
# Metadata shape check only. This script never contacts or invokes an Oracle.
set -u

readonly -a REQUIRED_VARS=(
  ORACLE_AUTHORIZATION_REF
  ORACLE_ARTIFACT_REF
  ORACLE_ARTIFACT_VERSION
  ORACLE_ARTIFACT_SHA256
  ORACLE_ARTIFACT_PROVENANCE_REF
  ORACLE_RUNNER_POLICY
  ORACLE_HARNESS_REVISION
  ORACLE_SCENARIO_MANIFEST_SHA256
  ORACLE_OUTPUT_POLICY_REF
)

missing=()
invalid=()

for name in "${REQUIRED_VARS[@]}"; do
  value="${!name-}"
  if [[ -z "$value" ]]; then
    missing+=("$name")
    continue
  fi

  case "$name" in
    ORACLE_ARTIFACT_SHA256|ORACLE_SCENARIO_MANIFEST_SHA256)
      if [[ ! "$value" =~ ^[[:xdigit:]]{64}$ ]]; then
        invalid+=("$name")
      fi
      ;;
    ORACLE_ARTIFACT_REF)
      # Require an explicit immutable object identifier, never a floating alias.
      if [[ ! "$value" =~ ^artifact://[A-Za-z0-9._/-]+@[A-Za-z0-9._+-]+$ ]]; then
        invalid+=("$name")
      fi
      ;;
    ORACLE_RUNNER_POLICY)
      case "$value" in
        github-hosted-windows-2025|ephemeral-isolated-self-hosted-windows) ;;
        *) invalid+=("$name") ;;
      esac
      ;;
    *)
      # Keep references/revisions to a conservative, single-line token alphabet.
      if [[ ! "$value" =~ ^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}$ ]]; then
        invalid+=("$name")
      fi
      ;;
  esac
done

if (( ${#missing[@]} > 0 || ${#invalid[@]} > 0 )); then
  printf '%s\n' 'NOT_READY: required Oracle metadata is missing or invalid.'
  if (( ${#missing[@]} > 0 )); then
    printf 'Missing variable names: %s\n' "${missing[*]}"
  fi
  if (( ${#invalid[@]} > 0 )); then
    printf 'Invalid variable names: %s\n' "${invalid[*]}"
  fi
  exit 1
fi

printf '%s\n' 'METADATA_PRESENT_ONLY'
printf '%s\n' 'This is not license verification, runner readiness, Oracle execution, or compatibility evidence.'
exit 0
