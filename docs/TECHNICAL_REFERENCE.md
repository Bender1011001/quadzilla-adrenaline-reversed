# Technical reference

Facts about the Adrenaline update package, firmware image, USB/X2com protocol and parameter system. Each section
says where the fact comes from. For conclusions see [SECURITY_ASSESSMENT.md](SECURITY_ASSESSMENT.md).

The [capture parser account](CAPTURE_PARSER_REVIEW.md) maps the nine RXB1 raw-header comparisons, RXB0/RXB1 field offsets and precise scalar arithmetic. It records ignored DLC, an eight-bit narrowing boundary and retained destinations. Signal units, downstream impact and live DMA ordering remain unresolved.

The [control selector contract](CONTROL_SELECTOR_REVIEW.md) separates the returned arithmetic byte from the AID 9 response at `0x200BC4`. It establishes readiness gating, byte wrap, conditional signed division and a high-bit marker, with original-reader evidence for response encoding. Full staging-to-working validation and physical control meaning remain open.

## Hardware

| | |
|---|---|
| Model | Adrenaline `DADR9802`, firmware V2.8.4HF (`FirmwareUpdate.opt`) |
| MCU | ARM7TDMI, SAM7S-class (every peripheral reference in the image maps to the SAM7S address layout, see [FIRMWARE_AUDIT.md](FIRMWARE_AUDIT.md)) |
| Image | 32,000 bytes at `0x4000`-`0xBCFF`, SHA-256 `1ae519ba6194e8f7bdaaa94333a83a9e6fda3b0563f87f7d48383b37288c1780` |
| USB | CDC ACM, VID `0x1A18` PID `0x0002`, 921600 baud 8N1 |
| Phone link | Bluetooth Classic RFCOMM (not BLE), carrying X2com frames |
| Pump output | Static chain reaches AT91 TC0_RC; electrical bus topology is not established by this image alone |
| SPI peer protocol | Initialized commands match an MCP2515-compatible CAN controller; physical part and wiring unverified. See [command audit](SPI_CAN_CONTROLLER_REVIEW.md). |

## Update package (`.qz`)

Keyed XOR chain over an Intel HEX file: `E[i] = P[i] ^ K[i % 8] ^ E[i-1]`. The key derives from an 8-byte password via a
256-entry table (AES `Te0`). The plaintext is 2,000 type-`00` records, 0 checksum errors, no EOF record, no signature.
Details and reproduction: [SECURITY_ASSESSMENT.md F1/F2](SECURITY_ASSESSMENT.md), `tools/firmware_crypto.py`.

## Memory map (application image)

```
0x4000-0x401B  seven ARM branch-vector words; 0x401C is MOV R9,R0
0x4044        reset-vector target; ARM startup and Thumb transition nearby
0x4100-0xA91B  application code, literal pools, data and ARM/Thumb interworking
0xA91C-0xAD17  AID pointer table 1
0xAD18-0xB113  AID pointer table 2
0xB114-0xB1B7  executable helpers and literal data
0xB1B8-0xBCFF  erased (0xFF), 2,888 bytes
```

Source: IDA Pro and Ghidra audit of the decrypted image. Earlier notes claimed a 48 KB part with ~19 KB free, build-date and
device-ID strings at `0xFD00`/`0xFE00`, and a second table at `0xAE80`; none of that holds for this image.

Each AID table has 255 slots (0..254). The resolvers also accept AID 255 and
read into the next region. See the [boundary review](AID_TABLE_BOUNDARY_REVIEW.md)
for the complete pointer map and original-helper emulator evidence; this is not
evidence that every in-range slot is supported or that a hardware fault occurred.

## Functions

The two-tool audit established a 145-entry baseline. All 145 now have reviewed
roles, with 12 additional source starts documented separately. The table below
collects selected roles. `trace` denotes a static instruction trace and
`chain` denotes part of the static output path described below. See the
[current coverage ledger](FULL_ANALYSIS_PROGRESS.md) for remaining work.

