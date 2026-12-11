# Configuration restore and the change flag

V2.8.4HF loads a configuration block at startup and later tracks selected
changes in SRAM. In the reviewed foreground path, PA28 high clears the flag
without calling the flash writer. Pulling PA28 low in the replay reinitializes
peripherals and resumes control with the new values still in RAM. The image
shows where startup gets the block. Its origin and the board behavior across
a complete power loss remain unresolved.

## Startup loads versus recorded flash calls

| Path | Source evidence |
|---|---|
| Configuration restore | At `0x77EC` the startup continuation calls `0x5F14`. If byte `0x10FF00` equals `A5`, it copies 44 bytes to `0x2006CC`. The response mirror runs in both cases. |
| Neighboring constants | `0x73CC` returns `0x10FD00`, and `0x73DC` returns `0x10FE00`. Startup immediately calls the next helper after each return. Neither value is read as a destination or a source by those calls. The following vector helper at `0x73E4` overwrites R0 before using it. |
| Page writer | The sole decoded incoming transfer to `0x6B20` is the vector-maintenance call at `0x7422` with address zero and length 128. The wrapper calls the relocated page writer at `0x6B36`. The vector caller overwrites its returned R0 with the scratch pointer. |
| Separate startup command | `0x77E4` calls the relocated helper at `0x200CFC`. Its synthetic write is the already reviewed security command, before the configuration restore and dispatcher. |

The audit scans PC-relative word loads at 8,051 accepted starts, including
the copied helper bodies. The one exact `0x10FF00` literal reference is
the restore path. It checks the recorded direct transfers and the resolved
indirect reference inventory. Computed addresses, unresolved indirect callers,
runtime aliases and code outside the supplied image are outside this claim.
[Literal and caller evidence](../audit/data/config_change_persistence.json) · [Startup restore](INITIAL_STATE_CONFIG_REVIEW.md) · [Flash helper contracts](STARTUP_PERSISTENCE_REVIEW.md)

## What happens after an ordinary setting change

Several reviewed handlers set byte `0x200AC4` when they change a working
field. The decoded state-1 pin-high branch loads and tests it at
`0x792A..0x7930`. If set, `0x7932` clears it, then both paths call
`0x74C4` for the separate input decision. The path from state 0 to
state 1 invokes peripheral reinitialization at `0x78C0`
and resets the warmup latch at `0x78DA`. It does not call the startup
configuration restore. Initialization can also clear the flag through
the generic SRAM fill. The broader store census retains its unresolved
`0x7D6C` destination context.
[Known change writers](COMPOUND_AID_UPDATE_REVIEW.md) · [Main loop](MAIN_LOOP_STATE_REVIEW.md)

Four original-byte cases cross accepted or rejected startup magic with
the presence or absence of one ordinary completed update for **Power Level**
(AID 9) and **Warmup Mode Setting** (AID 154). The modeled source contains
a prior selector 2 and a warmup threshold 150 °F. It is read-only in the
harness. Rejected magic instead leaves the initialized selector 0 and
threshold 140 °F. When present, the received update sets selector 5,
enables warmup and raises the threshold to 160 °F.

| Point in the update cases | Flag | Working selector and warmup | Foreground state |
|---|---:|---|---:|
| After ordinary control receives the update | 1 | 5, enabled, 160 °F | 1 |
| After PA28 high with the selected inputs | 0 | 5, enabled, 160 °F | 0 |
| After PA28 low and peripheral reinitialization | 0 | 5, enabled, 160 °F | 1 |
| After the next normal control cycle | 0 | 5, enabled, 160 °F | 1 |

The no-update cases make no flag store and preserve their separate startup
values. All four runs accept the equal-vector comparison. Their only flash
command is the separate pre-dispatch startup command. The result identifies
RAM retention across the modeled pin cycle. It does not establish which
signal drives PA28 on the V2.2 board or how the off-image block is written.
[Four replay traces](../audit/data/config_change_persistence.json) · [Truck notes](VEHICLE_INTEGRATION.md)

## Reproduce

The replay uses the exact V2.8.4HF image. A fresh bounded Binary Ninja decode
covers 51 instruction starts in the restore, flag test, vector caller,
startup and reinitialization spans. The byte-verified IDA export covers
each of those instruction bytes.

```sh
uv run --with unicorn==2.1.4 python audit/tools/emulate_config_change.py firmware_v2.8.4HF.bin --output audit/data/config_change_persistence.json --json
```
