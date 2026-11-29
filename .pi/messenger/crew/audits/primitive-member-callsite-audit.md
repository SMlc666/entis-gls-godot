# Primitive receiver / explicit-member callsite audit

**Disposition:** The corrected, construction-aware inventory contains five statically typed Integer `ShiftLeft` callsites for which the current project Integer dispatcher has no matching case. This is a dispatch-coverage candidate, not a demonstrated runtime failure: dynamic reachability and runtime argument values are not established. Two Array receivers are now proven from local construction and route to a supported `GetLength` case. This audit does not recommend implementation or semantic changes.

## Source identity, handling, and contract boundary

Original input `缘之空（全cg步兵版）/system/yosuga.csx` SHA-256 before analysis: `157be9eb39cdc2d3cb654096340ca686f4ef48ac7fd7a6255673ba5f0c79afb6`; after analysis: `157be9eb39cdc2d3cb654096340ca686f4ef48ac7fd7a6255673ba5f0c79afb6`. It was read only. No game, tests, or asset-processing commands were run, and no project code was changed.

The local SDK archive license at `/root/reference-sources/entisgls-sdk-legal/EntisGLS4.07.03\\license.txt` restricts redistribution of source/library/material and requires permission for redistribution. This report includes only SDK source paths, line references, and paraphrases; no SDK source was copied into the repository.

The SDK enum `/root/reference-sources/entisgls-runtime-probe-2026-11-30/EntisGLS4.07.03/EntisGLS3/GLS3/Include/glsscript.h:88–94` lists `csomImmediate`, `csomStack`, `csomThis` in order, so encoded mode value 2 is `csomThis`. The committed report `.pi/messenger/crew/audits/a20-entisgls-try-throw-contract.md`, finding 5, cites `glscs_context.cpp:3077–3154` for this limited dynamic contract: on the described `ExecuteCall` path a valid receiver with non-null/non-automatic explicit-this mode and an absent member returns an error; automatic mode may fall back to global lookup. That is a narrowly scoped SDK source finding, not proof of execution or failure for any callsite below.

## Inventory and reproduction

Machine-readable inventory: [primitive-member-callsite-inventory.tsv](primitive-member-callsite-inventory.tsv). It contains **2,248 data rows**, excluding its header, with one row for each decoded call opcode with mode 2. SHA-256: `68dcdf5058f02835570c510ab50ebec4267ca38c728778fc46f25eac6d35aea3`.

Reproduction used the read-only project `CsxIndex` / `CsxBytecode` reader via `/tmp/export_csx.gd`, and the construction-aware scratch generator `/tmp/build_inventory.py`. Both scratch scripts are outside the repository. From the repository root:

```sh
godot --headless --path godot_port --script /tmp/export_csx.gd
python3 /tmp/build_inventory.py
sha256sum .pi/messenger/crew/audits/primitive-member-callsite-inventory.tsv
```

The input is the original CSX path identified above. The export reported image size 13,036,314 bytes, 1,414,381 decoded instructions, and 780 function-table entries. The generator selects every opcode-8 `call` with `mode == 2`; it writes the instruction start relative to the image section as `image_offset` (`0x`-prefixed hex), not a file offset. Owner is the nearest preceding function-table address. `argc` is the encoded call argument count, including the receiver.

Classification vocabulary is `Real`, `Hash`, `Array`, `Integer`, `String`, or `UNKNOWN`. The provenance field identifies the local reference and its source declaration/assignment, literal/producer instruction, or unknown producer. Counts are: `Real` 15, `Array` 2, `Hash` 0, `Integer` 5, `String` 8, and `UNKNOWN` 2,218. The complete unresolved-site listing is the inventory's 2,218 rows with `receiver_type=UNKNOWN`; it is not a mismatch list. The complete proven-site listing is reproduced below and in the TSV.

## Decoder and receiver propagation

