# CFG-aware primitive receiver / explicit-member callsite audit

**Disposition:** The corrected conservative inventory proves 173 primitive/container receiver types among 2,248 mode-2 calls; 2,075 remain UNKNOWN. Five statically typed Integer `ShiftLeft` sites have no matching project Integer-dispatch case. These are API-coverage candidates only: static presence/type does not establish dynamic reachability, runtime arguments, or gameplay failure. No implementation change is recommended.

## Input integrity, contract, and boundaries

Read-only input: `缘之空（全cg步兵版）/system/yosuga.csx`. SHA-256 before and after analysis: `157be9eb39cdc2d3cb654096340ca686f4ef48ac7fd7a6255673ba5f0c79afb6` (identical). No project source, original asset, game/runtime execution, project test suite, or asset-processing command was run. The CSX was only read and decoded; synthetic scratch analyzer fixtures were run as described below.

The official EntisGLS SDK enum at `/root/reference-sources/entisgls-runtime-probe-2026-11-30/EntisGLS4.07.03/EntisGLS3/GLS3/Include/glsscript.h:88–94` orders `csomImmediate`, `csomStack`, `csomThis`; therefore encoded call mode 2 is `csomThis`. The already committed source-contract report `.pi/messenger/crew/audits/a20-entisgls-try-throw-contract.md`, finding 5, documents only this narrow behavior: on the described dynamic `ExecuteCall` path, valid explicit-this lookup of a missing member errors; automatic mode can fall back to global lookup. It is not generalized here to other opcode paths and proves neither runtime execution nor reachability of these sites.

The SDK archive is proprietary-licensed. SDK evidence below is limited to paths, line references and paraphrase; no SDK source excerpt or file is reproduced.

## Reproduction and inventory integrity

The machine-readable deliverable is [primitive-member-callsite-inventory.tsv](primitive-member-callsite-inventory.tsv). It has **2,248 data rows** (header excluded), one per decoded opcode-8 call with mode 2. Final SHA-256: `9312a34877411b20ad708ae445ce3770385cbf06cc9f9730435a6a7678980b1e`.

The decoder pass used the project `CsxIndex` / `CsxBytecode` readers (scratch exporter `/tmp/task125_export.gd`). Image bytes: 13,036,314; decoded instructions: 1,414,381; function-table entries: 780. Reproduction from repository root (with the original file left read-only):

```sh
CSX_PATH="$PWD/缘之空（全cg步兵版）/system/yosuga.csx" \
  godot --headless --path godot_port --script /tmp/task125_export.gd
python3 /tmp/task125-cfg-ultraknight-1795970802/primitive_member_callsite_cfg.py
python3 /tmp/task125-cfg-ultraknight-1795970802/test_cfg_fixtures.py
```

Exporter result: `decoded=1414381 bytes=13036314 functions=780`. CFG generator result: `mode2_calls 2248 types {'Real': 20, 'UNKNOWN': 2075, 'String': 73, 'Integer': 78, 'Array': 2} sha256 9312a34877411b20ad708ae445ce3770385cbf06cc9f9730435a6a7678980b1e`. Synthetic fixture command `python3 /tmp/task125-cfg-ultraknight-1795970802/test_cfg_fixtures.py` passed. Output names production functions `build_cfg, transfer, mergeval, state_join, analyze_cfg/worklist fixed point`; cases: unchanged branch local; equal/conflicting join; path write; loop; scope mismatch+leave; matching scope exit+slot reuse; incompatible stack; exception handler unknown; alias target-set merge/store; primitive-result, no-result/unknown and unresolved call effects. The matching-scope case enters a scope, constructs a String local, leaves (removing that local), constructs an Integer in the reused slot, and verifies the later call receiver is Integer rather than inheriting stale String. It is distinct from the mismatched-scope reachability case. These are scratch analyzer fixtures only; no project/game tests ran.

Independent structural check command and result:

