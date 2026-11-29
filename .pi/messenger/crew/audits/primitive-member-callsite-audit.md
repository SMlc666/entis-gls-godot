# Primitive receiver / explicit-member callsite audit

**Disposition:** concrete self-runtime false-success mechanism exists, but this static pass does **not** prove that an original Story call reaches it with a primitive receiver. No behavior change is authorized by this audit. Read-only inspection/static decode only; no game execution, tests, or asset writes.

## Contract boundary

The committed A20 source-contract report (`.pi/messenger/crew/audits/a20-entisgls-try-throw-contract.md`, finding 5) says that the official SDK's dynamic `ExecuteCall` path errors when a valid receiver is used with non-null/non-automatic `csomThis` and the named member is missing; automatic mode can instead fall back to global lookup. That report explicitly limits the claim to that dynamic call path. This audit does not establish that project bytecode call mode 2 is the same encoding/path as official `csomThis`, and does not transfer the SDK rule to modes 0/1/3/4/5 or infer official behavior for this Story's sites.

## Project behavior

In `godot_port/scripts/csx_vm.gd:1215–1226`, project mode 2 pops `argc` values into `args`, resolves `args[0]` as receiver, and dispatches based on runtime type. String, int/bool, float, Array, and Dictionary routes are at `:1305–1345,1388–1394`; integer and real routes append a return value without checking a new error (`:1337–1345`), while string/array routes do check `last_error` first. Their dispatchers' default cases all return a zero result without setting an error: `_dispatch_string_method` `:1575–1613`, `_dispatch_array_method` `:1670–1742`, `_dispatch_hash_method` `:1746–1765`, `_dispatch_int_method` `:2336–2383`, and `_dispatch_real_method` `:2387–2416`. Thus an unknown name on any of those primitive/container receiver branches can complete as a successful mode-2 instruction and push a fabricated zero. This is project implementation evidence, not proof of a gameplay defect or official semantics.

## Original CSX inventory and evidence limits

The original `缘之空（全cg步兵版）/system/yosuga.csx` SHA-256 was verified before and after static inspection as `157be9eb39cdc2d3cb654096340ca686f4ef48ac7fd7a6255673ba5f0c79afb6`. Using the project's bytecode decoder (`godot_port/scripts/csx_bytecode.gd:19–77`) and VM-loaded function index, a static image scan found 1,414,381 instructions / 780 functions and **2,248 mode-2 callsites**. Counts are syntactic only: the VM dispatches each at runtime by the resolved value's type; bytecode's mode/name/argc does not encode receiver type. Method names span numeric operations, primitive/container operations, host objects, and script-object methods. The existing `godot_port/tools/audit_native_api.gd:48–82` also reports name×mode frequency, but does not record individual callsite owner, receiver provenance, or runtime reachability.

Representative potentially relevant sites (owner and byte offset are image-relative; `argc` includes the receiver):

| Site | Mode-2 call | Receiver evidence from nearby bytecode | Assessment |
|---|---|---|---|
| `DebugCommandLine@0xC6BCA6`, call `0xC6BE15` | `TrimLeft`, argc 1 | Immediately preceded by `element_indirect` at `0xC6BE14`, with two local loads (`0xC6BE06`, `0xC6BE0D`); this proves a dynamically indexed value, not its primitive type. | `TrimLeft` is absent from `_dispatch_string_method`'s supported cases (`csx_vm.gd:1575–1613`), so it would silently return 0 **if** that element resolves to String. Receiver type and dynamic reachability remain unproved. Other `TrimLeft` sites in this function: `0xC6BF9A`, `0xC6C11B` (same unresolved array-element pattern). |
| `Postprocessing@0x86EA`, call `0x8791` | `DumpObject`, argc 2 | No receiver type established by call record. | Unsupported by the listed primitive dispatcher cases, but not evidence of a primitive receiver. |
| `DumpContext@0xABD4`, call `0xAC58` | `DumpContext`, argc 1 | No receiver type established by call record. | Same limitation; do not infer a Hash/Array/String receiver from method spelling. |
| `fabs@0x12F3`, call `0x1312` | `Abs`, argc 1 | The containing function name is suggestive only; callsite encoding does not prove the receiver is Real. | `Abs` is supported by both int and real dispatchers; cannot use this as proof of receiver type. |

Across the bytecode callsite inventory I found no receiver whose Real/Hash/Array/Integer/String type could be established from the recorded mode/name/argc alone. The inspected suspicious String candidate is actually a dynamic array element, so it is not a proven String mismatch. This is a conservative negative finding, **not** proof that no statically recoverable primitive mismatch exists: I did not perform whole-program value-flow/type propagation over locals, fields, arrays, control-flow joins, or dynamic calls. Static presence also does not establish that any site is dynamically reachable.

## Lifetime / unwind

At mode-2 entry the VM removes the call's encoded arguments from `eval_stack` into a local `args` array before dispatch (`csx_vm.gd:1221–1226`). The silent default returns a scalar zero, which is then pushed on the successful paths described above. No receiver-retention or unwind/lifetime consequence is established by these sites. This audit did not exercise error unwinding or make a resource-lifetime claim.

## Limits

This is project self-runtime source/static-bytecode evidence only. No official runtime, SDK code, game execution, test suite, or dynamic CSX reachability was used. The read-only original asset hash remained unchanged. No speculative semantic rule or implementation change is proposed.
