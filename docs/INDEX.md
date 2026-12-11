# Quadzilla research guide

[Start page](../README.md) · [Current coverage and open work](FULL_ANALYSIS_PROGRESS.md) · [Security findings](SECURITY_ASSESSMENT.md)

## One firmware cycle

The module has two different communication paths. The in-cab controller or iQuad side carries settings and gauge data. The SPI-connected CAN controller exchanges messages on the vehicle side. The firmware also samples analog channels and can write a timer compare value. The diagram shows call order inside the reviewed cycle, with conditional behavior within each step. [Cycle review](CYCLE_QUEUE_SELECTION_REVIEW.md#cycle-structure)

```mermaid
flowchart TD
    A[Process ADC samples] --> B[Service CAN receive buffers]
    B --> C[Receive and apply iQuad settings]
    C --> D[Calculate control values and update telemetry]
    D --> E[Service CAN output]
    E --> F[Schedule iQuad responses and gauges]
    D --> G[Write TC0 timer compare when enabled]
```

- **Incoming sensor data.** ADC samples can go through lookup tables and moving averages. The CAN parser updates a separate group of values that feed control calculations. The board’s analog channel assignments still need physical evidence. [ADC pipeline](ADC_PIPELINE_REVIEW.md) · [CAN capture parser](CAPTURE_PARSER_REVIEW.md) · [Board inventory](BOARD_V2_2_COMPONENTS.md)
- **An iQuad setting.** The receive path can place an incoming value in temporary storage. A handler may validate it, put a value into working memory used by the control code, and put a value in a separate readback location. The app can display the readback while the control code uses the working value. [Receive path](RECEIVE_STATE_REVIEW.md) · [Handler review](REMAINING_AID_UPDATE_REVIEW.md) · [Response reader](FRAME_READER_REVIEW.md)
- **Control outputs.** The cycle calls the control routine at `0x50F0` and passes its result byte into the CAN output routine. One branch inside `0x50F0` can reach the TC0 compare register. The register write establishes a firmware action. Pin routing, waveform and effect on the pump still require physical evidence. [Control routine](MAIN_CONTROL_STRUCTURE_REVIEW.md) · [CAN output state](SPI_STATE_MACHINE_REVIEW.md)

## Read the evidence

| Evidence | What it answers |
| --- | --- |
| App or profile declaration | What the app exposes, including names, units and configured ranges |
| Static instruction trace | What the exact image instructs the processor to do under the stated control-flow and address assumptions |
| Original-byte emulation | What the original instructions did with recorded test inputs, state and peripheral stand-ins |
| Board report | What the owner observed on V2.2, including component markings and the provisional oscillator identification |

For example, the profile calls AID 13 **Backdown Percentage** and declares 0–100. One reviewed automatic writer caps its result at 80 and updates the response byte when a counter is divisible by 250. The test establishes the writer’s behavior under its stated conditions. The counter’s real-time rate and all possible writers remain open. [Backdown review](BACKDOWN_STRETCH_REVIEW.md)

## Reviews by topic

### Board, startup and image layout

- [V2.2 component markings](BOARD_V2_2_COMPONENTS.md), [hardware evidence checklist](HARDWARE_VALIDATION.md), [application image layout](TECHNICAL_REFERENCE.md#memory-map-application-image) and [runtime memory and peripherals](TECHNICAL_REFERENCE.md#runtime-memory-and-peripherals).
- [Reset, clocks and interrupt vectors](STARTUP_VECTOR_CLOCK_REVIEW.md), [startup and stored configuration](STARTUP_PERSISTENCE_REVIEW.md), [initial configuration mirror](INITIAL_STATE_CONFIG_REVIEW.md), and [main state dispatcher](MAIN_LOOP_STATE_REVIEW.md).
- [Configuration restore and working changes](CONFIG_CHANGE_PERSISTENCE_REVIEW.md) and [startup effects on staged CAN timing](STARTUP_SCALAR_OUTPUT_REVIEW.md).
- [ADC setup and vector scratch writes](ADC_INIT_VECTOR_REVIEW.md), [installed interrupt vectors](AIC_VECTOR_INSTALLATION_REVIEW.md), [ARM exception frames](ARM_EXCEPTION_FRAME_REVIEW.md), [PIO setup](PIO_INTERRUPT_REVIEW.md), [three-channel timer setup](TIMER_SETUP_REVIEW.md), and [timer pin routing and conditional timing](TIMER_PIN_SIGNAL_FLOW_REVIEW.md).
- [Baseline IDA/Ghidra audit](FIRMWARE_AUDIT.md), [last baseline entry roles](FINAL_BASELINE_ENTRIES_REVIEW.md), [residual code review](RESIDUAL_CODE_ADJUDICATION.md), [literal pools](PC_LITERAL_POOL_REVIEW.md), [direct transfers and alternate entries](EXECUTION_DISCOVERY_REVIEW.md), and [indirect transfers](INDIRECT_TRANSFER_PROVENANCE.md).

### App communication, settings and readback

- [Tune-file import and activation](TUNE_FILE_IMPORT_REVIEW.md) explains which IDs iQuad saves, the separate Settings writes and [how tune numbers are encoded](TUNE_FILE_IMPORT_REVIEW.md#what-happens-to-numbers-in-a-saved-tune).
- [Profile AID reference](AID_REFERENCE.md), [all byte AID selections](AID_DISPATCH_SELECTOR_UPDATES.md), [pointer tables](AID_TABLE_BOUNDARY_REVIEW.md), [multi-field settings](COMPOUND_AID_UPDATE_REVIEW.md), and [remaining local handlers](REMAINING_AID_UPDATE_REVIEW.md).
- [USART/PDC buffers](USART0_BUFFER_REVIEW.md), [peripheral-pointer fixture correction](PERIPHERAL_POINTER_FIXTURE_REVIEW.md), [receive states](RECEIVE_STATE_REVIEW.md), [payload walker](PAYLOAD_WALKER_REVIEW.md), and [receive-to-control path](OFFLINE_WRITE_PATH_REVIEW.md).
- [Response reader](FRAME_READER_REVIEW.md), [outgoing scheduler](OUTGOING_STATE_REVIEW.md), [queue filter](OUTGOING_QUEUE_FILTER_REVIEW.md), [shared queue state](QUEUE_STATE_OWNER_REVIEW.md), and [rotating cycle queues](CYCLE_QUEUE_SELECTION_REVIEW.md).

### Vehicle inputs and CAN

- [Truck interfaces](VEHICLE_INTEGRATION.md#interfaces) connects firmware paths to the documented harness. The [truck notes](VEHICLE_INTEGRATION.md#unexpected-behavior-worth-tracking) cover CAN inputs, iQuad values, pump output and ignition behavior.
- [ADC conversion and moving averages](ADC_PIPELINE_REVIEW.md), [vehicle analog inputs and gauge sources](VEHICLE_SENSOR_SOURCES_REVIEW.md), and [capture request selection](CAPTURE_HELPER_REVIEW.md).
- [SPI setup](SPI_SETUP_REVIEW.md), [transfer primitives](SPI_TRANSFER_REVIEW.md), [24-step initialization](SPI_INITIALIZATION_REVIEW.md), [template provenance](SPI_TEMPLATE_PROVENANCE_REVIEW.md), and [MCP2515 command mapping and conditional bit rate](SPI_CAN_CONTROLLER_REVIEW.md).
- [Truck signal trace from CAN to control and iQuad](CAPTURE_SIGNAL_FLOW_REVIEW.md), [capture parser](CAPTURE_PARSER_REVIEW.md), [capture-derived percent](CAPTURE_PERCENT_CONTROL_REVIEW.md), [SPI output states](SPI_STATE_MACHINE_REVIEW.md), and [shared SPI receive status](SPI_STATUS_OWNERSHIP_REVIEW.md).

### Control, timing and telemetry

- [Main control routine](MAIN_CONTROL_STRUCTURE_REVIEW.md), [power-level selector](CONTROL_SELECTOR_REVIEW.md), [control helpers](CONTROL_HELPER_REVIEW.md), [warmup settings and retained state](WARMUP_CONTROL_REVIEW.md), [input gate](INPUT_GATE_STATE_REVIEW.md), [backdown and stretch](BACKDOWN_STRETCH_REVIEW.md), and [ratio scorer](DRIVETRAIN_SCORE_REVIEW.md).
- [Integer runtime](INTEGER_ARITHMETIC_REVIEW.md), [software floating point](SOFT_FLOAT_REVIEW.md), [capture scalar](CAPTURE_SCALAR_REVIEW.md), [table index bounds](CAPTURE_TABLE_BOUNDS_REVIEW.md), and [scalar telemetry](SCALAR_TELEMETRY_REVIEW.md).
- [Integrated scalar and control tests](CONTROL_SCALAR_INTEGRATION_REVIEW.md), [response arithmetic](CONTROL_RESPONSE_ARITHMETIC_REVIEW.md), [full response runs](FULL_CONTROL_RESPONSE_REVIEW.md), and [timing-knot settings through readback](KNOT_UPDATE_CONSUMER_REVIEW.md).
- [Idle control](IDLE_CONTROL_INTEGRATION_REVIEW.md), [retained state](CONTROL_RETENTION_BRANCH_REVIEW.md), [control reinitialization](CONTROL_REINITIALIZATION_REVIEW.md), and [axis and timer clamps](CONTROL_AXIS_CLAMP_REVIEW.md).

### Shared memory and interrupt effects

- [Store destination coverage](STORE_CONTEXT_COVERAGE.md) links all 1,063 sites to their current evidence and provides an offline SRAM and AIC address query. The [in-table staging readers](GENERIC_WRITER_FOOTPRINT_REVIEW.md#readers-of-the-in-table-staging-footprint) trace where the stored bytes are used.
- [Control and ADC stores](CONTROL_STORE_CONTEXT_REVIEW.md), [peripheral and main-state stores](PERIPHERAL_STORE_CONTEXT_REVIEW.md), [buffer helpers](BUFFER_STORE_CONTEXT_REVIEW.md), and [ARM and copied Thumb stores](ARM_TEMPLATE_STORE_REVIEW.md).
- [Store inventory](GLOBAL_STORE_INVENTORY_REVIEW.md), [startup table lifetime](STARTUP_TABLE_LIFETIME_REVIEW.md), and [copy, fill and staging footprints](GENERIC_WRITER_FOOTPRINT_REVIEW.md).
- [TC2 callback](TC2_CALLBACK_REVIEW.md), [its flag helpers](TC2_FLAG_HELPER_REVIEW.md), and [selected callback interleavings](CONTROL_CALLBACK_INTERLEAVING_REVIEW.md).
- [Callback-local stores](CALLBACK_STORE_CONTRACT_REVIEW.md), [transitive stores](CALLBACK_TRANSITIVE_STORE_REVIEW.md), [broad Thumb store analysis](THUMB_STORE_PROVENANCE_REVIEW.md), and [dispatcher-frame store destinations](DISPATCHER_STORE_CONTEXT_REVIEW.md).

### Update package, security and verification history

- [Security findings and errata](SECURITY_ASSESSMENT.md), [reverse-engineering report](REVERSE_ENGINEERING_REPORT.md), and [USB update protocol](TECHNICAL_REFERENCE.md#usb-update-protocol).
- [October verification](VERIFICATION_2026-10-22.md), [earlier verification](RE_VERIFICATION_2026-05-02.md), and [archived notes](archive/).

## Reproduce the evidence

From the repo root, use Python 3.10 or newer. The lookup and unit suite use committed files and the standard library.

```sh
python tools/aid_lookup.py 85 --json
python -m unittest discover -s tests -t .
```

If you already have the exact application image, you can regenerate a static result without a device. The tool validates the image hash and prints a summary. Compare its JSON output with the committed artifact.

```sh
python audit/tools/audit_dispatcher_store_context.py firmware_v2.8.4HF.bin --output dispatcher_store_context.checked.json
```

Follow the per-review commands for disassembler exports and original-byte emulation. They specify the tool and image mapping used. [IDA/Ghidra reproduction](FIRMWARE_AUDIT.md#reproduce) · [IDA/Binary Ninja verification](VERIFICATION_2026-10-22.md#reproduce)

| Machine-readable evidence | Use |
| --- | --- |
| [Image coverage ledger](../audit/data/image_coverage_ledger.json) | Address ranges and byte classifications |
| [Instruction manifest](../audit/data/reviewed_instruction_ranges.json) | Reviewed ARM/Thumb ranges and their evidence |
| [Entry catalog](../audit/data/execution_entry_catalog.json) and [additional starts](../audit/data/entry_adjudications.json) | Baseline roles and later source-entry decisions |
| [Validation dispatch](../audit/data/aid_validation_dispatch.json) and [AID tables](../audit/data/aid_table_audit.json) | Pointer mappings, handler paths and reference evidence by AID |
| [Memory-store inventory](../audit/data/store_inventory.json) | Store instruction sites, forms and available observations |

Report a discrepancy with the image hash, instruction address or AID, command and observed result. Read the artifact’s recorded conditions before comparing it with a different image or board revision.