```sh
python3 - <<'PY'
import json,csv,hashlib
ins=[json.loads(x) for x in open('/tmp/task125_instructions.jsonl')]
want=[x['address'] for x in ins if x['opcode']==8 and x['operands']['mode']==2]
rows=list(csv.DictReader(open('.pi/messenger/crew/audits/primitive-member-callsite-inventory.tsv'),delimiter='\t'))
got=[int(r['image_offset'],16) for r in rows]
assert len(rows)==2248 and len(set(got))==2248 and sorted(got)==sorted(want)
print('PASS decoded mode-2 calls: 2248; TSV rows: 2248; unique offsets: 2248; exact set equality: yes')
print(hashlib.sha256(open('.pi/messenger/crew/audits/primitive-member-callsite-inventory.tsv','rb').read()).hexdigest())
PY
```

Result: `PASS decoded mode-2 calls: 2248; TSV rows: 2248; unique offsets: 2248; exact set equality: yes`; hash as above. Type-count reconciliation is `Real 20 + String 73 + Integer 78 + Array 2 + Hash 0 + UNKNOWN 2075 = 2248`. Proven-row provenance reconciles: 48 formal-derived, 123 literal-derived, and 2 local-reference-lineage records = 173 typed rows. Provenance is untruncated and deterministically unioned. The receiver-provenance field records the receiver local-reference instruction plus its formal/local/literal lineage, including assignment lineage where applicable. UNKNOWN rows retain their corresponding unresolved provenance in the TSV.

## CFG construction, abstract state, and conservatism

The prior linear branch-clearing approach is not used. The importable scratch analyzer `/tmp/task125-cfg-ultraknight-1795970802/primitive_member_callsite_cfg.py` groups instructions by the nearest preceding function-table address, splits per-function basic blocks at branch/TRY targets, conditional/unconditional branch fallthroughs, and after `leave`/`return`, and creates block successors from decoded targets/fallthrough/terminators. `jump` and `cjump` targets are decoder-provided relative-to-next-instruction addresses. The opcode list and operand encodings are from `godot_port/scripts/csx_bytecode.gd:5–6, 36–80`; runtime instruction effects are cross-checked against `godot_port/scripts/csx_vm.gd:895–1181, 1183–1209, 1211–1512, 1514–1555`.

A worklist iterates block IN states to a fixed point (including backedges/loops); the receiver is taken from the converged call instruction IN state, before consuming the encoded call arguments. The state holds evaluation-stack abstract values, local slots, scope marks/depth, and pending local initialization. `enter` formal descriptors seed slots; `new` mode 1 creates a local of its decoded type; integer-index local loads refer to that slot; direct stores transfer proven RHS types, while compound/unproven writes invalidate. For a known scope stack, `leave` removes inner-scope slots so their slot indices cannot be reused as stale facts; if scope depth is unknown, it preserves CFG reachability and invalidates local facts rather than assuming termination. Proven primitive mode-2 calls append one UNKNOWN result; unresolved object/host call effects mark the stack incompatible. No type is inferred from method spelling or function name.

At joins, a slot remains a concrete type only if all incoming states prove that same type at that slot; provenance is unioned completely and deterministically, without truncation. Missing/conflicting local facts become UNKNOWN. Unequal evaluation-stack shapes collapse the abstract stack to an incompatible/unknown shape. A scope-stack mismatch carries `scope_unknown`, invalidates affected locals, and does not terminate a later `leave` or drop CFG successors. Tests in `/tmp/task125-cfg-ultraknight-1795970802/test_cfg_fixtures.py` invoke the production `build_cfg`, `transfer`, `mergeval`, `state_join`, and `analyze_cfg` worklist on synthetic instruction records. They cover unchanged locals across a branch, equal/conflicting joins, real path-local stores, loop fixed point, reassignment invalidation, mismatched-scope leave reachability, a separate matching-scope exit followed by different-typed reuse of the popped local slot (proving String does not persist as the receiver type), incompatible stack shapes, and exception-handler unknown input. No project/game tests were run.

