# Oracle metadata readiness preflight

The dedicated `.github/workflows/oracle-readiness-preflight.yml` is a manual `workflow_dispatch` Ubuntu metadata-shape check once that workflow is present on the default branch. It is currently PR-branch-only, so direct dispatch against this PR returned 404. For immediate CI invocation, the PR's `.github/workflows/asset-free-runtime.yml` also listens for the `oracle-preflight` pull-request label: that exact label event skips both normal regression jobs and runs only the metadata job. The job checks out PR-controlled code with `contents: read` and `persist-credentials: false`; a label is not a security boundary, so repository `vars` exposed to this job must remain non-secret and safe for PR code/log access. The checker itself prints only missing/invalid variable names, never values, but other PR-controlled code could still read the environment. Neither route fetches, installs, inspects, or executes an Oracle or accesses game assets. Both read only these repository Actions variables:

- `ORACLE_AUTHORIZATION_REF`
- `ORACLE_ARTIFACT_REF`
- `ORACLE_ARTIFACT_VERSION`
- `ORACLE_ARTIFACT_SHA256`
- `ORACLE_ARTIFACT_PROVENANCE_REF`
- `ORACLE_RUNNER_POLICY`
- `ORACLE_HARNESS_REVISION`
- `ORACLE_SCENARIO_MANIFEST_SHA256`
- `ORACLE_OUTPUT_POLICY_REF`

Digest fields must contain 64 hexadecimal characters. The artifact reference must use `artifact://<namespace>/<object>@<immutable-id>` syntax rather than a floating alias; this validates a string shape only, not that an artifact exists or is immutable in storage. `ORACLE_RUNNER_POLICY` is checked only as a non-empty safe token/reference: the checker does not prescribe an OS, hosting model, select a runner, or verify that a runner exists. The preflight itself runs on GitHub-hosted `ubuntu-24.04`; that runner is only for metadata validation and says nothing about the environment for a future Oracle run. Other fields are checked only for non-empty safe token syntax. The metadata is owner-supplied configuration, not verified authorization, provenance, immutable storage, a license decision, or proof that any environment exists.

A missing or malformed field prints `NOT_READY` and only the names of missing/invalid variables, then exits nonzero. Fully shaped values print `METADATA_PRESENT_ONLY`: this is **not license verification, not runner readiness, not Oracle execution, and not compatibility evidence**. A successful preflight must never be represented as Oracle readiness or parity. The synthetic tests use fake values and run only in local test invocation and asset-free CI.

## Current blockers

CI trigger verification (2026-11-30): label-triggered run [`46397963656`](https://github.com/SMlc666/entis-gls-godot/actions/runs/46397963656) on commit `cc687ec` ran only `Oracle metadata preflight (metadata only)`; both synthetic and native-codec regression jobs were skipped as intended. The metadata step exited nonzero with `NOT_READY` and listed all nine variable names, confirming the route and fail-closed behavior. This is not an Oracle execution or compatibility result.

Follow-up on PR head `eecd75c` (2026-12-01): `gh workflow run oracle-readiness-preflight.yml --ref compat/native-runtime-audit` returned HTTP 404 because the dedicated dispatch-only file is not on the default branch. The integrated label route remains usable: after re-triggering `oracle-preflight`, run [`46467407849`](https://github.com/SMlc666/entis-gls-godot/actions/runs/46467407849) executed only the metadata job and failed closed with all nine repository variables empty; the synthetic/native jobs were skipped. The trigger label was removed afterward. A manual `asset-free-runtime.yml` dispatch [`46469415930`](https://github.com/SMlc666/entis-gls-godot/actions/runs/46469415930) then passed both the synthetic fixtures and native-codec jobs while skipping Oracle preflight. No secret values were read, and no official runtime/artifact or game assets were accessed. The preflight failure is a metadata/configuration gap, not a regression-suite failure; it does not establish Oracle readiness or parity.

The latest repository inventory found zero repository Actions variables, secrets, self-hosted runners, environments, releases, or Actions artifacts. This does not describe GitHub-hosted runner availability or external infrastructure. No guessed repository values were created. The operator reports that licensing/authorization was obtained privately; this checker neither verifies that statement nor requests, reads, or publishes license material. All nine required repository variables listed above were absent in that inventory, including the authorization, artifact reference/digest/provenance, runner-policy, harness/scenario, and output-policy fields, so the preflight fails closed until appropriate non-secret values are configured.

The actual Oracle differential workflow remains separate and unimplemented. Any future execution workflow must use the operator-authorized inputs and an appropriately selected/controlled runner and trigger policy; this preflight does not impose a Windows or self-hosted requirement. Protect any credentials or proprietary artifact access from PR/fork-controlled code, and require any human/environment approvals dictated by the applicable authorization policy. This readiness checker does not inspect the environment, verify runner or environment existence, check approval status, or consult secrets.

The synthetic guard's source scan checks only for a small set of obvious shell command-launch patterns and selected command names. It is a narrow heuristic, neither a sandbox nor general proof that invocation or other unsafe behavior is impossible; the workflow's safety also depends on reviewing its explicit structure.
