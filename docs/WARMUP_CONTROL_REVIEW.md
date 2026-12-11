# Warmup settings, retained state and power-level behavior

On V2.8.4HF, iQuad’s **Warmup Mode Setting** can change the live coolant
limit without clearing the already-set ready flag or replacing the
threshold saved by the warmup reset routine. In the checked control cycles,
an enabled module held at a cold coolant value behaved differently
depending on whether the ready flag had already been set.
[V2 Dodge profile](../vehicles/vehicle_v2_dodge9802.json) · [Original-code replay](../audit/data/warmup_control.json)

## The settings bytes and their readers

The initialized-data copy maps image bytes `0x9DB7..0x9DBA` into
`0x2006CF..0x2006D2`. The four bytes are `00 8C 00 00`. They resemble
the ARM address `0x8C00` if interpreted as one little-endian word.
The supported consumers account for them as separate configuration bytes.

| SRAM byte | Initialization and consumers |
| --- | --- |
| `0x2006CF` | Warmup enable, default zero. AID 154 writes it at `0x6294`. The warmup helper reads it at `0x47C6` and `0x47D8`. |
| `0x2006D0` | The live warmup limit, default 140. AID 154 reads a 16-bit setting and stores its low byte here at `0x62B0`. The V2 Dodge profile declares 120–200 °F. The helper reads the byte at `0x47CC` and `0x47EA`. |
| `0x2006D1..D2` | Two working bytes written by the unprofiled AID 80 at `0x631C` and `0x6330`, both initially zero. The startup mirror copies them. Their wider purpose remains open. |

When a saved block is accepted, the original `0x5F14` path can replace
all four bytes through the 44-byte copy from `0x10FF00`. It then calls
`0x5F34` to mirror the four bytes individually. The replay witnesses the
four source reads at `0x5F4A`, `0x5F4E`, `0x5F54` and `0x5F58`. The
static writer ledger also identifies the startup copy and four ordinary
handler stores. General computed staging destinations and asynchronous
writers remain separately scoped. No supported use of the combined word
as a code pointer was found. [Configuration restore](INITIAL_STATE_CONFIG_REVIEW.md#configuration-source-at-0x10ff00) · [Store coverage](STORE_CONTEXT_COVERAGE.md) · [Execution discovery](EXECUTION_DISCOVERY_REVIEW.md)

## Two coolant tests with different state

The routine at `0x47B0` runs in reset and service modes. The incoming
coolant word is derived from the CAN coolant message and expressed in
whole degrees Fahrenheit. The additional readiness gate tests a word
formed from captured CAN boost plus an ADC contribution.
[Coolant capture](CAPTURE_SIGNAL_FLOW_REVIEW.md#what-comes-in) · [Boost arithmetic](CONTROL_SCALAR_INTEGRATION_REVIEW.md)

| When it runs | What it reads and changes |
| --- | --- |
| Reset call at startup `0x784A` or dispatcher reinitialization `0x78DA` | Clears ready and edge state, then caches a threshold at `0x20042F`. It uses 120 with warmup disabled and the configured limit byte with warmup enabled. |
| Service readiness check | Sets ready at `0x200431` if warmup is disabled, the working power selector is 1, or coolant is at least the **current** limit and the boost word is below 15. The helper leaves an already-set ready byte in place when the condition later fails. |
| Service edge check | Uses a separate, strict comparison against the **cached** threshold. If coolant is above it and the edge has not already latched, it sets `0x200430` and `0x200432`. The early timing-scalar routine can test `0x200432` independently of the current readiness result. |

AID 154 writes its working bytes and can set the update flag. Its
reviewed straight-through path into AID 146 makes no warmup reset call.
The compound handler review documents the separate AID 146 writes. The
replay holds that staged value equal to its working copy.
[Warmup helper](CONTROL_HELPER_REVIEW.md#persistent-latch-at-0x47b0) · [Compound update](COMPOUND_AID_UPDATE_REVIEW.md) · [Timing scalar branch](SCALAR_TELEMETRY_REVIEW.md#branch-and-state-map)

## What changed in the original cycle

The replay supplies complete ordinary updates at the receive-buffer boundary
and runs the original parser, update handler and cycle. It keeps the working
power selector at 5, its mapped value at 50, and the actual timer clock
status clear in the fixture. These values show the following paths.

| Condition in order | State observed |
| --- | --- |
| Warmup disabled, then enabled while coolant remains 100 °F | The disabled cycle sets ready. The update changes the live setting but preserves ready on the next cold cycle. AID 9 continues returning 5 and the TC0 compare store is admitted. |
| Reset while set to 140 °F, then change the setting to 180 °F and supply 150 °F | The cached threshold stays at 140. The edge latches and readiness stays clear. AID 9 returns marker `0xE4`, the cycle’s mapped selector is zero, and the latch-zero copy replaces the calculated CAN timing word with the captured one. |
| Supply 180 °F with the combined boost word at 15, then below 15 | The equality case remains blocked at 15 and first sets ready below 15. AID 9 returns 5 again, the mapped selector is 50, and the TC0 compare store is admitted. The timing replacement is bypassed in that fixture. |
| Cool back to 100 °F, then run the reset helper | Ready survives the fall in temperature. Reset clears it and caches 180, so the next cold cycle blocks again. |

When readiness is clear, the helper at `0x506C` produces the power-level
marker and maps the selector to zero. This local difference feeds the
TC0 gate and can change the CAN timing source. Other output branches have
their own gates. The observed compare writes do not establish pump pulse
width or installed warmup behavior. [Power-level report](CONTROL_SELECTOR_REVIEW.md) · [Separate CAN timing stores](CAPTURE_SIGNAL_FLOW_REVIEW.md#what-goes-back-toward-the-truck)

## Working value and startup mirror

AID 154 has no table-2 response pointer. An unprofiled two-byte read,
AID 79, points to the startup mirror at `0x200BDC`. Its two bytes are
the enable and limit copied at startup. AID 80 points to the next pair at
`0x200BDE`. In the replay, an AID 154 update changes both working fields
while AID 79 continues to read the old startup pair. Supplying a different,
accepted configuration block at the restore entry changes both working
and mirrored bytes. That establishes when this mirror was written in the
checked paths. Runtime flash persistence and arbitrary response writers
remain separate questions. [AID pointer audit](../audit/data/aid_table_audit.json) · [Original replay](../audit/data/warmup_control.json)

## Reproduce the evidence

```sh
uv run --with unicorn==2.1.4 python audit/tools/emulate_warmup_control.py firmware_v2.8.4HF.bin --output audit/data/warmup_control.json --json
```

The report retains ordered field reads, timer and timing-word decisions,
the two restore cases, and the eight foreground cycles. It models the
supplied coolant word and initialized control state. No vehicle traffic
or flash write is part of the replay.
