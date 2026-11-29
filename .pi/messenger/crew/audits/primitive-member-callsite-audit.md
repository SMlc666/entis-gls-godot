# CFG-aware primitive receiver / explicit-member callsite audit

**Disposition:** The construction-aware, per-function CFG fixed-point inventory proves 109 primitive/container receivers among 2,248 mode-2 calls. Of these, five statically typed Integer `ShiftLeft` sites have no matching project Integer-dispatch case. They are API-coverage candidates only: static presence/type does not establish dynamic reachability, runtime arguments, or a game-visible failure. The audit does not recommend an implementation change.

## Input integrity, contract, and boundaries

Read-only input: `缘之空（全cg步兵版）/system/yosuga.csx`. SHA-256 before and after analysis: `157be9eb39cdc2d3cb654096340ca686f4ef48ac7fd7a6255673ba5f0c79afb6` (identical). No project source, original asset, game/runtime execution, project test suite, or asset-processing command was run. The CSX was only read and decoded; synthetic scratch analyzer fixtures were run as described below.

The official EntisGLS SDK enum at `/root/reference-sources/entisgls-runtime-probe-2026-11-30/EntisGLS4.07.03/EntisGLS3/GLS3/Include/glsscript.h:88–94` orders `csomImmediate`, `csomStack`, `csomThis`; therefore encoded call mode 2 is `csomThis`. The already committed source-contract report `.pi/messenger/crew/audits/a20-entisgls-try-throw-contract.md`, finding 5, documents only this narrow behavior: on the described dynamic `ExecuteCall` path, valid explicit-this lookup of a missing member errors; automatic mode can fall back to global lookup. It is not generalized here to other opcode paths and proves neither runtime execution nor reachability of these sites.

The SDK archive is proprietary-licensed. SDK evidence below is limited to paths, line references and paraphrase; no SDK source excerpt or file is reproduced.

## Reproduction and inventory integrity

The machine-readable deliverable is [primitive-member-callsite-inventory.tsv](primitive-member-callsite-inventory.tsv). It has **2,248 data rows** (header excluded), one per decoded opcode-8 call with mode 2; every image offset is unique and the inventory offset set equals the decoder's full mode-2 offset set. SHA-256: `53ce1e2f0f060d8ff52ef33f323af182e2f56e6a8fc296ebf88f71885578959f`.

The decoder pass used the project `CsxIndex` / `CsxBytecode` readers (scratch exporter `/tmp/task125_export.gd`). Image bytes: 13,036,314; decoded instructions: 1,414,381; function-table entries: 780. Reproduction from repository root (with the original file left read-only):

```sh
CSX_PATH="$PWD/缘之空（全cg步兵版）/system/yosuga.csx" \
  godot --headless --path godot_port --script /tmp/task125_export.gd
python3 /tmp/task125-attempt3-darkquartz/primitive_member_callsite_cfg.py
python3 /tmp/task125-attempt3-darkquartz/test_cfg_fixtures.py
```

Exporter result: `decoded=1414381 bytes=13036314 functions=780`. CFG generator result: `mode2_calls 2248 types {'Real': 15, 'UNKNOWN': 2139, 'String': 64, 'Integer': 23, 'Array': 7} sha256 53ce1e2f0f060d8ff52ef33f323af182e2f56e6a8fc296ebf88f71885578959f`. Synthetic fixture command `python3 /tmp/task125-attempt3-darkquartz/test_cfg_fixtures.py` result: `PASS production functions: build_cfg, transfer, mergeval, state_join, analyze_cfg/worklist fixed point` and `PASS unchanged branch local; equal/conflicting join; path write/invalidation; loop; scope mismatch+leave reachability; matching scope exit+slot reuse (Integer, stale String removed); incompatible stack; exception handler UNKNOWN`. The matching-scope case enters a scope, constructs a String local, leaves (removing that local), constructs an Integer in the reused slot, and verifies the later call receiver is Integer rather than inheriting stale String. It is distinct from the mismatched-scope reachability case. These are scratch analyzer fixtures only; no project/game tests ran.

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

