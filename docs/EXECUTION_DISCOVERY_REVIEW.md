# Direct-transfer and code-address discovery audit

This pass audits execution-entry evidence in the exact V2.8.4HF image,
SHA-256 `1ae519ba6194e8f7bdaaa94333a83a9e6fda3b0563f87f7d48383b37288c1780`.
It covers the 19,000 accepted ARM/Thumb instruction bytes and the 138 source
instruction bytes of the three relocated Thumb helpers. The latter remain
inside the separate 164-byte executable-template ledger category, which also
includes their literals and alignment.

The [source audit](../audit/data/execution_discovery_audit.json) decodes raw
ARMv4T branch encodings at 8,051 accepted instruction starts. All 354 direct
calls and 1,114 direct branches resolve to accepted instruction starts with
the expected ISA. Every direct-call destination is a documented source entry
or a documented runtime alias. Raw targets agree with the byte-verified IDA
export wherever it provides a decoded direct target. The 354 count is call
**sites**, not distinct functions or call-graph edges.

This pass establishes no additional independent source entry. The supported
minimum stays at 157 (145 baseline plus 12 supplemental starts). This is a
bounded discovery result; indirect/computed targets, synthesized addresses,
and complete runtime provenance remain open. Canonical addresses in this
audit cover image coordinates and the known SRAM copy; other physical/remap
aliases are not normalized by the pointer-window scan.

## Relocated call targets

The source template `0xB114..0xB1B8` is copied to `0x200C84..0x200D28`.
The three calls outside image-address code resolve through that mapping:

| Call site | Runtime target | Canonical source | Documented role |
|---|---|---|---|
| `0x6B28` | `0x200C84` | `0xB114` | Flash-ready poll |
| `0x6B36` | `0x200C94` | `0xB124` | Page-write helper |
| `0x77E4` | `0x200CFC` | `0xB18C` | Set-security-bit request |

The scan includes the source bodies' own relative branches and call. Aliases
are not counted as new source functions. Copy and command behavior remain
bounded by the [startup/persistence review](STARTUP_PERSISTENCE_REVIEW.md).

## Shared continuations across IDA ownership boundaries

Four direct branches cross IDA's function ownership without targeting a
documented independent entry. Their targets already have primary instruction
accounts and visited-address evidence in the [numeric runtime review](SOFT_FLOAT_REVIEW.md):

| Branch | Supported disposition |
|---|---|
| `0x86EC → 0x870C` | Unsigned integer-to-binary64 entry joins the conversion body also used by the signed entry. |
| `0x8808 → 0x883C` | Internal continuation of binary64-to-binary32 conversion. |
| `0x9160 → 0x91BC` | Special-value/sign handling inside binary32 multiplication's primary `0x913C..0x92CC` span. |
| `0x927C → 0x929C` | Sign-zero tail inside that multiplication span. |

The artifact retains IDA's source/target ownership and the entry suites that
visited each target. These are supported shared/internal continuations, with
no newly established independent calling contract. IDA ownership is not used
to truncate their executable flow.

## Data windows that resemble code pointers

The audit examines every four-byte window, including unaligned windows, whose
bytes are outside accepted code. It records 48 values whose normalized target
falls inside accepted code bytes. Thirty-one match documented entry addresses
and the reviewed ISA. Their use still depends on the consumer; a matching
number alone does not establish a callback or call.

Two tempting new-entry candidates have explicit numeric uses:

- Word `0x6F6C = 0x4E21` is loaded at `0x6E0E` and compared with a counter
  at `0x6E10`: it is threshold 20,001, despite resembling a Thumb pointer.
- Word `0x75CC = 0x7860` is loaded at `0x754A` and stored to PIO configuration
  address `0xFFFFF470` at `0x754C`. Its consumer is a mask write.

The executable-copy descriptor's destination/source words at `0x96E0` and
`0x96E4` are address metadata, not evidence of function-pointer calls. Seven
other windows conflict with the reviewed target ISA or instruction alignment.
That conflict is evidence against the proposed pointer in the current map;
it does not prove every alternate ISA interpretation impossible.

All six unaligned windows with values compatible with the target ISA now
have identified data consumers. The reviewed paths do not add any execution
entries. Other writers and indirect targets remain within the scope of the
ongoing coverage audit.