| Entry | Role | Assurance |
|---|---|---|
| `0x4818` | [AID-153 delay/input state machine](INPUT_GATE_STATE_REVIEW.md) feeding the fresh accumulator flag and active byte | original-byte state sweep |
| `0x499C` | backdown-percentage threshold walk used to update AID 13 | chain |
| `0x4A94` | applied-stretch percentage arithmetic using the AID 85 working copy | chain |
| `0x4B38` | [capture scalar and curve dispatch](CAPTURE_SCALAR_REVIEW.md), including a conditional `0x2005E8` to `0x200604` telemetry copy and [bounded direct-caller 20×20 lookup](CAPTURE_TABLE_BOUNDS_REVIEW.md) | bounded code/table review |
| `0x4D38` | [five-knot scalar arithmetic](SCALAR_TELEMETRY_REVIEW.md) with signed table and capture-state paths, feeding `0x200604` telemetry | 32-bit model and 10,312 original-byte cases; writer reachability open |
| `0x50F0` | main control loop that applies the AID 13 derate and drives the TC0 path | chain |
| `0x59E8` | incoming-capture unpacker and writer for the `0x2005C4` SRAM structure | trace |
| `0x5F34` | writer of SRAM byte `0x200BE7`; live AID meaning remains unproven | trace |
| `0x601C` | AID ingest and validation dispatcher, including the AID 85 clamp/echo | trace |
| `0x6FA0` | AT91 timer-channel write helper used for the TC0_RC output | chain |
| `0x7BF8` | AID payload-width selector using the 75/150/185/220 brackets | trace |
| `0x7C1C` | AID-to-SRAM resolver for pointer table 1 | trace |
| `0x7C68` | AID-to-SRAM resolver for pointer table 2 | trace |
| `0x7D80` | Bounded table-2 response reader that rewrites deferred AIDs into the request list | trace and bounded execution |
| `0x7F58` | Outgoing AID-list filter retaining entries absent from a capped comparison list | trace and bounded execution |
| `0x7FD8` | Outgoing-list copy helper that caps nonzero requests at 14 bytes | trace and bounded execution |

Earlier first-pass labels (for example "fueling calculator" for `0x4D38`, "analog sensor processor" for `0x59E8`, "CAN handler" for `0x6C94`) are **not**
carried forward; the audit replaced or did not confirm them.

Seven additional roles (`0x76CC`, `0x7B60`, `0x7CC4`, `0x7E64`, `0x7EB4`,
`0x7EFC`, `0x8038`) and their instruction anchors are documented in the
[offline write-path review](OFFLINE_WRITE_PATH_REVIEW.md). Together these make
the earlier 21-role catalog.

Fifteen USART0, buffer, flag and header/CRC roles are detailed in the
[USART0 review](USART0_BUFFER_REVIEW.md), yielding 36 roles in that baseline.
The separate [entry adjudications](../audit/data/entry_adjudications.json) extend
the known source-entry minimum to 157 after the [software floating point review](SOFT_FLOAT_REVIEW.md); they are not counted twice for RAM aliases.

