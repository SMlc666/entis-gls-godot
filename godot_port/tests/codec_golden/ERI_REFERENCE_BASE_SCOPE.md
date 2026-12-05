# Still ERI external base composition is not yet qualified

There are two distinct dependency mechanisms:

- Pinned `arc_unpacker` interprets the `descript` section (UTF-16LE
  with BOM, otherwise raw text) as key/value lines and recognizes
  `#reference-file`. Its existing composition adds decoded RGB
  channel bytes to the decoded base image, with byte wrap and base
  alpha preserved. The overlap is the two image rectangles; the
  result uses the base canvas. This is upstream implementation
  evidence, **not** a verified original game/UI resolver contract.
- Original ERISA-Library 1.07e exposes caller-provided
  `SetRefPreviousFrame`/`dfDifferential` at the picture API. That
  alone does not prove how an external filename resolves, which
  archive wins, or whether an application applying the `descript`
  mechanism uses that exact API. MEI I/P/B reference ordering is
  likewise not proof of still ERI resource resolution.

The port's in-memory Arc shim deliberately returns no external base.
The independently qualified standalone DCT ERI path also requires one
opaque intra picture and no nonempty `descript`. The current 2,420 active
ERI resource inventory contains no `#reference-file` marker in either the
2,370 raw entries or the 50 SDK-unpacked compressed entries (34 frame
archive, 6 option archive, 10 title archive). The existing active corpus
parity therefore cannot verify external-base composition. It also does
not establish behavior of a dependency chain in a different title.

Before enabling a resolver, obtain a positive SDK-authored or original
dependent-and-base pair and an independent composed output. Keep
resolution in the resource owner's existing VFS precedence, never in
the neutral parser or an ambient working directory. Pass owned validated
snapshots to the core, reject absent/ambiguous/incompatible dependencies
rather than displaying the delta as a complete image, and bound the
whole chain and decoded surfaces under the existing ledger. Certify
coordinate/stride, RGB byte arithmetic, alpha, and repeated/cached
ownership with legitimate positive input. Do not infer those semantics
from the successful unrelated still or movie corpus.