Exception handling is conservatively represented from direct project VM evidence. `enter` with `count == -1` registers its decoded catch target in the current call frame (`csx_vm.gd:1100–1121`); the single decoded TRY instruction at image `0x25003` targets valid instruction `0x25039`. The CFG adds a synthetic exceptional predecessor at the handler block with unknown locals, unknown scope, and incompatible/unknown stack, even if the handler also has ordinary predecessors. This prevents omitted exceptional paths from leaving handler receivers falsely concrete; assignments after handler entry can re-establish slot types. All decoded TRY targets were recoverable as instruction boundaries (1/1). This is a conservative self-VM control-flow model, not an assertion of official runtime exception semantics.

Local-reference abstract values carry explicit target sets. Join unions known targets; a unique target store may update it, multiple targets invalidate every possible destination, and a possibly unknown target invalidates all tracked locals. No target is inferred from provenance text. Call effects follow current VM evidence (`csx_vm.gd:1211–1512`): primitive mode-2 dispatch pushes one result; script-object calls transfer control and the eventual return opcode can push or omit a value (`:1380–1413, :1514–1555`); mode 3/5 may enter script code or host dispatch, whose result is only conditionally appended (`:1443–1512`). For unresolved effect/height the abstract stack becomes incompatible (`None`), and pushes do not reset that unknown prefix; dependent receivers remain UNKNOWN. No interprocedural return analysis is claimed.

## Type counts and project-dispatch comparison

The corrected TSV is authoritative for the complete typed-site set and method counts. This revision establishes the five `ShiftLeft` findings but **does not claim a fully reconciled method-by-method dispatcher comparison for every newly proven typed row**; earlier grouped counts were invalidated by corrected call-effect modeling. For triage, compare each concrete TSV receiver type/method pair against `_dispatch_string_method` (`csx_vm.gd:1575–1614`), `_dispatch_array_method` (`:1670–1743`), `_dispatch_hash_method` (`:1746–1767`), `_dispatch_int_method` (`:2336–2384`), and `_dispatch_real_method` (`:2387–2418`). Five statically proven Integer `ShiftLeft` sites have no matching Integer-dispatch case and fall through its default (`:2383–2384`). SDK `ECSInteger::ShiftLeft` registration/implementation is at `glscsobj_integer.cpp:490–504, 725–742` (paraphrase only). This is static self-runtime comparison, not dynamic reachability, official parity, or demonstrated failure. Complete per-method reconciliation remains a limitation before treating every typed row as a gap.

## `DebugCommandLine::TrimLeft` sites

All three decoded sites remain UNKNOWN after corrected stack-effect propagation:

| Image offset | Method / argc | Receiver evidence | Classification |
|---|---|---|---|
| `0xC6BE15` | `TrimLeft` / 1 | callsite input stack incompatible after an unresolved preceding call effect | UNKNOWN |
| `0xC6BF9A` | `TrimLeft` / 1 | callsite input stack incompatible after an unresolved preceding call effect | UNKNOWN |
| `0xC6C11B` | `TrimLeft` / 1 | callsite input stack incompatible after an unresolved preceding call effect | UNKNOWN |

Decoder opcode names identify opcode 11 as `element_indirect` (`csx_bytecode.gd:5`); VM handling pops index and container and pushes a reference to the indexed value (`csx_vm.gd:1526–1531`). At these callsites the corrected analysis cannot propagate the indexed value through the incompatible stack; receiver facts remain UNKNOWN. SDK `ECSString` registration maps `TrimLeft`/`TrimRight` to handlers (`glscsobj_string.cpp:431–458`); those handlers validate receiver-only arity, trim the corresponding side and return an integer (`:643–668`). The current project String dispatcher has no `TrimLeft`/`TrimRight` case and defaults at `csx_vm.gd:1575–1614`, but since these three receivers are UNKNOWN they are not counted as proven String dispatch gaps.

## Limits

The inventory proves static bytecode presence and only the stated receiver facts. No function-entry, callsite, branch, or exception-path dynamic reachability is established. The 2,075 UNKNOWN rows are unresolved evidence, not mismatches. The five Integer `ShiftLeft` calls are static coverage candidates only. No runtime/gameplay failure, official runtime parity, or fix recommendation is asserted.