The decoder's opcode and type tables are in `godot_port/scripts/csx_bytecode.gd:5–6`. `new` operand decoding at `:36–43` is a mode byte, type byte, class name only for type 0, then variable name. The VM confirms the semantics at `godot_port/scripts/csx_vm.gd:896–940`: for `new` mode 1 it creates a stack local; type codes 2–6 initialize Array, Dictionary/Hash, Integer, Real, and String values respectively (`:912–934`); mode 2 instead creates a `this` member and was not treated as a local. The previous generator's blanket `UNKNOWN` treatment of `new` mode 1 was therefore incorrect.

The scratch pass now tracks local values in function-local order and scope boundaries. `enter` formal descriptors seed typed locals only from their encoded type; typed `new mode 1` adds a typed local with `new-local:<name>:<type>@offset` provenance. Local mode loads with integer indices reference those exact local positions; the project VM confirms local index lookup through `local_order` at `csx_vm.gd:978–998`. A declared local's initializer store updates its tracked value from the initializer RHS; subsequent plain assignments copy a proven RHS type or invalidate the local to `UNKNOWN` when the RHS is unresolved. Compound stores invalidate rather than assuming a result type. This models the VM's pending-new declaration handling and local store path at `csx_vm.gd:1042–1096`. Function entry resets local/stack state; nested lexical `enter` records local count and `leave` drops locals added in that scope, matching `csx_vm.gd:1098–1169`. Thus locals and reused slots are not carried across functions or lexical scope retirement.

For CFG conservatism, a conditional or unconditional branch clears the abstract evaluation stack and invalidates all local facts at the edge (`cjump` / `jump`; bytecode operands decoded at `csx_bytecode.gd:74–80`). This is a conservative join policy: no type is retained based on one path across a branch; a value is recovered only by a later direct declaration/assignment with proven RHS. It can leave a type unknown even where a more complete CFG fixed-point analysis might prove agreement on all incoming paths. It does not use method spelling, function name, or reachability to infer types. Direct immediate loads use the encoded primitive/container type (`csx_bytecode.gd:117–132`; VM `csx_vm.gd:948–977`). Dynamic array elements, indirect elements, object fields, global/data references, and unproven call results are `UNKNOWN`. Known dispatcher returns are tagged only for directly supported typed cases; no `return-of-*` result contributes a proven receiver in this inventory.

This method corrects the earlier omission by recognizing direct local construction, but deliberately does not claim a complete interprocedural or fixed-point CFG type proof. An independent reproduction can review exact per-call local provenance in the TSV and rerun the commands above.

## Project dispatcher comparison: every proven receiver site

The VM's mode-2 member-call path obtains receiver from `args[0]` after popping `argc` values (`godot_port/scripts/csx_vm.gd:1211–1222`), then routes String/Integer/Real/Array/Dictionary to their matching dispatchers (`:1305–1345,1388–1395`). Supported branches and the fallback return behavior are visible in String `:1575–1614`, Array `:1670–1743`, Hash `:1746–1766`, Integer `:2336–2384`, and Real `:2387–2418`.