| Window source | Apparent value | Observed use |
|---|---|---|
| `0x5676` | `0x42C7` | Overlaps the binary32 fallback and scaling words in the ECO response calculation. |
| `0x96FA` | `0x645F` | Copied to `0x200012`. The scalar path reads four independently addressed, signed table cells. |
| `0x9D7B` | `0x9200` | Copied to `0x200693`. The window crosses the RXB1 interrupt-clear command and the RXB0 `92` template. [SPI template review](SPI_TEMPLATE_PROVENANCE_REVIEW.md) |
| `0x9D87` | `0x9400` | Copied to `0x20069F`. The window crosses a zero gap and the RXB1 `94` template. [SPI template review](SPI_TEMPLATE_PROVENANCE_REVIEW.md) |
| `0x9DB7` | `0x8C00` | Copied to `0x2006CF`. The two warmup bytes and two AID 80 bytes have individual update and startup-mirror paths. [Warmup review](WARMUP_CONTROL_REVIEW.md) |
| `0xB185` | `0x4901` | Crosses two aligned constants in the copied flash page helper used by vector maintenance. |

The [original-byte window replay](../audit/data/code_address_window_consumers.json)
checks the three remaining overlaps from the initial scan:

- At `0x54C0` the response builder loads binary32 `0x42C7FAE1` (about
  99.99) from `0x5674` only on the zero-denominator branch. At `0x54C2`
  both paths load `0x42C80000` (100) from `0x5678`. The original code
  multiplies, converts and caps the sample at 9,999 before appending it
  to the 32-word filter. With the previous filter words zero, the two
  fixtures append 9,999 and 730 and publish 312 and 22, respectively, in
  the two-byte AID 147 ECO response buffer. The display units and
  correspondence to measured fuel economy remain unverified.
  [Response arithmetic](CONTROL_RESPONSE_ARITHMETIC_REVIEW.md) · [AID pointers](../audit/data/aid_table_audit.json)
- Descriptor `0x96C4` copies the bytes at `0x96FA` into four cells of
  the 20 × 20 scalar table. The original `LDRSB` at `0x4E82` reads
  row 0 columns 18 and 19 and row 1 columns 0 and 1 one byte at a time.
  After an equal synthetic page-zero comparison the cells read as
  `95, 100, 0, 0`. After a different comparison against a supplied
  image-prefix page they read as `0, -22, 52, 16`. Three scalar returns
  differ under the same other inputs. The second return is the same
  because the subtraction reaches the same ceiling for both 100 and -22.
  The initial vector contents and the later mode-0 lookup gates are
  separate conditions. [Startup lifetime](STARTUP_TABLE_LIFETIME_REVIEW.md) · [Scalar arithmetic](SCALAR_TELEMETRY_REVIEW.md)
- The helper copied from `0xB114` to `0x200C84` loads `0x00490100`
  and `0x0003FF00` from SRAM `0x200CF4` and `0x200CF8` (image
  `0xB184` and `0xB188`). The first word goes to the flash mode register
  and the second masks the page field before joining the command word.
  In the different-vector replay the copied helper writes
  `0x00490100` to synthetic `0xFFFFFF60` and `0x5A000001` to
  synthetic `0xFFFFFF64`. The equal case issues neither write. The
  harness does not model a flash programming or remap event.
  [Vector scratch and flash-register trace](GLOBAL_STORE_INVENTORY_REVIEW.md#reproduced-scalar-table-writer-outside-the-parameter-handlers)

The replay checks original instructions and scalar load results against
the raw image and a separate arithmetic model. The bounded Binary Ninja
5.2 decode covered 49 starts across the four relevant instruction spans.
The two response spans and the scalar span agree with the byte-verified
IDA exports at all 20 starts. The other 29 starts agree with the reviewed
startup relocation decode.

```sh
python audit/tools/emulate_code_address_windows.py firmware_v2.8.4HF.bin --output audit/data/code_address_window_consumers.json --json
```

## Remaining entry-discovery work

The scan inventories 203 `BX` sites: 140 use LR, three are Thumb `BX PC`
interworking veneers, and 60 use other registers. Those 60 require return-
address, loaded-target or callback provenance; the inventory does not claim
they are all new indirect calls. Other computed PC writes and jump-table
targets also require their specific accounts.

Seven known starts lack an incoming edge or compatible data-pointer window
in this bounded scan. `0x4000` and `0x401C` are architectural vector roots;
`0x8568` and `0x8588` are reached by the recorded Thumb `BX PC` veneers.
The independently callable numeric entries `0x8CFC`, `0x9048`, and `0x94B4`
retain the earlier finding of no established in-image incoming reference.
Absence from this scan does not prove runtime unreachability.

The subsequent [indirect-transfer audit](INDIRECT_TRANSFER_PROVENANCE.md)
classifies the local register sources of the 60 non-LR/non-PC sites and the
six other computed PC writes. Global writer, interrupt and subsystem coverage
remain open, as do the runtime frame and vector assumptions of the indirect
paths.

```sh
python audit/tools/audit_execution_discovery.py firmware_v2.8.4HF.bin --output audit/data/execution_discovery_audit.json
```

No connected hardware, settings or device traffic were used.
