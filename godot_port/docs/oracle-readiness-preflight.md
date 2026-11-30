# Oracle metadata readiness preflight

`.github/workflows/oracle-readiness-preflight.yml` is a manual-only, Ubuntu metadata shape check. It reads only these non-secret repository Actions variables, never prints their values, and does not fetch, install, inspect, or execute an Oracle or access game assets:

- `ORACLE_AUTHORIZATION_REF`
- `ORACLE_ARTIFACT_REF`
- `ORACLE_ARTIFACT_VERSION`
- `ORACLE_ARTIFACT_SHA256`
- `ORACLE_ARTIFACT_PROVENANCE_REF`
- `ORACLE_RUNNER_POLICY`
- `ORACLE_HARNESS_REVISION`
- `ORACLE_SCENARIO_MANIFEST_SHA256`
- `ORACLE_OUTPUT_POLICY_REF`

Digest fields must contain 64 hexadecimal characters. The artifact reference must use `artifact://<namespace>/<object>@<immutable-id>` syntax rather than a floating alias; this validates a string shape only, not that an artifact exists or is immutable in storage. Runner policy is limited to `github-hosted-windows-2025` or `ephemeral-isolated-self-hosted-windows`; listing a policy value does not mean that runner is approved or provisioned. Other fields are checked only for non-empty safe token syntax. The metadata is owner-supplied configuration, not verified authorization, provenance, immutable storage, a license decision, or proof that any environment exists.

A missing or malformed field prints `NOT_READY` and only the names of missing/invalid variables, then exits nonzero. Fully shaped values print `METADATA_PRESENT_ONLY`: this is **not license verification, not runner readiness, not Oracle execution, and not compatibility evidence**. A successful preflight must never be represented as Oracle readiness or parity. The synthetic tests use fake values and run only in local test invocation and asset-free CI.

## Current blockers

The audits recorded no repository-visible Actions secrets, variables, runners, or environments. No repository settings or secrets are being created with guessed values. These observations are limited to repository-visible metadata and do not establish organization-level/external configuration. Authorization/license scope, approved immutable artifact and provenance, harness and scenarios, output/retention policy, runner controls, and protected approvals remain unresolved. In particular, a public GitHub-hosted Windows runner is **not approved** by this preflight or the available audits.

The actual Oracle differential workflow remains separate and unimplemented. Any future execution workflow requires owner-supplied authorized inputs and runner policy, a separate security/license review, manual human approval behind a protected environment, trusted non-PR-only triggers, and an isolated runner. It must not be added to PR or fork execution paths. This readiness checker does not inspect the environment, verify runner or environment existence, check approval status, or consult secrets.
