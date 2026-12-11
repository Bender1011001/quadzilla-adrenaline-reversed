# Where the reviewed firmware stores can write

This ledger joins the destination evidence for all **1,063** inventoried
V2.8.4HF store instructions by source address. Coverage describes the
available contracts under their recorded conditions. Runtime reachability
and alternate caller contexts remain open.
[Machine-readable coverage ledger](../audit/data/store_context_coverage.json)

| Evidence | Sites |
| --- | ---: |
| Original broad Thumb fixed-address or stack-relative results | 942 |
| Additional dispatcher-frame destinations | 41 |
| Control and ADC caller, loop and division contracts | 14 |
| Peripheral and main-state caller and pointer contracts | 19 |
| Buffer and queue helper contracts | 22 |
| ARM and copied Thumb contracts outside the broad Thumb domain | 24 |
| Staging store with a scoped footprint and an open general binding | 1 |
| **Inventory total** | **1,063** |

The **96 additional Thumb contracts** address rows that remain unresolved in
the broad artifact under its independent-entry assumptions. Each new row links
to its original premise, such as a valid frame, a known caller argument, a
preserved initialized peripheral slot, or an admitted list count.
[Broad Thumb analysis](THUMB_STORE_PROVENANCE_REVIEW.md) · [Dispatcher](DISPATCHER_STORE_CONTEXT_REVIEW.md) · [Control and ADC](CONTROL_STORE_CONTEXT_REVIEW.md) · [Peripherals](PERIPHERAL_STORE_CONTEXT_REVIEW.md) · [Buffers](BUFFER_STORE_CONTEXT_REVIEW.md) · [ARM and copied Thumb](ARM_TEMPLATE_STORE_REVIEW.md)

## Capture percent and queue state

For the capture-percent word at `0x2005F0`, the recorded contexts identify
two overlapping store sites:

| Site | Effect under the recorded context |
| --- | --- |
| `0x853C` | The startup descriptor at `0x96C4` copies 2,208 bytes into SRAM starting at `0x200000`, including a zero word from image `0x9CD8`. |
| `0x5B22` | The known CAN capture producer replaces the word on its reviewed parser path. |

This adds the initial value to the capture account. The store at `0x7D6C`
has a prior footprint for resolved in-table AIDs and an intact admitted
payload/frame. That footprint lies outside the percent word and queue counts.
The general staging cursor contract, alternate entries and remap, live
stack/interrupt state, mutable pointers, and DMA still limit any claim about
all possible writers. [Startup copy](BUFFER_STORE_CONTEXT_REVIEW.md) · [Capture producer](CAPTURE_PERCENT_CONTROL_REVIEW.md) · [Staging footprint](GENERIC_WRITER_FOOTPRINT_REVIEW.md#resolved-payload-data-footprint)

For each outgoing queue count at `0x2007D2`, `0x2007DB`, and `0x2007E0`,
the same address query identifies the startup copy and the reader's
`0x7E56` count write under ordinary scoped calls. Startup seeds these bytes
to zero. For a valid list and frame, the reader's deferred count cannot exceed
its captured count. Other aliases and count producers still need evidence
before treating that as a whole-firmware invariant.
[Buffer contracts](BUFFER_STORE_CONTEXT_REVIEW.md) · [Queue state review](QUEUE_STATE_OWNER_REVIEW.md)

## Reproduce and inspect

Use these commands with the committed evidence. The four linked reviews have
commands for rebuilding their individual contracts from the original image.
The address query accepts SAM7S64 SRAM and the AIC register window. The
optional output file retains the evidence path for every store site.

```sh
python audit/tools/audit_store_context_coverage.py --json
python audit/tools/audit_store_context_coverage.py --address 0x2007db --width 1 --json
python audit/tools/audit_store_context_coverage.py --address 0xfffff0b8 --json
python audit/tools/audit_store_context_coverage.py --output store_context_coverage.checked.json
```