| Owner | Image offset | Method | argc | Proven receiver | Provenance | Current dispatcher comparison |
|---|---:|---|---:|---|---|---|
| `fabs` | `0x1312` | `Abs` | 1 | Real | local 0 ← `enter` formal `x:real` at `0x12F3` | Supported by Real dispatcher `Abs` (`:2387–2390`). |
| `log` | `0x134A` | `Log` | 1 | Real | local 0 ← formal `x:real` at `0x132D` | Supported (`:2409–2410`). |
| `log10` | `0x1391` | `Log` | 2 | Real | local 0 ← formal `x:real` at `0x1365` | Supported (`:2409–2410`). |
| `pow` | `0x13D7` | `Power` | 2 | Real | local 0 ← formal `x:real` at `0x13AC` | Supported (`:2411–2413`). |
| `sqrt` | `0x1415` | `Sqrt` | 1 | Real | local 0 ← formal `x:real` at `0x13F6` | Supported (`:2391–2392`). |
| `sin` | `0x144F` | `Sin` | 1 | Real | local 0 ← formal `x:real` at `0x1432` | Supported (`:2393–2394`). |
| `cos` | `0x1487` | `Cos` | 1 | Real | local 0 ← formal `x:real` at `0x146A` | Supported (`:2395–2396`). |
| `tan` | `0x14BF` | `Tan` | 1 | Real | local 0 ← formal `x:real` at `0x14A2` | Supported (`:2397–2398`). |
| `asin` | `0x14F9` | `ASin` | 1 | Real | local 0 ← formal `x:real` at `0x14DA` | Supported (`:2399–2400`). |
| `acos` | `0x1535` | `ACos` | 1 | Real | local 0 ← formal `x:real` at `0x1516` | Supported (`:2401–2402`). |
| `atan` | `0x1571` | `ATan` | 1 | Real | local 0 ← formal `x:real` at `0x1552` | Supported (`:2403–2404`). |
| `atan2` | `0x15BD` | `ATan` | 2 | Real | local 0 ← formal `x:real` at `0x158E` | Supported (`:2403–2404`). |
| `BezierR64::pt` | `0x23F3` | `Power` | 2 | Real | local 1 ← formal `t:real` at `0x22E1` | Supported (`:2411–2413`). |
| `Bezier2D::pt` | `0x2B40` | `Power` | 2 | Real | local 1 ← formal `t:real` at `0x2A29` | Supported (`:2411–2413`). |
| `Bezier3D::pt` | `0x3271` | `Power` | 2 | Real | local 1 ← formal `t:real` at `0x315E` | Supported (`:2411–2413`). |
| `AddjustString` | `0x5613` | `GetLength` | 1 | String | local 0 ← formal `src:string` at `0x55C0` | Supported by String dispatcher `GetLength` (`:1575–1586`). |
| `RGB` | `0x5955` | `ShiftLeft` | 2 | Integer | local 0 ← formal `r:integer` at `0x5923` | **No Integer case; reaches default zero return** (`:2336–2384`). |
| `RGB` | `0x597F` | `ShiftLeft` | 2 | Integer | local 1 ← formal `g:integer` at `0x5923` | **No Integer case; reaches default zero return** (`:2336–2384`). |
| `RGBA` | `0x59EC` | `ShiftLeft` | 2 | Integer | local 3 ← formal `a:integer` at `0x59B1` | **No Integer case; reaches default zero return** (`:2336–2384`). |
| `RGBA` | `0x5A16` | `ShiftLeft` | 2 | Integer | local 0 ← formal `r:integer` at `0x59B1` | **No Integer case; reaches default zero return** (`:2336–2384`). |
| `RGBA` | `0x5A42` | `ShiftLeft` | 2 | Integer | local 1 ← formal `g:integer` at `0x59B1` | **No Integer case; reaches default zero return** (`:2336–2384`). |
| `AdvScreen::setToneFilter` | `0x20A15` | `MakeUpper` | 1 | String | local 1 ← formal `type:string` at `0x209BB` | Supported (`:1581–1582`). |
| `PlayBgm` | `0x21443` | `MakeUpper` | 1 | String | local 0 ← formal `file:string` at `0x21403` | Supported (`:1581–1582`). |
| `PlayEnvSe` | `0x22FF1` | `MakeUpper` | 1 | String | local 0 ← formal `file:string` at `0x22FB3` | Supported (`:1581–1582`). |
| `StopEnvSe` | `0x2354E` | `MakeUpper` | 1 | String | local 0 ← formal `file:string` at `0x234F5` | Supported (`:1581–1582`). |
| `Change` | `0x28540` | `MakeUpper` | 1 | String | local 0 ← formal `str:string` at `0x28519` | Supported (`:1581–1582`). |
| `ConfigWindow::applyToSysytem` | `0x362B7` | `GetLength` | 1 | Array | local 1 ← `new array` local `list` at `0x36256` | Supported by Array `GetLength` (`:1678–1679`). The declaration precedes call; no intervening assignment changes the tracked receiver. |
| `ConfigWindow::run` | `0x37D23` | `GetLength` | 1 | Array | local 2 ← `new array` local `list` at `0x37CC2` | Supported (`:1678–1679`); same direct local-construction flow. |
| `CheckSetupCg` | `0x5AD99` | `MakeUpper` | 1 | String | local 0 ← formal `str:string` at `0x5AD35` | Supported (`:1581–1582`). |
| `CheckSetupBustup` | `0x5F604` | `MakeUpper` | 1 | String | local 0 ← formal `str:string` at `0x5F579` | Supported (`:1581–1582`). |

