# Codec hardening: validation and evidence boundaries

This change preserves valid media behavior while making integer arithmetic,
output allocation, exception returns and the native decoder's actual parsing and
completion boundaries explicit. It does not change scene or rendering behavior.

The known-good MEI parity probe takes one immutable original movie path and
prints SHA-256 of all presented RGBA frames, all decoder reference anchors and
the entire PCM payload. It checks that the source hash is still the same at the
end. It writes no source or save data.

```sh
godot --headless --path godot_port \
  --script res://tests/native_mei_byte_parity_probe.gd -- /read-only/game/opening.mei
```

Run against separate baseline and candidate builds. The default playback-flag
run against the 68,446,404-byte opening asset processed 2,520 stored frames
and 841 decoder reference anchors. The hardening release candidate matched the
pre-change release build exactly for all three hashes. This is port-to-port
preservation, not proof that the native original decodes these same bytes.

The public no-game CI uses generated positive-format media only. Licensed game
assets are not checked into the repository or downloaded by CI. Independent
original-decoder evidence is tracked separately from this PR.
Android runtime behavior and memory-pressure instrumentation have not been
measured on a physical device in this change.
