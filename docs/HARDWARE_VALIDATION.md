# Hardware evidence still needed

The offline results apply to the 32,000-byte V2.8.4HF application image
identified on the [start page](../README.md). They identify MCU pins,
controller setup and firmware data flow. The hardware checks below are
open. They use an unpowered board for tracing and passive observations
on a working installation for signal timing. The reported key-on unit
stays disconnected from the truck during this work.
[Reported V2.2 board](BOARD_V2_2_COMPONENTS.md) · [Vendor instructions, pages 2 and 12](https://www.thoroughbreddiesel.com/assets/1/pdf/quadzilla-98-02-adrenaline-install.pdf#page=2) · [Vendor troubleshooting](https://quadzillapower.com/troubleshoot/)

## Unpowered board

| Question | Observation to record | What the result can settle |
|---|---|---|
| Which components and oscillators are on this revision? | Both board faces, connector orientation, U1–U3, U7–U11 and both crystal markings. Trace the oscillator pads to their associated IC. | Separate the MCU clock from the reported 16 MHz CAN oscillator. Confirm package and markings before using a pin number or nominal clock. [Board record](BOARD_V2_2_COMPONENTS.md) |
| Which MCU signals control the CAN interface? | Trace U2 CS to PA11, U2 RX0BF/RX1BF to the candidate PA3/PA4 nets, U2 INT to the candidate PA2 net and U2 TX2RTS to the candidate PA9 net. Follow transceiver connections through protection and the harness. | Establish or reject each physical route independently. The reviewed PIO and SPI behavior supplies hypotheses for the nets. [MCU and controller pin evidence](SPI_STATUS_OWNERSHIP_REVIEW.md#what-the-pins-suggest) |
| Which signals reach the pump-wire tap? | Trace the PA30 input and PA0/PA15 outputs through their separate protection and driver stages, including components between each stage and the connector. | Identify the trigger pickup, the primary output route and any separate load for the second output. The firmware alone establishes timing at the MCU pads. [Timer and pin review](TIMER_PIN_SIGNAL_FLOW_REVIEW.md) |
| How do the analog inputs connect? | Trace the thermocouple amplifier output toward AD4, the unidentified AD3 and AD5 nets and the inputs leading to AD6 and AD7. Record intervening resistors, filters and part markings. | Establish sensor-to-ADC identity and the board side of the boost, EGT, fuel-pressure and transmission-temperature paths. Conversion gain and calibration need additional evidence. [ADC signal review](VEHICLE_SENSOR_SOURCES_REVIEW.md) |
| What connects the ignition and cooldown circuits? | Map the switched-ignition and battery connector pins through the harness and board. Trace PA28, PA24 and PA25 through any series resistors, drivers and protection. If a matching working board is available, compare equivalent unpowered resistance and diode-mode readings with the connector in the same orientation. | A low-resistance path unique to the failed board would narrow the fault to a conductive path through the module. Equal static readings leave driver behavior and control state open. The conduction path and failed component are separate findings. [Cooldown and key-on notes](TURBO_TIMER_STATE_REVIEW.md#relation-to-the-key-on-symptom) |

## Passive observations on a working installation

| Question | Observation to retain | How to interpret it |
|---|---|---|
| Which data-link traffic does the module actually use? | Timestamped CAN capture with identifier format, ID, DLC and payload. If paired with an SPI trace, retain CS, SCK and RX0BF/RX1BF on the same time base. | Check whether the wire rate matches 250 kbit/s, which normal frames enter each buffer, and whether the configured `0x100` record appears. A bus-only capture can show a repeated ID. Correlation with U2's SPI load and request establishes which frames this module actually stages and requests. [Receive filters](SPI_CAN_CONTROLLER_REVIEW.md#which-frames-reach-each-parser) · [Signal flow](CAPTURE_SIGNAL_FLOW_REVIEW.md#what-goes-back-toward-the-truck) |
| Which event releases the receive and transmit pins? | Align both buffer-full edges with the end of the `92` or `94` read, the subsequent Bit Modify command, the nine-byte TXB2 load and the PA9 edge. | Compare automatic versus explicit receive clear. Check whether PA9 falls after chip-select release on the load; a flag or descriptor alone does not demonstrate that the SPI transmission finished. [Shared SPI status](SPI_STATUS_OWNERSHIP_REVIEW.md) · [Microchip MCP2515 datasheet, section 12.4](https://ww1.microchip.com/downloads/en/DeviceDoc/MCP2515-Family-Data-Sheet-DS20001801K.pdf#page=65) |
| How do the module's two timer outputs relate to the pump signal? | Aligned traces of PA30, PA0, PA15 and the verified harness signal using instrumentation appropriate to the circuit. Keep actual widths and trigger times with the recorded clock. | Check the predicted order and the approximate microseconds-per-stretch-unit relationship at PA0. PA15's conditional approximately 400 µs pulse is a separate prediction. A pump-side trace is required to confirm connector behavior. [Timer waveform and clock assumptions](TIMER_PIN_SIGNAL_FLOW_REVIEW.md#what-the-compare-value-means) |
| Can working RAM retention explain an apparent setting save? | For each observation, distinguish an iQuad tune saved on the phone, a pin-only transition while the module remains powered, and a verified removal of module power. Record firmware build evidence and capture any normal app updates at reconnect if a separate authorized trace exists. | The replay demonstrates retention across the selected pin transition. A persistent setting after power loss needs evidence that distinguishes startup restore from the app sending it again. [Configuration replay](CONFIG_CHANGE_PERSISTENCE_REVIEW.md) · [App activation](TUNE_FILE_IMPORT_REVIEW.md) |

Use one row per observation. Record the board revision, connector orientation,
vehicle year and engine, firmware identification and how it was obtained,
power/key state, date, units, instrument settings and artifact path.
An observation can support one claim without resolving the adjacent path.