The [integer execution review](INTEGER_ARITHMETIC_REVIEW.md) adds six baseline
runtime roles and establishes the helpers' R0-remainder/R1-quotient convention.
That pass brought baseline semantic coverage to 42. The
[control helper review](CONTROL_HELPER_REVIEW.md) adds eight entries, bringing
that total to 50. The [software floating point review](SOFT_FLOAT_REVIEW.md)
adds 34 baseline roles, bringing the current total to 84 with 61 pending.
Unreviewed paths and exceptional-value behavior remain under review.
The [configured ratio scorer review](DRIVETRAIN_SCORE_REVIEW.md) adds one
baseline role, bringing the total to 85 with 60 pending. Its upstream input
units and live effect require further review.
The [PIOA and interrupt setup review](PIO_INTERRUPT_REVIEW.md) adds four
baseline roles, bringing the total to 89 with 56 pending. It traces source-2
vector setup, a conditional timer trigger callback, and AIC mask helpers.
The [timer setup review](TIMER_SETUP_REVIEW.md) adds three baseline roles,
bringing the total to 92 with 53 pending. It traces the three-channel setup
and two short callbacks; the third callback is reviewed separately below.
The [SPI setup review](SPI_SETUP_REVIEW.md) adds the setup coordinator and
source-5 no-op callback, bringing the total to 94 with 51 pending.
The [TC2 flag helper review](TC2_FLAG_HELPER_REVIEW.md) adds two SRAM flag
transition helpers, bringing the total to 96 with 49 pending.
The [TC2 callback review](TC2_CALLBACK_REVIEW.md) adds the vector entry,
bringing the total to 97 with 48 pending. Its counter thresholds do not by
themselves specify a real-time interval.
The [SPI/PDC primitive review](SPI_TRANSFER_REVIEW.md) adds six roles,
bringing the total to 103 with 42 pending. It records conditional register
programming and readiness checks; live transfer completion remains untested.
The [SPI output state review](SPI_STATE_MACHINE_REVIEW.md) adds one role,
bringing the total to 104 with 41 pending. It records four dispatched states,
nine-byte payload packing and conditions where state progress ignores a helper result.
The [SPI initialization review](SPI_INITIALIZATION_REVIEW.md) adds one role,
bringing the total to 105 with 40 pending. The shared timeout flag leads to
a keyed reset-controller request in the reproduced timeout path.
The [capture helper review](CAPTURE_HELPER_REVIEW.md) adds three roles,
bringing the total to 108 with 37 pending. It establishes seven indexed
request records and a bytewise comparator without assigning external command meanings.

The [SPI/CAN command audit](SPI_CAN_CONTROLLER_REVIEW.md) adds a source-bound
MCP2515-compatible register interpretation. The initialized receive templates
read RXB0 data and RXB1 identifier/data layouts; the output template loads
TXB2 data with explicit standard-ID `0x100`, DLC 8 setup. Request records
decode as extended-ID `0x0CEA00F8`, DLC 3 frames. These are firmware-intent
decodes rather than observed bus transactions or physical chip identification.

### The static pulse-stretch chain

The reviewed firmware path takes a maximum-stretch setting through the
control calculation and conditionally writes an AT91 timer compare register.

```
AID 85 -> staging at 0x200B30 -> 0x601C clamp -> working value at 0x200590
       -> 0x4A94 stretch -> backdown and output gates -> 0x6FA0 -> TC0_RC
```

`0x200604` is a telemetry word (a scaled copy surfaced as AID 149), **not** the timer operand. This is a structural trace of the image; it has not been
measured on a bench or with the engine running. Converting the timer value to microseconds needs a measured clock.
The [backdown and stretch review](BACKDOWN_STRETCH_REVIEW.md) traces the
automatic AID 13 response writer to two clamped 0..80 candidates and records
the guarded integer divisions in `0x4A94`; it does not establish all live
sensor ranges or downstream pulse timing.
The [main control structure review](MAIN_CONTROL_STRUCTURE_REVIEW.md) resolves
the direct stretch-to-TC0 RC path: an optional scalar clamp depends on two
separate conditions, and `0x6FA0` writes RC only when TC0 `CLKSTA` is clear.
Its synthetic high-bit table case is a conditional path, with upstream
table-writer reachability still unproven.

Known SRAM locations include the capture structure at `0x2005C4`, its
corrected wheel-speed byte at `0x2005D7`, the CAN timing-source word at
`0x200604`, and the boost-curve AIDs 113–136 at `0x200B3B`–`0x200B69`.
The timing-source word can take a calculated value or a captured replacement.
The physical routing from TC0 to the pump wire remains open.
[Truck signal trace](CAPTURE_SIGNAL_FLOW_REVIEW.md) · [Vehicle interfaces](VEHICLE_INTEGRATION.md)

### Disassembly caveat

The firmware mixes ARM startup, Thumb application code, ARM interworking bodies and literal pools. A single ISA split at byte 256 is an approximation, not a complete map. Ghidra's
auto-analysis marked about 96 % of it as data. The working approach: clear all code units, set Thumb mode, then disassemble each
known entry with an address range capped at the next entry to stop cascading (`ghidra/scripts/ghidra_nuclear.py`).
The two-tool audit then replaced hand-seeded entry lists with reconciled ones.

## X2com protocol

