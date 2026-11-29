# Primitive receiver / explicit-member callsite audit

**Disposition:** the inventory contains five formal-Integer `ShiftLeft` sites for which the current Integer dispatcher has no matching case. This is a statically evidenced dispatch-coverage candidate, not a demonstrated runtime failure: neither their dynamic reachability nor actual argument values are established. No implementation or semantic change is recommended by this audit.

## Source identity, handling, and contract boundary

Original input `缘之空（全cg步兵版）/system/yosuga.csx` SHA-256 was `157be9eb39cdc2d3cb654096340ca686f4ef48ac7fd7a6255673ba5f0c79afb6` before analysis and the same after analysis. The file was read only; no game, tests, or asset-processing commands were run. The proprietary SDK archive license was checked at `/root/reference-sources/entisgls-sdk-legal/EntisGLS4.07.03\\license.txt`; its terms restrict redistribution of SDK source/library/material and call for permission for redistribution. Only local line references and paraphrased findings are recorded here; no SDK source was copied into the repository.

The SDK enum at `/root/reference-sources/entisgls-runtime-probe-2026-11-30/EntisGLS4.07.03/EntisGLS3/GLS3/Include/glsscript.h:88–94` lists `csomImmediate`, `csomStack`, then `csomThis`; these implicit enum values establish encoded mode 2 as `csomThis`. The committed source-contract report `.pi/messenger/crew/audits/a20-entisgls-try-throw-contract.md` finding 5 (its cited `glscs_context.cpp:3077–3154`) says only that on the documented dynamic `ExecuteCall` path a valid receiver with non-null/non-automatic `csomThis` and absent member returns an error; automatic mode can instead fall back to global lookup. That narrow runtime finding is not evidence of the runtime behavior/reachability of any CSX site below.

## Complete inventory and reproducibility

Machine-readable artifact: [primitive-member-callsite-inventory.tsv](primitive-member-callsite-inventory.tsv). It contains **2,248 data rows** (header excluded), one per decoded mode-2 call. SHA-256: `b4bd1beb46b44f7a63d188b543f700bec3aaae9a74295ec52065f37905ca7fad`.

Reproduction used the repository's read-only `CsxIndex` / `CsxBytecode` readers and two scratch scripts outside the repository:

```sh
godot --headless --path godot_port --script /tmp/export_csx.gd
python3 /tmp/build_inventory.py
sha256sum .pi/messenger/crew/audits/primitive-member-callsite-inventory.tsv
```

Input is the original CSX path above. The export decoded the image section from image-relative offset 0; reported totals were image size 13,036,314 bytes, 1,414,381 instructions, and 780 function-table entries. The generator enumerates every decoded opcode-8 `call` whose `mode` operand is 2. TSV `image_offset` is the instruction start relative to the image section (hex, `0x` prefix), not the file offset. Owner is the function-table entry with the greatest image address not exceeding the call. `argc` is the encoded call argument count, including receiver.

The abstract provenance pass tracks straight-line evaluation-stack values; immediate primitive/container loads are tagged by literal type, formal parameter loads by their `enter` descriptor, and proven supported dispatcher return categories where the return type is directly evident from the corresponding project branch. `element`/`element_indirect`, field/global/data access, non-formal locals, unproven call results, and stack values at control-flow edges/joins are `UNKNOWN`. Formal parameters marked integer/real/string in the function's `enter` metadata are recorded as declared formal types (not claims about values supplied by all possible callers). Locals were deliberately left unknown rather than propagating a declaration through unexamined assignments. The vocabulary is `Real`, `Hash`, `Array`, `Integer`, `String`, or `UNKNOWN`; provenance gives the originating formal or the producer instruction. Counts: Real 15, Hash 0, Array 0, Integer 5, String 79, UNKNOWN 2,149.

This is a conservative local static analysis, not a whole-program type proof: it does not resolve caller-to-callee argument values, fields, array contents, all local reaching definitions, or arbitrary CFG joins. It therefore excludes some possibly inferable sites rather than turning suggestive method/function names into receiver types.

## Project dispatch comparison