No Hash receiver was proven. The two Array sites are the specifically recovered `new mode 1`, type-2 constructions absent from the previous report. All 15 Real sites use matching cases. The eight proven String sites use only `GetLength` and `MakeUpper`, both implemented above; no proven typed String site is unsupported. The five typed Integer `ShiftLeft` sites are the only proven receiver/method pairs lacking a matching current dispatcher case among these five primitive/container categories.

## `DebugCommandLine::TrimLeft` trace

Each of the three callsites has `argc=1`. The receiver is `element_indirect` immediately before the call, hence a dynamic element, not a statically proven String:

| Offset | argc | Receiver provenance/type | Evidence |
|---|---:|---|---|
| `0xC6BE15` | 1 | `element_indirect@0xC6BE14`, UNKNOWN | Array/index stack values feed `element_indirect`; no element-value type evidence. |
| `0xC6BF9A` | 1 | `element_indirect@0xC6BF99`, UNKNOWN | Same dynamic element construction. |
| `0xC6C11B` | 1 | `element_indirect@0xC6C11A`, UNKNOWN | Same dynamic element construction. |

SDK `ECSString`'s registration and function table associate `TrimLeft` / `TrimRight` with their handlers (`glscsobj_string.cpp:431–458`). The handlers verify receiver-only arity, trim the matching side of the string and return an integer (`:643–668`). This is authoritative SDK implementation evidence for an `ECSString` receiver, not evidence these CSX array elements are Strings or that the calls execute. The project String dispatcher has neither method and falls through to zero (`godot_port/scripts/csx_vm.gd:1575–1614`). Since all three receiver types remain UNKNOWN, none is counted as a proven String mismatch.

## SDK `ECSInteger::ShiftLeft`

The SDK integer method-name and function-pointer tables register `ShiftLeft` to `ECSInteger::Call_ShiftLeft` (`glscsobj_integer.cpp:490–504`). Its implementation verifies a two-object argument list (receiver plus one argument), obtains the shift count as integer, updates the integer value with a left shift, and returns an integer object (`:725–742`). Therefore the official SDK source provides an authoritative Integer method contract for the five statically typed `ShiftLeft` candidates. This does not establish project dispatcher support or dynamic reachability; the project's `_dispatch_int_method` has no corresponding branch and ends in a zero default (`csx_vm.gd:2336–2384`).

## Unknown sites, reachability, and limits

There are **2,218 `UNKNOWN`** rows; the TSV is the exact site-by-site listing, including owner, offset, method, argc, and provenance. Common unknown provenance includes fields/references, dynamic array elements, unresolved local loads, unsupported load modes (global/data), operations, and call results without a directly evidenced return type. They are not counted as mismatches. The inventory tracks types from encoded declarations and straight-line bytecode evidence, not caller values, dynamic execution, or a whole-program dataflow proof.

Offsets establish bytecode presence only. No claim is made that any listed function is entered, that a formal receives a particular runtime value, that a callsite is reachable, or that any candidate causes a game-visible failure. The five `ShiftLeft` sites remain static coverage candidates. No receiver-retention, unwind, or resource-lifetime consequence was established; no lifetime conclusion is made.
