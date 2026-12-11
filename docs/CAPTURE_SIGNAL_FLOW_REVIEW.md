# Truck signals through CAN, control and iQuad

The V2.8.4HF image takes vehicle speed, pedal position and RPM from three
different capture fields. The speed byte both drives the iQuad gauge and
feeds the drivetrain ratio calculation. Two conditional control paths use
the previous gauge value earlier in the same call. This review uses the exact
32,000-byte application image identified in the
[coverage ledger](FULL_ANALYSIS_PROGRESS.md). The [truck integration notes](VEHICLE_INTEGRATION.md)
cover the wiring and installed behavior still to verify.

## What comes in

The seven request records at `0x9FF0..0xA02F` use J1939 Request PGN
`0xEA00`, with destination address 0 and source address `0xF8`. Each requested
PGN has a corresponding full receive-header comparison for source address 0
in the RXB1 parser. An exact identifier comparison includes priority and
source address as well as PGN. The table describes comparisons in the image
and uses **D0** for the first data byte. Multibyte input words are little-endian.
[SAE J1939/21 data link layer](https://saemobilus.sae.org/standards/j193921_199407-data-link-layer)

| Requested PGN | Data the firmware uses | Where it goes |
| --- | --- | --- |
| `F003` electronic engine controller 2 | D1 is pedal position (SPN 91). `0x5B22` stores `min(floor(4 × D1 / 10), 100)` as a word at `0x2005F0`. D2 aligns with engine percent load at current speed (SPN 92). `0x5B26` copies it to `0x2005DA`. | AID 5 **Throttle Position** and the control table's pedal-based index use the pedal word. The copied load byte has no confirmed reader in the reviewed paths. AID 7 **Engine Load** instead uses the normalized RXB0 capture or its computed replacement. [FMS EEC2 table](https://www.fms-standard.com/down_load/fms%20document_v_05_vers.24.11.2023.pdf#page=44) |
| `FEF1` cruise control/vehicle speed | Wheel-based vehicle speed (SPN 84) occupies D1–D2 at 1/256 km/h per bit. The parser reads D2 at `0x5B3A`, takes `floor(62 × D2 / 100)`, multiplies in binary32 by the tire-circumference setting, divides in binary64 by 95.7, then truncates to the stored byte at `0x5B64`. | AID 8 **Vehicle Speed** in mph (profile units) uses `0x2005D7` through `0x5594`. Fractional km/h and part of the mph precision are lost before circumference correction. [PCS CCVS table](https://pcswebsite.s3.amazonaws.com/resources/PCS%20J1939%20Messages%20v2_1.pdf#page=6) |
| `FEEE` engine temperature 1 | D0 aligns with coolant temperature (SPN 110). `0x5B86` stores `floor(9 × D0 / 5) − 40` at `0x2005F4`. | AID 84 **Coolant** stores the low 16 bits of that word plus 40. The profile subtracts 40 for °F. A reinitialization branch also writes the source word at `0x78E0`. [DynaGen signal table](https://www.cattron.com/wp-content/uploads/dynagen-tough-series-j1939-reference-manual-en.pdf#page=23) |
| `FEEF` engine fluid level/pressure 1 | D3 aligns with oil pressure (SPN 100), 4 kPa per bit. `0x5BCC` writes `floor(58 × D3 / 100)` to `0x2005D8`. | AID 6 **Oil Pressure** in PSI uses this byte directly or after the 32-word filter selected by `0x200AFE == 1`. [DynaGen signal table](https://www.cattron.com/wp-content/uploads/dynagen-tough-series-j1939-reference-manual-en.pdf#page=23) |
| `FEF7` vehicle electrical power 1 | D6–D7 align with the switched/key input potential (SPN 158, 0.05 V per bit). `0x5BAC` stores the word divided by two and truncated at `0x2005F8`. The distinct battery potential field (SPN 168) occupies D4–D5. | AID 12 **ECM Voltage** caps the source at 255, so the V2 Dodge profile displays up to 25.5 V. [DEIF switched voltage](https://deif-cdn-umbraco.azureedge.net/media/3qfettn5/option-h5-h7-h12-and-h13-mtu-mdec-adec-j1939-canbus-engine-interface-4189340674-uk.pdf?v=9#page=19) · [DynaGen battery voltage](https://www.cattron.com/wp-content/uploads/dynagen-tough-series-j1939-reference-manual-en.pdf#page=23) |
| `FEF5` ambient conditions | `0x5C0E` writes 99 to `0x2005DC` by shifting the identifier header byte `0xC7` right once. | The matched path reads the header for this calculation. A consumer and a path from this PGN's ambient-temperature data remain unconfirmed. |
| `FEF6` inlet/exhaust conditions 1 | D1 aligns with boost pressure (SPN 102). `0x5C40` publishes a scaled byte to `0x2005DB`. D2 aligns with intake manifold temperature (SPN 105). `0x5C4E` stores the low byte of `floor(9 × D2 / 5)` at `0x2005D9`. | AID 1 **Boost Pressure** includes an ADC-derived contribution. AID 4 **Intake Air Temperature** copies `0x2005D9` and the profile subtracts 40 for °F. Both capture calculations can wrap at the byte boundary. [DEIF inlet/exhaust table](https://deif-cdn-umbraco.azureedge.net/media/3qfettn5/option-h5-h7-h12-and-h13-mtu-mdec-adec-j1939-canbus-engine-interface-4189340674-uk.pdf?v=9#page=19) |

Two other RXB1 paths have no matching record in that request table. A
two-byte comparison matches the header prefix for standard ID `0x112`.
It scales D6–D7 as `floor(1125 × W / 10000) − 460` into `0x2005FC`.
AID 3 **Fuel Temp** adds 40, floors a signed-negative result at zero, then
keeps the low byte. The physical encoding and sending controller for that
prefix remain open. The extended comparison `0x1A5AA5A5` can set latch
`0x2005DD`. The main dispatcher calls `0x74C4` to test this latch together
with `0x200791`, a byte sampled from the PA17 startup pin. The result can
change the main state or cycle path. The role of that message and pin level
on a vehicle remains open. [Capture parser](CAPTURE_PARSER_REVIEW.md) · [Latch reader](FINAL_BASELINE_ENTRIES_REVIEW.md) · [PIO setup](PIO_INTERRUPT_REVIEW.md#direct-setup-sequence-at-0x74e8)

RXB0 has a different path. Initialization configures standard filters
`0x7FF` and `0x100`, with rollover disabled. The parser receives only
the data bytes and saves D0–D1 in `0x2005E4`, D4–D5 in `0x2005E8`, and
D6–D7 divided by four in `0x2005EC`. The last word supplies AID 78 **RPM**.
The received identifier is unavailable at these stores, so the RPM path
cannot be attributed to one filter or to J1939 SPN 190 from this evidence.
[Controller configuration](SPI_CAN_CONTROLLER_REVIEW.md) · [Capture parser](CAPTURE_PARSER_REVIEW.md)

## Two captured values with no identified consumer

The F003 engine-load byte copied to `0x2005DA` and the FEF5 header-derived
byte at `0x2005DC` have no exact staging or response pointer in the two
in-image AID tables. A source-bound pass over 1,038 Thumb data reads finds
no fixed or finite address-set read of either byte. As a comparison, the
same pass finds the direct consumers of both adjacent bytes. Main control
reads `0x2005D9` at `0x55A2` for the intake-temperature response and reads
`0x2005DB` at `0x517A` for its boost calculation.

The pass also scans 780 accepted ARM and Thumb PC-relative word loads.
None loads either address directly. Under the existing store contexts,
each byte has its parser store and the startup copy as overlapping writer
sites. The 150 unresolved Thumb data reads, possible alternate ARM pointer
reads and DMA consumers remain open.
[Read and writer inventory](../audit/data/capture_field_readers.json) · [Writer scope](STORE_CONTEXT_COVERAGE.md)

```sh
python audit/tools/audit_capture_field_readers.py firmware_v2.8.4HF.bin --output audit/data/capture_field_readers.json --json
```

## What the control loop uses

- `0x5594` publishes current speed to AID 8's `0x200BC3`. Later in that
  call `0x55AC` passes the RPM word and current speed to the ratio scorer.
  The scorer's selected code feeds AID 32 **Current Gear**. Its score byte
  feeds AID 40 **Transmission Slip**. The stateful threshold helper at
  `0x4698` uses that score to produce AID 39 **Torque Converter Lock**.
  For a score below six it returns either the score or 1, depending on a
  retained state byte. It returns zero for higher scores. These gauges
  report firmware calculations from the configured ratios, RPM and speed.
  A direct slip or lock sensor has no established path to these responses.
  [Ratio scorer](DRIVETRAIN_SCORE_REVIEW.md) · [Threshold helper](CONTROL_HELPER_REVIEW.md#three-byte-threshold-state-at-0x4698)
- Earlier reads at `0x529C` and `0x549C` use `0x200BC3` **before**
  `0x5594` refreshes it. The first compares against 31 in a gated branch.
  The second supplies a numerator in the response calculation. Other paths
  read the current capture byte `0x2005D7` directly, including a zero test
  at `0x4838` and a threshold of 51 at `0x4ED6`.
  [Control helper](CONTROL_HELPER_REVIEW.md) · [Response arithmetic](CONTROL_RESPONSE_ARITHMETIC_REVIEW.md#retained-response-dependencies-across-control-calls)
- The boost calculation doubles D1, narrows to eight bits, divides by
  seven, then can subtract 13 with a floor at zero. Before the optional
  subtraction, the result drops from 36 to zero when D1 goes from 127 to
  128. Main control adds the filtered ADC contribution `0x2008A4` at
  `0x519E`, and AID 1 takes the low byte of the resulting word. The ADC's
  pin routing and the installed range over which the discontinuity can
  appear remain unmeasured. [Original capture sweep](../audit/data/capture_parser_emulation.json) · [Control scalar](CONTROL_SCALAR_INTEGRATION_REVIEW.md)

## What goes back toward the truck

The cycle services CAN capture at `0x76D8`, runs main control at `0x76E0`,
then calls the CAN output routine at `0x76EA`. The output code fills a
configured eight-byte TXB2 record with standard ID `0x100`. In the reviewed
state-2 branch, D0–D1 take the low 16 bits of calculated word `0x200600`,
and D4–D5 are packed from `0x200604`. D2–D3 and D6–D7 come from the same
positions in the RXB0 data buffer. The iQuad AIDs 148 **CanBus Fuel** and
149 **Timing** have a separate source selector between computed words and
raw RXB0 words. AID 149 includes the firmware's fixed-point conversion and
the profile's degree scaling. The role of the receiving truck controller
and the physical units of the outgoing vehicle fields remain open.
[Cycle order](CYCLE_QUEUE_SELECTION_REVIEW.md#cycle-structure) · [SPI output states](SPI_STATE_MACHINE_REVIEW.md) · [Response arithmetic](CONTROL_RESPONSE_ARITHMETIC_REVIEW.md)

The ordering of the timing-word stores matters. In main control, `0x525E`
calls `0x4D38` and `0x5278` saves the bounded result to `0x200604`.
Later, `0x52D2` calls `0x4B38`. Its latch-zero path can replace the same
word at `0x4CC2` with RXB0 word `0x2005E8`, including when the separate
curve-slot scaling branch is bypassed. The computed path is bounded to 1,024–3,840 in the reviewed contexts.
The copy can replace it with any unsigned 16-bit RXB0 value, including
values below the computed floor. A separate conditional TC0 compare
write is part of the pulse-stretch path. Three original-byte cases verify
the store order and final timing word under controlled warmup and curve
states. [Capture scalar](CAPTURE_SCALAR_REVIEW.md) · [Timing writer cases](../audit/data/capture_signal_readback.json) · [Range evidence](SPI_STATE_MACHINE_REVIEW.md#bounds-from-the-timing-writers) · [TC0 path](MAIN_CONTROL_STRUCTURE_REVIEW.md#derate-clamp-and-timer-write-slice)

The MCP2515 configuration enables TX2RTS request mode and the transmit-buffer
interrupt. The transmit routine lowers PA9 when it sees the shared SPI
receive-end flag, which can still reflect an earlier capture. That agrees
with a possible PA9-to-TX2RTS path, since
the MCP2515 requests transmission on a falling edge in that mode. Board
continuity, actual transmission and any interrupt-pin routing are open.
[MCP2515 datasheet, section 3.3](https://ww1.microchip.com/downloads/en/DeviceDoc/MCP2515-Family-Data-Sheet-DS20001801K.pdf#page=19) · [Shared SPI status](SPI_STATUS_OWNERSHIP_REVIEW.md)

## Reproduce the evidence

```text
python audit/tools/audit_capture_signal_flow.py firmware_v2.8.4HF.bin --output audit/data/capture_signal_flow.json --json
python audit/tools/emulate_capture_signal_readback.py firmware_v2.8.4HF.bin --output audit/data/capture_signal_readback.json --json
```

The [static artifact](../audit/data/capture_signal_flow.json) records all
seven requests, nine RXB1 comparisons, three RXB0 stores and 12 AID links
with instruction sites and table addresses. The
[24 original-byte cases](../audit/data/capture_signal_readback.json) use
Unicorn 2.1.4. They supply completed buffers to the original parser, copy its
observed values into an initialized control instance, and run the original
control and AID readback code. They compare AIDs 5, 8 and 78 and the ratio
scorer arguments. Across those cases the original code reaches both early
speed readers with the retained value. These runs establish controlled
software behavior. They do not model transport delivery, interrupt ordering,
the installed signal range, or the effect on a truck.

The relevant bounded Thumb regions were decoded again in Binary Ninja.
The byte-verified IDA export agrees on 123 instruction extents, with three
four-byte immediate constructions printed by IDA as combined listings.
The raw halfwords and the fresh decode agree on the two instructions in
each pair. The [main control decode](../audit/data/main_control_binaryninja.json),
[capture scalar decode](../audit/data/capture_scalar_binaryninja.json) and
[output decode](../audit/data/spi_state_machine_binaryninja.json) record the
instruction evidence.
