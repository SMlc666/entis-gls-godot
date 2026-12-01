#!/usr/bin/env python3
"""Static guards for Oracle-only dispatch isolation and cleanup boundaries."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / '.github/workflows/asset-free-runtime.yml'
SCOPE = ROOT / 'godot_port/tools/runtime_ci_scope.sh'
PROBE = ROOT / 'godot_port/tools/oracle_sdk_source_build_probe.ps1'


def require(condition, message):
    if not condition:
        raise SystemExit(f'FAIL Oracle CI probe structure: {message}')


def main():
    workflow = WORKFLOW.read_text(encoding='utf-8')
    scope = SCOPE.read_text(encoding='utf-8')
    probe = PROBE.read_text(encoding='utf-8')

    require('options: [quick-guards, full-regression, oracle-probe]' in workflow,
            'manual choice must expose oracle-probe')
    require("run_oracle_probe: ${{ steps.select.outputs.run_oracle_probe }}" in workflow,
            'scope job must export Oracle selection')
    require("if: needs.scope.outputs.run_oracle_probe == 'true'" in workflow,
            'Oracle job must require explicit selected scope')
    oracle = re.search(r'^  oracle-probe:\n(?P<body>.*?)(?=^  result:)', workflow, re.M | re.S)
    require(oracle is not None, 'Oracle job missing')
    body = oracle.group('body')
    for token in ('runs-on: windows-2025', 'timeout-minutes: 60', 'permissions:\n      contents: read',
                  'persist-credentials: false', 'oracle_remote_zip_probe_smoke.py',
                  'oracle_sdk_source_build_probe.ps1'):
        require(token in body, f'Oracle job missing {token!r}')
    require('secrets.' not in body and 'vars.' not in body and 'actions/cache' not in body
            and 'upload-artifact' not in body and 'environment:' not in body,
            'Oracle job must not use secrets, vars, caches, artifact upload, or environment gates')
    require('oracle-probe)' in scope,
            'oracle mode must be explicit and cannot be hardcoded by event path')
    dispatch = scope.split('workflow_dispatch)', 1)[1].split('pull_request)', 1)[0]
    require('oracle-probe)' in dispatch and 'run_oracle_probe=true' in dispatch,
            'only workflow_dispatch may select Oracle probe')
    ordinary = scope.split('if [[ "$event_name" != workflow_dispatch ]]', 1)[1]
    require(not re.search(r'^\s*run_oracle_probe=true\s*$', ordinary, re.M),
            'push/PR changed-file logic must not select Oracle')
    require('RUN_ORACLE_PROBE' in workflow and 'ORACLE_PROBE_RESULT' in workflow,
            'aggregate result must validate Oracle-only phase')
    require('if [[ "$RUN_ORACLE_PROBE" == true && "$ORACLE_PROBE_RESULT" != success ]]' in workflow,
            'aggregate result must fail a selected failed Oracle job')
    require('finally {' in probe and 'Remove-Item -LiteralPath $root -Recurse -Force' in probe,
            'extraction/build cleanup must run in finally')
    require('Never' not in probe and 'Start-Process' in probe and 'WaitForExit(480000)' in probe,
            'build must be bounded and source probe must not launch SDK executables')
    require('oracle_remote_zip_probe.py' in probe and '--destination $sourceRoot' in probe,
            'probe must use the reviewed fixed-URL range reader')
    print('PASS Oracle CI probe structural guard')


if __name__ == '__main__':
    main()
