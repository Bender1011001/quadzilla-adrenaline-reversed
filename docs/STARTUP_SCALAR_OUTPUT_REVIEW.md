# Startup table changes can reach staged CAN timing bytes

In an offline replay of V2.8.4HF, the startup vector comparison determines
whether the scalar lookup table retains its initialized bytes. With the
same subsequent settings and captured inputs, the two branches can produce
different timing words and different bytes for the CAN controller's transmit
buffer. The replay stops at firmware state, SPI descriptors and register
commands. The installed page-zero contents, physical transmission and pump
or ECM response remain unverified.

## What the firmware runs

The exact 32,000-byte image has SHA-256
`1ae519ba6194e8f7bdaaa94333a83a9e6fda3b0563f87f7d48383b37288c1780`.
Each of the four cases runs the original descriptor initializer at
`0x4114`, the post-descriptor reset continuation at `0x77B8` and
34 state-1 dispatcher iterations. The paired cases see either a synthetic
page-zero image prefix or that prefix with word 1 adjusted to satisfy the
vector compare. The different branch makes 37 word writes into the first
128 bytes of the scalar table during startup. Both cases preserve the
resulting table through the last sampled iteration.
[First-cycle evidence](STARTUP_TABLE_LIFETIME_REVIEW.md) · [Four-case trace](../audit/data/startup_scalar_output.json)

The harness supplies the startup-ready event and scripted PIO and SPI
status. It supplies completed receive records only after the original code
arms a matching SPI buffer and count. The original code then parses its
buffers. The input sequence supplies coolant, RPM/base timing, speed, pedal
and boost records. The USART update is a complete, valid command in the
ordinary receive buffer. Its raw values are 11 for AID 15, 5 for AID 9, 50
for AID 59, and 100 for AID 60. The firmware accepts the command, maps the
power level to scalar selector 50 and uses the captured coolant value to
set the warmup edge flag. Two comparison runs feed the same CAN inputs and
skip the USART update.
[Setting admission](AID_DISPATCH_SELECTOR_UPDATES.md) · [Warmup edge](WARMUP_CONTROL_REVIEW.md) · [Capture fields](CAPTURE_SIGNAL_FLOW_REVIEW.md)

The first scalar call in all four runs skips the table. Each update case
then reads a signed byte at `0x4E82` on 32 of its 34 cycles. Neither no-update
comparison reads the table or stages TXB2. Their timing-word sequences
agree throughout. The paired update cases select the same cells and apply
the same settings. Coolant, boost and pedal values reach the scalar gates
through the original handlers and control path. No internal lookup index,
latch or timing word is assigned by the harness.

## What changes and what the app can show

| Capture in the replay | Table cell | Equal branch byte / timing word | Different branch byte / timing word |
|---|---|---:|---:|
| 96% pedal, row 0 | `0x200012` | 95 / 1477 | 0 / 2085 |
| 100% pedal, row 0 | `0x200013` | 100 / 1445 | -22 / 1445 |
| 0% pedal, row 1 | `0x200014` | 0 / 2085 | 52 / 1753 |
| 6% pedal, row 1 | `0x200015` | 0 / 2085 | 16 / 1983 |

The words are raw `0x200604` values. At 100% pedal, the unsigned
subtraction ceiling is 640 for both 100 and -22. The two changes can
cancel at that comparison even when the bytes differ. At 6% pedal,
AID 149's response buffer still holds 1171 in both runs because the
response builder selects the captured timing word. Later it selects
the computed path when the firmware clears the source-selection byte.
[Scalar arithmetic](SCALAR_TELEMETRY_REVIEW.md) · [AID 149 scaling](CONTROL_RESPONSE_ARITHMETIC_REVIEW.md#source-selection-and-integer-derived-state)

With the later RXB0 completion and pin schedule, the original output
routine builds the nine-byte SPI command for TXB2. It stages an eight-byte
CAN data record under configured standard ID `0x100`. Both runs program
the original transmit descriptor and reach the PA9 clear command in the
next iteration. In the transmitted-data staging buffer, only D4 and D5
differ. The later AID 149 value is sampled before any iQuad conversion.

| Trace point | Equal comparison | Different comparison |
|---|---:|---:|
| Raw timing word when TXB2 is staged | 2085 | 1983 |
| D4 and D5 in the staged CAN record | `25 08` | `BF 07` |
| AID 149 response buffer when TXB2 is staged | 1628 | 1549 |

The SPI harness supplies ENDTX at scheduled readiness samples, with ENDRX
following its receive-counter and completion fixtures. It does not model
the SPI serializer, CAN bus delivery, elapsed time, interrupts, measured
degrees of timing or actual truck behavior. The equal and different vector
cases bracket an unknown page-zero condition. They do not establish which
branch a V2.2 unit takes at startup.
[TXB2 staging and register ownership](SPI_STATUS_OWNERSHIP_REVIEW.md) · [Truck notes](VEHICLE_INTEGRATION.md)

## Reproduce the replay

A fresh Binary Ninja decode agrees with the four previously reviewed spans
that cover the scalar caller, TXB2 packer, cycle order and dispatcher. IDA's
byte-verified export covers all 28 bytes in the scalar caller span. IDA
displays the consecutive halfwords at `0x526C/0x526E` as one constant
construction.

```sh
uv run --with unicorn==2.1.4 python audit/tools/emulate_startup_scalar_output.py firmware_v2.8.4HF.bin --output audit/data/startup_scalar_output.json --json
```