Result: `PASS decoded mode-2 calls: 2248; TSV rows: 2248; unique offsets: 2248; exact set equality: yes`; hash as above. Type-count reconciliation is `Real 15 + String 64 + Integer 23 + Array 7 + Hash 0 + UNKNOWN 2139 = 2248`. Proven-row provenance also reconciles: 82 derive from typed function formals, 25 from typed `new` local construction, and 2 from direct literal assignment; `82 + 25 + 2 = 109` concrete rows. The receiver-provenance field records the receiver local-reference instruction plus its formal/local/literal lineage, including assignment lineage where applicable. UNKNOWN rows retain their corresponding unresolved provenance in the TSV.

## CFG construction, abstract state, and conservatism

The prior linear branch-clearing approach is not used. The importable scratch analyzer `/tmp/task125-attempt3-darkquartz/primitive_member_callsite_cfg.py` groups instructions by the nearest preceding function-table address, splits per-function basic blocks at branch/TRY targets, conditional/unconditional branch fallthroughs, and after `leave`/`return`, and creates block successors from decoded targets/fallthrough/terminators. `jump` and `cjump` targets are decoder-provided relative-to-next-instruction addresses. The opcode list and operand encodings are from `godot_port/scripts/csx_bytecode.gd:5–6, 36–80`; runtime instruction effects are cross-checked against `godot_port/scripts/csx_vm.gd:895–1181, 1183–1209, 1211–1512, 1514–1555`.

A worklist iterates block IN states to a fixed point (including backedges/loops); the receiver is taken from the converged call instruction IN state, before consuming the encoded call arguments. The state holds evaluation-stack abstract values, local slots, scope marks/depth, and pending local initialization. `enter` formal descriptors seed slots; `new` mode 1 creates a local of its decoded type; integer-index local loads refer to that slot; direct stores transfer proven RHS types, while compound/unproven writes invalidate. For a known scope stack, `leave` removes inner-scope slots so their slot indices cannot be reused as stale facts; if scope depth is unknown, it preserves CFG reachability and invalidates local facts rather than assuming termination. Mode-2 call results and other non-evidenced producers remain UNKNOWN. No type is inferred from method spelling or function name.

At joins, a slot remains a concrete type only if all incoming states prove that same type at that slot; provenance is unioned completely and deterministically, without truncation. Missing/conflicting local facts become UNKNOWN. Unequal evaluation-stack shapes collapse the abstract stack to an incompatible/unknown shape. A scope-stack mismatch carries `scope_unknown`, invalidates affected locals, and does not terminate a later `leave` or drop CFG successors. Tests in `/tmp/task125-attempt3-darkquartz/test_cfg_fixtures.py` invoke the production `build_cfg`, `transfer`, `mergeval`, `state_join`, and `analyze_cfg` worklist on synthetic instruction records. They cover unchanged locals across a branch, equal/conflicting joins, real path-local stores, loop fixed point, reassignment invalidation, mismatched-scope leave reachability, a separate matching-scope exit followed by different-typed reuse of the popped local slot (proving String does not persist as the receiver type), incompatible stack shapes, and exception-handler unknown input. No project/game tests were run.

Exception handling is conservatively represented from direct project VM evidence. `enter` with `count == -1` registers its decoded catch target in the current call frame (`csx_vm.gd:1100–1121`); the single decoded TRY instruction at image `0x25003` targets valid instruction `0x25039`. The CFG adds a synthetic exceptional predecessor at the handler block with unknown locals, unknown scope, and incompatible/unknown stack, even if the handler also has ordinary predecessors. This prevents omitted exceptional paths from leaving handler receivers falsely concrete; assignments after handler entry can re-establish slot types. All decoded TRY targets were recoverable as instruction boundaries (1/1). This is a conservative self-VM control-flow model, not an assertion of official runtime exception semantics.

The abstract decoder handles integer-index local loads precisely; name-indexed or nonlocal refs that cannot be tied to a proven local slot remain UNKNOWN. Calls are modeled as unknown-result producers (mode 2 has a result in the current VM path, but its type is not inferred); no interprocedural result analysis is claimed. These conservative boundaries can increase UNKNOWN counts, not prove a mismatch.

