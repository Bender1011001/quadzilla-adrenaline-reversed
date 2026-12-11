# Quadzilla Adrenaline AID reference

An AID is the numeric identifier for a sensor, setting or status value. The
tables below use names, units and ranges from 14 vendor profiles, which together
declare 117 IDs. Firmware support and rules come from the linked code reviews.
Use `python tools/aid_lookup.py 85` to inspect an individual ID.
For each of the 57 non-default update handlers, the lookup includes the
bytes it consumes, working fields, local rule, readback behavior and links
to reviewed downstream uses or remaining questions. `--json` provides the
same fields for scripting.

- **Firmware coverage.** All 256 AID selections are mapped and all 57 non-default update handlers have bounded accounts. The default branch can still have a separate staging or response path. Complete transport and downstream semantics remain open. [Pointer tables](AID_TABLE_BOUNDARY_REVIEW.md) · [Dispatch](AID_DISPATCH_SELECTOR_UPDATES.md) · [Local handlers](REMAINING_AID_UPDATE_REVIEW.md)
- **Tune-file import.** iQuad Android 2.1.0 activates IDs from the selected vehicle’s Custom Tuning list. V2.8.4HF has five reviewed handlers absent from all 14 profiles. [Import review](TUNE_FILE_IMPORT_REVIEW.md)
- **Truck gauges.** The V2 Dodge profile labels AIDs 5, 8 and 78 as Throttle Position, Vehicle Speed and RPM. The original code traces each to a separate CAN field. Gear, slip and converter-lock responses are calculated from the ratio fit. [Truck signal trace](CAPTURE_SIGNAL_FLOW_REVIEW.md)
- **Warmup.** AID 154 updates the limit used by the power-level gate. The ready flag and the cached edge threshold can persist through that update. AID 79 reads the startup mirror of the two warmup bytes. [Warmup control and readback](WARMUP_CONTROL_REVIEW.md)
- **Readback differences.** AID 9 can return a marker byte while the control code uses a separate mapped value. AIDs 110–136 receive two-byte values, but their handlers use the low staged byte and write one readback byte. AID 151 also has a startup mirror mismatch. [AID 9](CONTROL_SELECTOR_REVIEW.md) · [AIDs 110–136](REMAINING_AID_UPDATE_REVIEW.md#twenty-four-curve-slots-and-transport-width-distinction) · [AID 151](INITIAL_STATE_CONFIG_REVIEW.md#confirmed-local-aid-151-response-mismatch)

## AID Data Size Rules (from firmware + libx2com-jni.so)

| AID Range | Byte Width | Firmware Segment | X2com Buffer |
|-----------|-----------|-----------------|--------------|
| 0 – 74 | 1 byte | Segment 1 | one_byte_rx/tx |
| 75 – 149 | 2 bytes | Segment 2 | two_byte_rx/tx |
| 150 – 184 | 3 bytes | Segment 3 | three_byte_rx/tx |
| 185 – 219 | 4 bytes | Segment 4 | four_byte_rx/tx |
| 220+ | variable | — | var_byte_rx/tx |

---

## Segment 1 — Sensors & Status (1-byte, AIDs 0-74)

### Live Sensors
| AID | Name | Unit | Min | Max | Scale | Vehicles |
|-----|------|------|-----|-----|-------|----------|
| 0 | Fuel Pressure | PSI | 0 | 100 | — | Dodge 98-02 |
| 1 | Boost Pressure | PSI | 0 | 57 | — | ALL |
| 3 | Fuel Temp | °F | -40 | 215 | — | Dodge 98-02 |
| 4 | Intake Air Temperature | °F | 0 | 215 | — | ALL |
| 5 | Throttle Position | % | 0 | 100 | — | ALL |
| 6 | Oil Pressure | PSI | 0 | 158 | — | Dodge 98-04 |
| 7 | Engine Load | % | 0 | 100 | — | ALL |
| 8 | Vehicle Speed | MPH | 0 | 130 | — | ALL |
| 12 | ECM Voltage | V | 0 | 18 | — | Dodge/Ford |
| 13 | Backdown Percentage | % | 0 | 100 | — | ALL |
| 29 | Barometer | PSI | 10 | 16.9 | — | Chevy/Dodge 06+/Ford |
| 30 | Commanded EGR | % | 0 | 100 | — | Dodge 07-09/Ford |
| 31 | EGR Error | % | -100 | 100 | — | Dodge 07-09/Ford |
| 33 | Ambient Air Temperature | °F | 0 | 150 | — | Dodge 06-09 |
| 34 | Fuel Level | % | 0 | 100 | — | Dodge 06+/Ford 05+ |
| 38 | Warmups Since DTC Cleared | count | 0 | 255 | — | Dodge 06+/Ford 05+ |
| 40 | Transmission Slip | % | 0 | 100 | — | ALL |
| 41 | Driver Demand Torque | % | 0 | 100 | — | Chevy only |
| 42 | Nominal Friction Torque | % | 0 | 100 | — | Chevy only |

### Status Indicators
| AID | Name | Format | Vehicles |
|-----|------|--------|----------|
| 9 | Power Level | Level# | ALL |
| 32 | Current Gear | Gear# | ALL |
| 39 | Torque Converter Lock | Boolean | ALL |
| 53 | Soot Regeneration | Boolean | Chevy/Dodge 07+ |
| 54 | SOX Regeneration | Boolean | Chevy/Dodge 07+ |

### Tuning Parameters (1-byte)
| AID | Name | Unit | Min | Max | Section | Vehicles |
|-----|------|------|-----|-----|---------|----------|
| 15 | Number of Power Levels | — | 6 | 15 | Tune Parameters | ALL |
| 16 | Timing Limit | DEG | 0 | 15 | Tune Parameters | Dodge 98-02/Ford |
| 17 | Max Load Timing Offset | DEG | 0 | 3 | Timing Parameters | Dodge 98-02/Ford |
| 18 | TPS Pump Maximum | % | 0 | 100 | Pump Tap Parameters | Dodge 98-02 |
| 19 | TPS Pump Minimum | % | 0 | 100 | Pump Tap Parameters | Dodge 98-02 |
| 20 | TPS CAN Maximum | % | 0 | 100 | Tune Parameters | Dodge 98-02 |
| 21 | TPS CAN Minimum | % | 0 | 100 | Tune Parameters | Dodge 98-02 |
| 22 | Boost Scaling | PSI | 20 | 40 | Pump Tap Parameters | ALL |
| 24 | Reset Factory Defaults | — | — | — | Tune Parameters | Dodge 07+/Ford 05+ |
| 47 | Rail Pressure Scaling | % | 0 | 100 | Tuning Parameters | Chevy/Dodge 03+/Ford |
| 48 | TPS Rail Pressure Max | % | 0 | 100 | Tuning Parameters | Chevy/Dodge 03+/Ford |
| 49 | TPS Rail Pressure Min | % | 0 | 100 | Tuning Parameters | Chevy/Dodge 03+/Ford |
| 50 | TPS Fuel Stretch Max | % | 0 | 100 | Tuning Parameters | Chevy/Ford |
| 51 | TPS Fuel Stretch Min | % | 0 | 100 | Tuning Parameters | Chevy/Ford |
| 52 | % of Max Injector Stretch | % | 0 | 100 | Tuning Parameters | Chevy/Dodge 03+/Ford |
| 59 | Low PSI Timing Reduction | DEG | 0 | 5 | Timing Parameters | V2 Dodge |
| 60 | Timing Reduction Scaling | % | 0 | 100 | Timing Parameters | V2 Dodge |
| 61 | Light Throttle Timing Adv | DEG | 0 | 8 | Timing Parameters | V2 Dodge |
| 62 | Light Throttle Load Limit | % | 0 | 40 | Timing Parameters | V2 Dodge |

---

## Segment 2 — Gauges & Tuning Curves (2-byte, AIDs 75-149)

### Live Gauges
| AID | Name | Unit | Min | Max | Vehicles |
|-----|------|------|-----|-----|----------|
| 75 | EGT | °F | 0 | 1800 | ALL |
| 76 | Transmission Temperature | °F | 0 | 280 | ALL |
| 77 | ECM Voltage | V | 0 | 18 | Dodge 06-09 |
| 78 | RPM | RPM | 0 | 4500 | ALL |
| 83 | Rail Pressure | PSI | 0 | 29300 | Chevy/Dodge 03+/Ford |
| 84 | Coolant | °F | 0 | 280 | ALL |
| 86 | MAF | g/s | 0 | 655.35 | Dodge 07+/Ford |
| 87 | Runtime Since Start | SEC | 0 | 65535 | Dodge 06+/Ford 05+ |
| 88 | Distance With MIL On | MI | 0 | 40704 | Dodge 07-09 |
| 89 | Distance Since DTC Cleared | MI | 0 | 40704 | Dodge 06+/Ford 05+ |
| 90 | Output Shaft Speed | RPM | 0 | 8191 | Chevy/Dodge 06+ |
| 93 | Distance With MIL On | MI | 0 | 40704 | Dodge 06+/Ford 05+ |
| 94 | Time Since DTC Cleared | SEC | 0 | 65535 | Dodge 06-09 |
| 96 | Regeneration Filter Load | % | 0 | 45.5 | Dodge 07-09 |
| 97 | Total Regens Complete | count | 0 | 65535 | Dodge 07-09 |
| 98 | Total Regens Desired | count | 0 | 65535 | Dodge 07-09 |
| 100 | O2 Sensor 1 | — | 0 | 2 | Dodge 07-09 |
| 101 | O2 Sensor 2 | — | 0 | 2 | Dodge 07-09 |
| 102 | Cat Temp Bank 1 Sensor 1 | °F | 0 | 1800 | Dodge 07-09 |
| 103 | Cat Temp Bank 1 Sensor 2 | °F | 0 | 1800 | Dodge 07-09 |
| 105 | Gallon Trip | — | 0 | 1000 | V2 Dodge |
| 147 | ECO | — | 0 | 1000 | V2 Dodge |
| 148 | CanBus Fuel | — | 0 | 5000 | V2 Dodge |
| 149 | Timing | DEG | 0 | 30.0 | V2 Dodge |

### Settings (2-byte)
| AID | Name | Unit | Min | Max | Vehicles |
|-----|------|------|-----|-----|----------|
| 81 | Boost Defuel Setting | PSI | 23 | 57 | ALL |
| 85 | Maximum Fuel Stretch | μsec | 1200 | 2200 | Dodge 98-02/Chevy |
| 91 | Gear Change Defuel | % | 0 | 100 | Chevy/Dodge 07+/Ford |
| 92 | Trans Slip Defuel | % | 0 | 20 | Chevy |
| 104 | RPM Limit | RPM | 3200 | 3700 | V2 Dodge/4K |
| 110 | Min Pump Tap Fueling % | % | 0 | 50 | V2 Dodge |
| 111 | Max Valet Mode Power | % | 0 | 100 | V2 Dodge |
| 112 | Pump Low Boost Scale PSI | PSI | 0 | 25 | V2 Dodge |
| 145 | AVG MPG Reset | — | 0 | 1 | **HIDDEN** (QZTEST only) |
| 146 | MPG Offset | % | 90 | 254 | V2 Dodge |

### Boost Level Fueling Curve (24-point, AIDs 113-136)
This is the money — a user-adjustable fueling curve indexed by boost pressure:

| AID | Boost Point | Unit | Min | Max | Default |
|-----|------------|------|-----|-----|---------|
| 113 | 0 PSI | % | 50 | 150 | 100 |
| 114 | 1 PSI | % | 50 | 150 | 100 |
| 115 | 2 PSI | % | 50 | 150 | 100 |
| 116 | 3 PSI | % | 50 | 150 | 100 |
| 117 | 4 PSI | % | 50 | 150 | 100 |
| 118 | 5 PSI | % | 50 | 150 | 100 |
| 119 | 6 PSI | % | 50 | 150 | 100 |
| 120 | 7 PSI | % | 50 | 150 | 100 |
| 121 | 8 PSI | % | 50 | 150 | 100 |
| 122 | 9 PSI | % | 50 | 150 | 100 |
| 123 | 10 PSI | % | 50 | 150 | 100 |
| 124 | 11 PSI | % | 50 | 150 | 100 |
| 125 | 12 PSI | % | 50 | 150 | 100 |
| 126 | 13 PSI | % | 50 | 150 | 100 |
| 127 | 14 PSI | % | 50 | 150 | 100 |
| 128 | 15 PSI | % | 50 | 150 | 100 |
| 129 | 16 PSI | % | 50 | 150 | 100 |
| 130 | 18 PSI | % | 50 | 150 | 100 |
| 131 | 20 PSI | % | 50 | 150 | 100 |
| 132 | 22 PSI | % | 50 | 150 | 100 |
| 133 | 24 PSI | % | 50 | 150 | 100 |
| 134 | 26 PSI | % | 50 | 150 | 100 |
| 135 | 28 PSI | % | 50 | 150 | 100 |
| 136 | 30+ PSI | % | 50 | 150 | 100 |

*Note: 1 PSI resolution from 0-16 PSI, then 2 PSI steps from 16-30+ PSI.*

### RPM Timing Max Table (AIDs 137-143)
| AID | RPM Point | Unit | Min | Max | Vehicles |
|-----|----------|------|-----|-----|----------|
| 137 | 1500 RPM | DEG | 0 | 20 | V2 Dodge |
| 138 | 2000 RPM | DEG | 0 | 26 | V2 Dodge |
| 139 | 2500 RPM | DEG | 0 | 30 | V2 Dodge |
| 140 | 3000 RPM | DEG | 0 | 30 | V2 Dodge |
| 141 | Max RPM | DEG | 0 | 30 | V2 Dodge |
| 142 | 3500 RPM | DEG | 0 | 32 | 4K only |
| 143 | 4000 RPM | DEG | 0 | 32 | 4K only |

---

## Segment 3 — Settings & Thresholds (3-byte, AIDs 150-184)

| AID | Name | Unit | Min | Max | Vehicles |
|-----|------|------|-----|-----|----------|
| 150 | EGT Defuel Setting | °F | 1200 | 1800 | ALL |
| 152 | Turbo Timer Setting | °F | 100 | 500 | ALL |
| 153 | High Idle Delay Setting | SEC | 0 | 900 | Dodge 98-02 |
| 154 | Warmup Mode Setting | °F | 120 | 200 | ALL |
| 155 | Rail Pressure Defuel | PSI | 24000 | 29000 | Chevy only |
| 181 | Average MPG | — | 0 | 1000 | **HIDDEN** (QZTEST only) |

---

## Segment 4 — Large Values (4-byte, AIDs 185-219)

| AID | Name | Unit | Min | Max | Vehicles |
|-----|------|------|-----|-----|----------|
| 187 | Regen Last Time | SEC | 0 | 1677721 | Dodge 07-09 |
| 188 | Build Date | — | 0 | 100000 | V2 Dodge |

AID 188 reads the startup value `20180802` from four response bytes at
`0x200AF4`. This value comes from the image literal at `0x73D8`.
[Startup bytes and reader](GENERIC_WRITER_FOOTPRINT_REVIEW.md#readers-of-the-in-table-staging-footprint)

---

## Variable-Length (AIDs 220+)

| AID | Name | Unit | Min | Max | Vehicles |
|-----|------|------|-----|-----|----------|
| 226 | Drive Train Info | INCHES | 95.7 | 120.9 | ALL |

The [firmware AID 226 and ratio scorer review](DRIVETRAIN_SCORE_REVIEW.md)
shows two bounded selector bytes and a binary32 value used with image-resident
ratio tables. The profile's name and unit alone do not establish the live
meaning of every field. The scorer narrows integer candidates to bytes.

---

## Undocumented AID gaps

Across the 14 profiles, 110 IDs between 0 and 226 have no declaration. Use
`python tools/diff_profiles.py` to list the ranges. The firmware has reviewed
handlers for five of these IDs (10, 64, 80, 82 and 151). [Handler review](COMPOUND_AID_UPDATE_REVIEW.md#handler-contracts-and-storage)

## Vehicle Profile Coverage Matrix

| AID Category | Dodge 98-02 | Dodge 03-05 | Dodge 06-09 | Chevy 01-05 | Ford 03-07 | V2 Dodge | QZTEST |
|-------------|-------------|-------------|-------------|-------------|------------|----------|--------|
| Basic sensors | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| EGR/DPF data | — | — | ✓ | — | ✓ | — | — |
| Boost fueling curve | — | — | — | — | — | ✓ | ✓ |
| RPM timing curve | — | — | — | — | — | ✓ | ✓ |
| Pump tap parameters | ✓ | — | — | — | — | ✓ | ✓ |
| Hidden MPG AIDs | — | — | — | — | — | — | ✓ |
| Rail pressure tuning | — | ✓ | ✓ | ✓ | ✓ | — | — |
| 4K RPM features | ✓ | — | — | — | — | ✓ | — |

---

*Source: vendor profile JSON (`vehicles/`) cross-checked against the AID tables in the firmware image (`docs/FIRMWARE_AUDIT.md`).*
*Open item: probing AIDs 0-255 on a live device is not done.*