Project VM mode 2 treats `args[0]` as receiver after popping `argc` values (`godot_port/scripts/csx_vm.gd:1211–1222`), then routes Strings at `:1305–1335`, Integers/bools at `:1337–1342`, Reals at `:1343–1345`, Arrays at `:1388–1392`, and Dictionaries at `:1393–1395`. String supported cases are `IsMatchUsage`, `MakeUpper`, `MakeLower`, `GetLength`, `Find`, `Replace`, `Middle`, `Left`, `Right`, `Char`, `Call` (`:1575–1614`). Array cases are `IsButtonChecked`, `GetLength`, `IsEmpty`, `Find`, `Push`, `Pop`, `Insert`, `Remove`, `RemoveAll`, `Swap`, `Clear` (`:1670–1743`). Hash cases are `GetLength`, `GetTagName`, `IsEmpty`, `Remove`, `RemoveAll`, `Clear` (`:1746–1766`). Integer cases are `TestBit`, `SetBit`, `ResetBit`, `Abs`, `Char`, `Format`, `RotateLeft`, `RotateRight` (`:2336–2384`); Real cases are `Abs`, `Sqrt`, `Sin`, `Cos`, `Tan`, `ASin`, `ACos`, `ATan`, `Round`, `Floor`, `Log`, `Power`, `Pi` (`:2387–2418`). Each dispatcher ends in a default returning zero (`String :1613–1614`, `Array :1742–1743`, `Hash :1765–1766`, `Integer :2383–2384`, `Real :2416–2418`). In the callsite entry paths, String and Integer check `last_error` before pushing, while Real, Array, and Hash append the dispatcher result without a new error check (`:1333–1345,1388–1395`).

**Five typed-Integer candidates unsupported by the Integer dispatcher:**

| Owner | Image offset | Method | argc | Receiver evidence | Comparison |
|---|---:|---|---:|---|---|
| `RGB` | `0x5955` | `ShiftLeft` | 2 | formal `r:integer`, `enter` at `0x5923` | No `ShiftLeft` case in `_dispatch_int_method`; falls through to zero default. |
| `RGB` | `0x597F` | `ShiftLeft` | 2 | formal `g:integer`, `enter` at `0x5923` | Same unsupported/default path. |
| `RGBA` | `0x59EC` | `ShiftLeft` | 2 | formal `a:integer`, `enter` at `0x59B1` | Same unsupported/default path. |
| `RGBA` | `0x5A16` | `ShiftLeft` | 2 | formal `r:integer`, `enter` at `0x59B1` | Same unsupported/default path. |
| `RGBA` | `0x5A42` | `ShiftLeft` | 2 | formal `g:integer`, `enter` at `0x59B1` | Same unsupported/default path. |

The 15 typed-Real sites call `Abs`, `Log`, `Power`, `Sqrt`, `Sin`, `Cos`, `Tan`, `ASin`, `ACos`, or `ATan`; each has a matching Real dispatcher case. The 79 typed-String sites use only `GetLength`, `Middle`, `Left`, `Char`, `MakeUpper`, `Find`, `Replace`, or `Call`, each present in the String route. No Hash/Array receiver was proven by this pass. For all individual typed supported sites, owner, offset, method, argc, and provenance are recorded in the TSV. No inference is made for the 2,149 UNKNOWN rows.

## `DebugCommandLine::TrimLeft` trace

All three sites have `argc=1`; each's receiver is the dynamic array element produced immediately before the call. The enclosing bytecode loads local index 1 then local index 2, applies `element_indirect`, then calls the member; prior loop code obtains an array length from local 2 (`GetLength`) and compares it while iterating. Thus the receiver is a dynamically indexed array value, not proven to be String (or any other primitive):

| Owner | Offset | argc | Provenance/type |
|---|---:|---:|---|
| `DebugCommandLine` | `0xC6BE15` | 1 | `element_indirect@0xC6BE14`, `UNKNOWN` |
| `DebugCommandLine` | `0xC6BF9A` | 1 | `element_indirect@0xC6BF99`, `UNKNOWN` |
| `DebugCommandLine` | `0xC6C11B` | 1 | `element_indirect@0xC6C11A`, `UNKNOWN` |

The SDK source's `ECSString` method-name table registers `TrimLeft` and `TrimRight` and its corresponding function table points those names to the two handlers (`glscsobj_string.cpp:431–458`). The handlers validate receiver-plus-zero-argument arity, mutate the underlying string by trimming the corresponding side, and return an integer (`:643–666`). This is relevant SDK implementation evidence, not proof the three array elements are SDK strings or are dynamically reached. Current project String dispatcher has no `TrimLeft` or `TrimRight` case; an actually-String receiver would hit its default zero return (`csx_vm.gd:1575–1614`). Because the three receivers remain UNKNOWN, none is counted as a proven String mismatch.

## Reachability, limitations, lifetime

The offsets establish syntactic bytecode callsites only. No official runtime or game execution was performed; the static inventory and declared-formal classifications do not establish that functions are entered, that formal arguments have their declared values at runtime, or that calls are reached. The five `ShiftLeft` findings are therefore coverage candidates, not proven gameplay defects. Fields and dynamic array elements remain UNKNOWN absent value-flow evidence. No receiver retention, unwind, or resource-lifetime consequence was established, so no lifetime conclusion is made.
