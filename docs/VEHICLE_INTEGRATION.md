# How the Adrenaline interacts with the truck

This is a running record for the 1998.5–2002 Dodge 5.9 Cummins and the
V2.8.4HF application image. The installation guide establishes the harness
connection points. The image establishes software paths and register
operations. The owner's V2.2 markings provide board context. Signal identity,
board routing and installed behavior need their own evidence.
[Quadzilla installation guide, pages 4 and 6–9](https://www.thoroughbreddiesel.com/assets/1/pdf/quadzilla-98-02-adrenaline-install.pdf) · [V2.2 component inventory](BOARD_V2_2_COMPONENTS.md)

## Interfaces

| Truck system | What the evidence shows | What is still open |
| --- | --- | --- |
| Data link | The harness connects to the truck's data-link connector. The firmware uses SPI to configure an MCP2515-compatible CAN controller, request records, service two receive buffers and update a transmit buffer. The reported U2 marking supports the controller identification. The provisional 16 MHz crystal yields a configured 250 kbit/s. [CAN controller review](SPI_CAN_CONTROLLER_REVIEW.md) | Physical net routing, actual rate, which controller supplies each record, field units, and how the receiving controller uses the outgoing data. |
| VP44 pump | The installation guide shows a separate pump-wire tap. The image traces the maximum-stretch setting through working memory, backdown, and a conditional write to TC0's compare register. [Timer path](MAIN_CONTROL_STRUCTURE_REVIEW.md#derate-clamp-and-timer-write-slice) | The connection from TC0 to the harness wire, what the pump sees electrically, and the actual relationship between the compare value and a pump pulse. |
| MAP and analog signals | The MAP adapter connects between the factory harness and the MAP sensor. The image has an ADC path with lookup tables, offsets and moving averages. The owner reports a thermocouple amplifier and several analog ICs on the board. [ADC pipeline](ADC_PIPELINE_REVIEW.md) · [Board inventory](BOARD_V2_2_COMPONENTS.md) | Which MCU pins and ADC channels correspond to each signal, what the MAP adapter changes at the ECM input, and how the analog circuits are calibrated. |
| Ignition and main power | The installation guide shows separate main battery and switched ignition feeds. The owner reports unwanted key-on power that stops when only the module is unplugged. The symptom persisted after a MOSFET replacement. [Quadzilla installation guide, pages 2 and 8–9](https://www.thoroughbreddiesel.com/assets/1/pdf/quadzilla-98-02-adrenaline-install.pdf) | The conductive path, failed component and connection to any charging or jump-start event. These are electrical questions independent of the image audit. |

The installation guide includes instructions to disconnect the Adrenaline
before jump-starting or connecting a battery tender. The mechanism behind the
reported key-on symptom remains undetermined. [Quadzilla installation guide, page 2](https://www.thoroughbreddiesel.com/assets/1/pdf/quadzilla-98-02-adrenaline-install.pdf#page=2)

## Unexpected behavior worth tracking

- **Settings, computed values and pump output are different measurements.**
  AID 85 clamps the requested value in the handler. The control routine later
  applies a stretch calculation and backdown. Its optional clamp requires
  two conditions, and the timer helper writes RC only when the channel clock
  status bit reads clear. The bus value in an emulator establishes the write,
  while physical pulse width still needs clock and pin evidence.
  [Control range and timer gates](CONTROL_AXIS_CLAMP_REVIEW.md#directed-optional-timer-clamp) · [SAM7S datasheet](https://ww1.microchip.com/downloads/en/DeviceDoc/doc6175.pdf)
- **Backdown has history.** The automatic writer compares current values
  with prior samples, takes the larger of two independently enabled
  candidates, and caps that result at 80. The iQuad profile lists a 0–100
  range. The writer runs on a control-count remainder test with divisor 250.
  The time between those updates depends on the cycle rate.
  [Backdown evidence](BACKDOWN_STRETCH_REVIEW.md#two-backdown-candidates-at-0x499c)
- **A missed capture can retain the prior value.** Startup clears the
  capture-percent word. A successful reviewed CAN capture replaces it.
  Selected no-update cases preserved the old word through the control
  cycle. The physical duration of a retained value and behavior under
  other bus conditions remain open.
  [Capture-to-control review](CAPTURE_PERCENT_CONTROL_REVIEW.md#retained-values-and-writer-limits) · [Writer coverage](STORE_CONTEXT_COVERAGE.md#capture-percent-and-queue-state)
- **An output state can advance before a transfer starts in the model.**
  The SPI output routine discards the transfer helper's immediate result
  on selected branches. A scripted change in readiness between two reads
  advances the original state code with no PDC programming writes. Whether
  the real device can see that sequence depends on status ownership and
  scheduling.
  [SPI output state](SPI_STATE_MACHINE_REVIEW.md#conditional-progress-despite-a-failed-transfer-helper)

The software results above come from static traces and controlled original-byte
emulation.