## Type counts and project-dispatch comparison

The complete site/provenance records are the TSV; grouped proven method counts below account for every non-UNKNOWN row. Current VM dispatch evidence is from `godot_port/scripts/csx_vm.gd`:

| Receiver type | Proven method and site count | Current dispatcher comparison |
|---|---|---|
| Real (15) | `Abs` 1, `Log` 2, `Power` 4, `Sqrt` 1, `Sin` 1, `Cos` 1, `Tan` 1, `ASin` 1, `ACos` 1, `ATan` 2 | All have matching cases in `_dispatch_real_method` (`:2387–2418`; cases `:2389–2413`). |
| String (64) | `GetLength` 1, `Left` 4, `Char` 3, `MakeUpper` 8, `Find` 45, `Middle` 2, `Replace` 1 | All have matching cases in `_dispatch_string_method`: `MakeUpper` `:1581–1582`, `GetLength` `:1585–1586`, `Find` `:1587–1589`, `Replace` `:1590–1593`, `Middle` `:1594–1597`, `Left` `:1598–1600`, and `Char` `:1604–1606`. |
| Integer (23) | `ShiftLeft` 5, `SetBit` 9, `TestBit` 9 | `SetBit` and `TestBit` are implemented (`_dispatch_int_method :2336–2384`, cases `:2338–2361`). No `ShiftLeft` case exists in that dispatcher; it falls through to the default at `:2383–2384`. |
| Array (7) | `GetLength` 6, `Swap` 1 | Both are implemented in `_dispatch_array_method`: `GetLength` `:1678–1679`, `Swap` `:1730–1738` (`:1670–1743` dispatcher). |
| Hash (0) | — | No statically proven Hash receiver. |

This comparison is a self-runtime source comparison, not a differential execution or official parity claim. Exactly five proven typed receiver/method sites lack a matching project case: all are Integer `ShiftLeft` (the five RGB/RGBA sites at image offsets in the TSV). The proprietary SDK registers `ECSInteger::ShiftLeft` in its method/function tables and implements it in `glscsobj_integer.cpp:490–504, 725–742`; paraphrased, its handler validates receiver-plus-one-argument arity, reads the shift count, updates the integer by left shifting, and returns an integer object. This establishes an official-source contract for that primitive method, not dynamic reachability or a demonstrated project runtime failure.

## `DebugCommandLine::TrimLeft` sites

All three decoded sites were traced after CFG convergence:

| Image offset | Method / argc | Receiver evidence | Classification |
|---|---|---|---|
| `0xC6BE15` | `TrimLeft` / 1 | instruction immediately before call is `element_indirect` at `0xC6BE14` | UNKNOWN dynamic indexed element |
| `0xC6BF9A` | `TrimLeft` / 1 | `element_indirect` at `0xC6BF99` | UNKNOWN dynamic indexed element |
| `0xC6C11B` | `TrimLeft` / 1 | `element_indirect` at `0xC6C11A` | UNKNOWN dynamic indexed element |

Decoder opcode names identify opcode 11 as `element_indirect` (`csx_bytecode.gd:5`); VM handling pops index and container and pushes a reference to the indexed value (`csx_vm.gd:1526–1531`). The CFG therefore establishes an indexed dynamic value, not that it is String. SDK `ECSString` registration maps `TrimLeft`/`TrimRight` to handlers (`glscsobj_string.cpp:431–458`); those handlers validate receiver-only arity, trim the corresponding side and return an integer (`:643–668`). The current project String dispatcher has no `TrimLeft`/`TrimRight` case and defaults at `csx_vm.gd:1575–1614`, but since these three receivers are UNKNOWN they are not counted as proven String dispatch gaps.

## Limits

The inventory proves static bytecode presence and only the stated receiver facts. No function-entry, callsite, branch, or exception-path dynamic reachability is established. The 2,139 UNKNOWN rows are unresolved evidence, not mismatches. The five Integer `ShiftLeft` calls are static coverage candidates only. No runtime/gameplay failure, official runtime parity, or fix recommendation is asserted.
