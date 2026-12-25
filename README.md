# Quadzilla Adrenaline firmware research

[![Tests](https://github.com/Bender1011001/quadzilla-adrenaline-reversed/actions/workflows/ci.yml/badge.svg)](https://github.com/Bender1011001/quadzilla-adrenaline-reversed/actions/workflows/ci.yml)

The Quadzilla Adrenaline (DADR9802) is an inline tuner for the 1998.5–2002 Dodge Ram 5.9 Cummins with a VP44 pump. This project traces how its V2.8.4HF firmware handles sensor inputs, iQuad settings, fuel and timing calculations, and outputs. It also documents the update package and the iQuad app’s communication with the module.

## Start here

| What do you want to know? | Where to start |
| --- | --- |
| How does the module process inputs and settings? | [One firmware cycle, from inputs to outputs](docs/INDEX.md#one-firmware-cycle) |
| How does it interact with the truck? | [Vehicle interfaces and unexpected behavior](docs/VEHICLE_INTEGRATION.md) and [CAN signal flow](docs/CAPTURE_SIGNAL_FLOW_REVIEW.md) |
| What does a gauge or setting number mean? | [AID reference](docs/AID_REFERENCE.md) and the lookup below |
| Can an imported tune carry a setting the editor omits? | [Tune-file import and activation](docs/TUNE_FILE_IMPORT_REVIEW.md) |
| How do the app and the module communicate? | [Technical reference](docs/TECHNICAL_REFERENCE.md#x2com-protocol) |
| Where are settings, buffers and peripheral registers in memory? | [Runtime memory and peripherals](docs/TECHNICAL_REFERENCE.md#runtime-memory-and-peripherals) |
| Which parts are on the V2.2 board? | [Reported component markings and confidence](docs/BOARD_V2_2_COMPONENTS.md) |
| What did the security review establish? | [Findings, evidence and limits](docs/SECURITY_ASSESSMENT.md#summary) |
| Which firmware paths have been reviewed? | [Coverage and open work](docs/FULL_ANALYSIS_PROGRESS.md) and [all reviews by topic](docs/INDEX.md) |

## Look up a setting

An **AID** is the number iQuad uses for a setting, sensor or status value. The lookup shows the V2 Dodge profile declaration, Custom Tuning membership, where the firmware stages an incoming value, where a response comes from, and the relevant handler review.
All 57 non-default update handlers also list the local update rule and links to the relevant consumers.

Run from the repo root with Python 3.10 or newer. These commands use the committed evidence and standard library.

```sh
python tools/aid_lookup.py 85
python tools/aid_lookup.py 85 --json
python tools/aid_lookup.py --app-sources
python tools/entry_lookup.py 0x4d38 --json
python tools/entry_lookup.py --coverage
python -m unittest discover -s tests -t .
```

For AID 85, **Maximum Fuel Stretch**, the V2 Dodge profile lists 1,200–2,200 microseconds. The reviewed firmware handler clamps the raw value to **800–2,200** and copies the clamped value to the readback field. Actual pump pulse width depends on later gates and calculations. [Handler review](docs/REMAINING_AID_UPDATE_REVIEW.md#scalar-clamp-and-echo-contracts) · [Control path](docs/BACKDOWN_STRETCH_REVIEW.md)

The address lookup shows the role, instruction range, direct transfer sites
and evidence for a recorded firmware entry. Copied helpers can also be
queried by their SRAM address, such as `0x200C94`. Follow the linked review
for the complete source trace. Each recorded entry also has a structured
description of its inputs, outputs, effects and evidence limits.

## Related work on the truck

The [CM551 replay](https://bender1011001.github.io/cm551-calibration-lab/) follows a 206 ms change in the engine controller’s timing command. It covers the engine controller and pump, a separate system from the aftermarket module studied here. The [lab repository](https://github.com/Bender1011001/cm551-calibration-lab) includes the data and Python checks.

## How far the analysis goes

- **Image layout.** All 32,000 bytes have a supported classification, including 19,000 reviewed ARM and Thumb instruction bytes. The original 145 entries have reviewed roles, with 12 additional source starts documented. Entry discovery and full behavior remain open. [Coverage ledger](docs/FULL_ANALYSIS_PROGRESS.md#full-image-baseline)
- **Settings and readback.** All 256 possible AID bytes have dispatcher selections mapped. All 57 non-default update handlers have bounded local accounts. Downstream consumers and shared-state effects still need work. [Handler review](docs/REMAINING_AID_UPDATE_REVIEW.md)
- **Board and real-time behavior.** The owner’s board markings support the MCP2515 identification. The conditional CAN bit-rate calculation uses a provisional 16 MHz oscillator. Physical wiring, measured timing, and behavior on a truck remain unverified. [CAN command audit](docs/SPI_CAN_CONTROLLER_REVIEW.md#conditional-can-bit-timing)

The exact V2.8.4HF application image occupies `0x4000–0xBCFF`. Its SHA-256 is `1ae519ba6194e8f7bdaaa94333a83a9e6fda3b0563f87f7d48383b37288c1780`. The shipped tests check models and committed evidence. Image-dependent reproductions require your own copy of the vendor artifacts and, where indicated, IDA Pro, Ghidra, Binary Ninja or Unicorn. [Reproduction guide](docs/INDEX.md#reproduce-the-evidence)

Independent research directed by the repository owner, with AI assistance for scripting and analysis. MIT covers original work. See the [license](LICENSE) and [notice](NOTICE.md) for the provenance of derived artifacts.