Frames on the phone link (and the same framing family over USB): `[type:4 | last_pos:4] + AID list/values + CRC-8`.
Source: decompile of `libx2com-jni.so` (x86_64, 62 functions). CRC-8/SAE-J1850, implemented in `tools/x2com_crc.py`.

| Type | Name | Direction | Meaning |
|---|---|---|---|
| 0 | CWA | app to tuner | write AIDs, wait for ACK |
| 1 | CMD | app to tuner | write AIDs, no ACK |
| 2 | ACK | tuner to app | acknowledgement |
| 3 | NOTIFY | tuner to app | unsolicited data (live gauges) |
| 4 | REQ | app to tuner | read AIDs, triggers RESP |
| 5 | RESP | tuner to app | values |

The MCU walker processes up to **14 payload bytes** per frame. A read list can fit 14 one-byte AIDs; a value-bearing frame fits fewer because each AID also carries value bytes. ACK/RESP state handling is visible statically. See [the write-path review](OFFLINE_WRITE_PATH_REVIEW.md). Value width is fixed by
AID range:

| AID range | Width |
|---|---|
| 0-74 | 1 byte |
| 75-149 | 2 bytes |
| 150-184 | 3 bytes |
| 185-219 | 4 bytes |
| 220+ | variable |

## USB update protocol

Recovered from the updater (`Quadzilla.dll`, `X2Updater.exe`); 11 opcodes. The lab copy of the DLL used for the original
decompile is damaged, so the table was not re-verified in the latest revision.

| Opcode | Name | Data |
|---|---|---|
| `0x00` | LINK_CHECK | reply `0x01` |
| `0x02` | DISCONNECT | |
| `0x03` | BOOTLOAD_MODE | mode |
| `0x04` | MODULE_INFO | reply 25 bytes |
| `0x06` | KEY_TRANSFER | 8-byte key |
| `0x07` | DATA_TRANSFER | length + 61 bytes |
| `0x0B` | XFER_COMPLETE | |
| `0x0D` | SN_PROGRAM | 8-byte serial |
| `0x0E` | FEATURE_CODE | op + 8-byte code |
| `0x10` | ABORT | |
| `0x11` | FEATURE_READ | reply count + data |

Flash sequence: LINK_CHECK, MODULE_INFO, BOOTLOAD_MODE, KEY_TRANSFER, DATA_TRANSFER (repeated), XFER_COMPLETE, DISCONNECT.
`tools/quadzilla_tool.py` implements only LINK_CHECK, MODULE_INFO, FEATURE_READ and DISCONNECT.

The [validation switch map](AID_DISPATCH_SELECTOR_UPDATES.md) records all 256 byte-AID destinations, staging/response pointers and profile names. AID 9 masks/caps a staged selector after readiness and raw-equality gates; AID 15 clamps count to 5–14 and derives quotient/remainder mapping bytes. These paths have original-byte evidence; 55 other non-default handler accounts remain pending this review.

The [compound AID contracts](COMPOUND_AID_UPDATE_REVIEW.md) map staging, working fields, masks, accumulator resets and conditional derived values for AIDs 10, 64, 80–82, 146 and 150–154. AID 154 always continues into AID 146 processing; its trailing 16-bit field is compared against and stored into a working byte. Response-pointer population remains distinct from these update paths.

All 57 selected local handlers now have [bounded accounts](REMAINING_AID_UPDATE_REVIEW.md). The remaining-handler artifact maps 42 scalar/curve contracts with explicit source, store, echo and transport widths; AID 24 invokes the reviewed initializer only for byte `55`, and AID 226 writes the CAN-scaling coefficient after its finite numeric guard. Four alternate entries share the parent dispatcher frame. Read/write transport and global consumer analysis remain separate.

## AIDs

117 unique AIDs are declared across the 14 vendor profiles in `vehicles/` (`python tools/diff_profiles.py`). AIDs 145 and 181
(AVG MPG reset / Average MPG) appear only in the vendor's internal "Quadzilla Only" (QZTEST) profile. 110 AID numbers in 0-226
appear in no profile. Catalogue: [AID_REFERENCE.md](AID_REFERENCE.md).
