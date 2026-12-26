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
| Data link | The harness connects to the truck's data-link connector. The firmware uses SPI to configure an MCP2515-compatible CAN controller, request records, service two receive buffers and update a transmit buffer. The reported U2 marking supports the controller identification. The provisional 16 MHz crystal yields a configured 250 kbit/s. Seven requested PGNs have corresponding receive comparisons, with separate speed and pedal paths. [CAN controller review](SPI_CAN_CONTROLLER_REVIEW.md) · [Signal trace](CAPTURE_SIGNAL_FLOW_REVIEW.md) | Physical net routing, actual rate, which controller supplies each record, and how the receiving controller uses the outgoing data. |
| VP44 pump | The installation guide shows a separate pump-wire tap. The image traces the maximum-stretch setting through backdown and a conditional TC0 compare write. The firmware routes TC0 to PA0 and a second timer output to PA15. [Timer and pin trace](TIMER_PIN_SIGNAL_FLOW_REVIEW.md) | Which MCU signals reach the harness, the role of the second output and what the pump sees electrically. |
| MAP and analog signals | The MAP adapter connects between the factory harness and the MAP sensor. The image traces ADC inputs to the EGT, fuel-pressure and transmission-temperature responses and combines an ADC value with CAN boost. [Analog sources](VEHICLE_SENSOR_SOURCES_REVIEW.md) · [Board inventory](BOARD_V2_2_COMPONENTS.md) | Which board circuits connect to the ADC pins, what the MAP adapter changes at the ECM input, and how the analog circuits are calibrated. |
| Ignition and main power | The harness has separate battery and switched ignition connections. In the cooldown state the firmware sets PA24 and clears it on exit. The owner reports unwanted key-on power that stops when the module is unplugged and persisted after a MOSFET replacement. [Installation guide, pages 2 and 8–9](https://www.thoroughbreddiesel.com/assets/1/pdf/quadzilla-98-02-adrenaline-install.pdf) · [Cooldown state](TURBO_TIMER_STATE_REVIEW.md) | The PA24 board route, failed component and actual conductive path on this unit. |

The installation guide includes instructions to disconnect the Adrenaline
before jump-starting or connecting a battery tender. The mechanism behind the
reported key-on symptom remains undetermined. Quadzilla separately documents
key-out cluster illumination after jump-starting or charging and attributes
that failure pattern to processor damage. That is the vendor's report, with
the failed component on this board still unverified.
[Installation guide, page 2](https://www.thoroughbreddiesel.com/assets/1/pdf/quadzilla-98-02-adrenaline-install.pdf#page=2) · [Quadzilla troubleshooting](https://quadzillapower.com/troubleshoot/)

The 2000 BR/BE factory diagrams show three separate pieces of the system.
The factory Cummins data connector reaches the ECM over K244/K246 at ECM
pins 2 and 12. The factory ECM-to-injection-pump data link runs on K242/K240
at ECM pins 13 and 23. The Adrenaline installation also adds a separate
pump-wire tap. This identifies external wiring on that model year. How the
ECM handles messages internally and how the Adrenaline timer reaches the
pump wire are still open. [Dodge Cummins data-link sheet 8W-30-28](https://mopartruckparts.com/pdf/2000%20Wiring%20Diagram.pdf#page=100) · [Dodge pump sheet 8W-30-30](https://mopartruckparts.com/pdf/2000%20Wiring%20Diagram.pdf#page=102) · [Adrenaline installation guide](https://www.thoroughbreddiesel.com/assets/1/pdf/quadzilla-98-02-adrenaline-install.pdf)

## Unexpected behavior worth tracking

[iQuad settings and gauges](#iquad-settings-and-gauges) · [Truck CAN and sensor inputs](#truck-can-and-sensor-inputs) · [Fuel, timing and pump output](#fuel-timing-and-pump-output) · [Ignition, cooldown and controller setup](#ignition-cooldown-and-controller-setup)

### iQuad settings and gauges

- **Gear, slip and converter lock are calculated gauges.** The ratio scorer
  fits captured RPM and speed against the configured drivetrain ratios. Its
  selected gear and fit score feed two gauges. A stateful test on the score
  feeds the lock gauge. The fit score narrows to a byte before selecting a
  candidate. In one replay, a narrowed score of zero eventually reaches the
  lock response through the timer and foreground update. The next speed
  record clears that response and returns a slip score of 100 while the
  previous gear code is retained in readback.
  [Ratio scorer and timed readback](DRIVETRAIN_SCORE_REVIEW.md#why-the-lock-and-gear-readbacks-can-disagree)
- **Tire circumference can change slip before the speed gauge changes.**
  The scorer starts using the new circumference in the update cycle. The
  speed response still holds its prior CAN-derived byte until a new matching
  record is processed. One replay temporarily returned raw lock value 3.
  The reviewed iQuad app uses the on icon for any nonzero lock value it
  receives. Whether that transient reaches the display is unmeasured.
  [Circumference update](DRIVETRAIN_SCORE_REVIEW.md#what-changes-first-after-a-tire-circumference-update)
- **iQuad can send a circumference a tenth below the value shown.**
  The Android 2.1.0 formatter encodes 95.7 inches as 95.6. At one supplied
  low-speed CAN input, that difference changes the calculated speed
  from 5 to 4 mph and changes the gear and slip replies. The module's
  acknowledgement identifies the setting and carries no accepted value.
  [App setting and firmware replay](DRIVETRAIN_SCORE_REVIEW.md#what-the-iquad-circumference-setting-actually-sends)
- **Eight tune timing fields can encode one tenth of a degree low.**
  iQuad 2.1.0 divides by its binary32 approximation of 0.1 and truncates
  the result. In the replay a displayed 10.0° timing entry sends 99 tenths
  and initializes the module's scaled value to 1,267. The exact 100-tenths
  comparison produces 1,280. The timing on an installed engine remains unmeasured.
  [Tune formatter and firmware values](TUNE_FILE_IMPORT_REVIEW.md#what-happens-to-numbers-in-a-saved-tune)
- **The voltage gauge follows a switched-voltage field.** The path for
  iQuad's **ECM Voltage** aligns with J1939's key-switch potential field.
  This identifies the source of the gauge. The key-on backfeed reported
  on the board remains an electrical question.
  [Electrical power message](CAPTURE_SIGNAL_FLOW_REVIEW.md#what-comes-in)
- **The ECO readback can rise when its denominator is zero.** The
  firmware inserts 9,999 into a 32-sample filter on that branch. Starting
  with a zero-filled filter, the replay produced an ECO buffer value of 312.
  The value's physical units and how iQuad displays it remain unverified.
  [ECO fallback replay](EXECUTION_DISCOVERY_REVIEW.md#data-windows-that-resemble-code-pointers)
- **A pin cycle can retain changed settings in RAM.** In the replay,
  PA28 high clears the change flag. When PA28 goes low again, the module
  reinitializes its peripherals and resumes control with the updated
  values still in RAM. The observed path issues no foreground flash
  command. The installed PA28 route and settings after removal of
  module power remain unverified.
  [Configuration-change replay](CONFIG_CHANGE_PERSISTENCE_REVIEW.md)

### Truck CAN and sensor inputs

- **Speed and pedal position take separate paths.** The firmware drops the
  fractional portion of CAN wheel speed and truncates the mph estimate before
  the tire-size correction. The corrected byte feeds the speed gauge and the
  ratio scorer. Two gated paths use the previous gauge byte before the same
  call publishes the new one. Pedal position comes from a different message.
  [Speed and pedal trace](CAPTURE_SIGNAL_FLOW_REVIEW.md#what-the-control-loop-uses)
- **The Engine Load gauge uses a separate calculation.** The firmware
  copies the truck's F003 load byte into working memory. The read audit
  found no confirmed consumer of that byte. The Engine Load gauge uses
  the normalized RXB0 capture or its computed replacement.
  [Capture field readers](CAPTURE_SIGNAL_FLOW_REVIEW.md#two-captured-values-with-no-identified-consumer)
- **One ADC input changes both boost arithmetic and oil-pressure filtering.**
  Its threshold selects the analog boost lookup page and toggles the filter
  for the CAN-derived oil-pressure response. The physical source of that
  ADC input remains open. [Shared ADC flag](VEHICLE_SENSOR_SOURCES_REVIEW.md#one-adc-threshold-has-two-effects)
- **ADC completion can precede a gauge refresh.** The ADC poll can
  start another conversion while the four averaging gates are clear.
  The first gate set follows 33 supplied TC2 callbacks after the ADC
  setup. The next callback can rearm each gate that control consumed.
  The hardware sampling rate remains unmeasured.
  [ADC readiness and averaging](ADC_PIPELINE_REVIEW.md#when-the-rolling-averages-take-a-sample)
- **A missed capture can retain the prior value.** Startup clears the
  capture-percent word. A successful reviewed CAN capture replaces it.
  Selected no-update cases preserved the old word through the control
  cycle. The physical duration of a retained value and behavior under
  other bus conditions remain open.
  [Capture-to-control review](CAPTURE_PERCENT_CONTROL_REVIEW.md#retained-values-and-writer-limits) · [Writer coverage](STORE_CONTEXT_COVERAGE.md#capture-percent-and-queue-state)
- **The two CAN receive buffers check different things.** RXB0 filters
  two standard IDs in the CAN controller and passes only the data bytes
  to the firmware. RXB1 uses a zero ID mask. The firmware then checks the
  headers in software to tell coolant, boost, pedal and other records
  apart. This follows from the initialized register writes. Which messages
  are delivered on a particular installation remains unmeasured.
  [Configured receive filters](SPI_CAN_CONTROLLER_REVIEW.md#which-frames-reach-each-parser)

### Fuel, timing and pump output

- **The high-idle setting can change a word staged for truck CAN.**
  With the setting enabled and a supplied delay expiry, the replay added
  410 to the captured base word and staged the result in D0–D1 of the
  configured `0x100` frame. A later nonzero pedal capture cleared the high-idle
  state. Whether the truck receives or acts on that value remains unverified.
  [High-idle timer and CAN staging](INPUT_GATE_STATE_REVIEW.md#from-the-delay-setting-to-staged-can-data)
- **The CAN timing word can revert to the received value.** The control
  routine first writes a calculated word. A later latch-gated path can
  replace it with the received word before the CAN output routine reads it.
  The separate timer write follows its own gates.
  [CAN output and store order](CAPTURE_SIGNAL_FLOW_REVIEW.md#what-goes-back-toward-the-truck)
- **Warmup readiness can survive a settings change.** A normal update
  changes the live limit. A previous ready flag can still permit control
  at cold coolant, and the edge test continues to use the threshold from
  the last reset. The cold replay checks the power-level response and the
  timer-write gate. [Warmup setting and latch](WARMUP_CONTROL_REVIEW.md)
- **Settings, computed values and pump output are different measurements.**
  AID 85 clamps the requested value in the handler. The control routine later
  applies a stretch calculation and backdown. Its optional clamp requires
  two conditions, and the timer helper writes RC only when the channel clock
  status bit reads clear. The mode and clock settings imply roughly one
  microsecond per unit of the final stretch value at PA0, when the timer is
  triggered and the compare value fits. Board routing and pump pulse width
  remain open. [Timer and pin trace](TIMER_PIN_SIGNAL_FLOW_REVIEW.md)
- **A startup comparison can change the CAN timing field.** One branch
  overwrites the first 128 bytes of a control table. With the same later
  settings and captured inputs, the replay selects the same table cell but
  stages timing bytes `25 08` or `BF 07` in D4–D5 of the configured
  `0x100` CAN frame. Earlier in the replay, iQuad's timing response buffer
  holds the same captured value even while the computed words differ. The
  branch taken on a real board and the receiving controller's behavior
  remain unverified.
  [Startup-to-CAN replay](STARTUP_SCALAR_OUTPUT_REVIEW.md)
- **The pump-trigger input is temporarily masked during a pulse.**
  The PA30 callback masks the input's interrupt source after starting
  TC0. Completion arms a rearm counter. In a nested interrupt replay,
  TC0 can finish while TC2 is running. Whether that TC2 callback has passed
  the counter check changes the number of later callbacks to re-enable
  PA30 from six to seven. The installed trigger route and elapsed time
  remain unmeasured. [Trigger rearm](TIMER_PIN_SIGNAL_FLOW_REVIEW.md#how-the-trigger-is-rearmed) · [Nested callback replay](TIMER_PIN_SIGNAL_FLOW_REVIEW.md#when-tc0-completes-during-a-tc2-callback)
- **A configuration byte can raise a small pump timer request at 3,200 RPM.**
  The flag is zero in the image's defaults. With it set through a supplied
  saved configuration block, two ordinary input combinations that produced
  stretch values of 13 and 308 both produced 410 at a captured RPM word of
  3,200. At 3,199 the original values were retained. The installed flag and
  waveform remain unverified.
  [Ordinary timer admission](CONTROL_AXIS_CLAMP_REVIEW.md#admission-from-ordinary-settings-and-captured-rpm)
- **The RPM setting changes two decisions at different boundaries.**
  At the configured limit the CAN-fuel calculation drops its upper-range
  term. With TC0 idle, the firmware can still write the pump timer at
  equality. One RPM above the limit the traced timer path skips the write.
  Actual ECM and pump behavior remain unverified.
  [RPM thresholds and original writes](CONTROL_AXIS_CLAMP_REVIEW.md#two-comparisons-use-the-rpm-limit-setting)
- **Backdown has history.** The automatic writer compares current values
  with prior samples, takes the larger of two independently enabled
  candidates, and caps that result at 80. The iQuad profile lists a 0–100
  range. With both candidates at 4%, the replay reduces the pump timer
  request by 4%. Turning both settings off leaves the previous reduction
  in use until the next control-count multiple of 250. Actual time and
  pump response remain unmeasured.
  [Defuel settings and timer replay](BACKDOWN_STRETCH_REVIEW.md#from-the-defuel-settings-to-the-pump-timer)

### Ignition, cooldown and controller setup

- **An unlisted EGT offset can change the cooldown decision.**
  AID 10 changes the working offset applied to the AD4 sample. The new
  offset takes effect on the next ADC pass and moves through the 32-sample
  filter. At a target of 351, the same ADC code and sample history give an
  average of 351 or 352. The firmware clears PA24 after the short timer in
  the first case and keeps it commanded on in the second. AID 10's own
  response can still carry its startup byte.
  [Cooldown replay](TURBO_TIMER_STATE_REVIEW.md#when-the-unlisted-ad4-offset-changes-cooldown) · [Hidden-setting readbacks](TUNE_FILE_IMPORT_REVIEW.md#working-values-and-readback-for-the-five-unlisted-ids)
- **An output state can advance before a transfer starts in the model.**
  The SPI output routine discards the transfer helper's immediate result
  on selected branches. A scripted change in readiness between two reads
  advances the original state code with no PDC programming writes. Whether
  the real device can see that sequence depends on status ownership and
  scheduling.
  [SPI output state](SPI_STATE_MACHINE_REVIEW.md#conditional-progress-despite-a-failed-transfer-helper)
- **A key-state transition can restart controller setup before app serial is ready.**
  The firmware re-enables TC2 before configuring the CAN controller. With
  SPI held unready in the replay, the original TC2 callback expires and
  setup requests an MCU reset before reaching USART initialization.
  The board's PA28 route, physical reset behavior and elapsed time remain open.
  [Original timeout path](SPI_INITIALIZATION_REVIEW.md#what-happens-when-spi-stays-unready-after-a-key-state-change)
- **A receive flag controls the transmit-side pin step.** After loading
  the transmit descriptor, the firmware can use completion of an earlier
  receive to clear PA9. A new receive can delay that action. The software
  suggests PA9 is wired to the CAN controller's transmit-request pin.
  The physical connection and timing remain open.
  [SPI status ownership](SPI_STATUS_OWNERSHIP_REVIEW.md)
- **One cooldown branch skips the usual pedal and RPM exit checks.**
  The normal branch exits when the pedal word is nonzero or RPM drops to
  zero. A separate input-and-CAN latch selects a path that keeps checking
  the long timer. Its installed purpose and the circuit driven by PA24
  remain open. [Cooldown state](TURBO_TIMER_STATE_REVIEW.md)
- **EGT cooldown uses the previous average before polling the ADC.**
  At short-timer expiry, the replay cleared PA24 when the stored EGT was
  still at the target, even with a warmer sample ready for the ADC poll.
  Processing that sample one iteration earlier kept PA24 commanded set.
  Actual ignition voltage and elapsed time remain unmeasured.
  [EGT ordering replay](TURBO_TIMER_STATE_REVIEW.md#which-egt-sample-can-keep-cooldown-active)

The software results above come from static traces and controlled original-byte
emulation. The [hardware checklist](HARDWARE_VALIDATION.md) links each open
board and bus question to an observation that can settle it.
