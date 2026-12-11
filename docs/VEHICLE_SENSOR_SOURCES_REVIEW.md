# Analog inputs behind the iQuad gauges

In the V2.8.4HF image, the iQuad EGT value and the first automatic backdown
calculation use the same filtered ADC channel. Another ADC channel selects
both the analog boost lookup page and whether the CAN-derived oil-pressure
gauge uses a filter. The signal connected to that second ADC input remains
open. The [vehicle notes](VEHICLE_INTEGRATION.md) track hardware questions
separately from verified software behavior.

## ADC channels and their consumers

The pin numbers below are from the AT91SAM7S64 64-lead/64-pad pin table.
They identify the chip pins. The board circuits leading to those pins have
not been traced. [Atmel SAM7S64 pinout, table 4-1](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=10)

| ADC input | Firmware source and consumer | V2 Dodge display |
| --- | --- | --- |
| **AD4, pin 3** | The table converts the ADC code, adds an offset written by AID 10, and uses a 32-sample average at `0x2008A8`. Main control copies the low 16 bits at `0x543E/0x5442`. The same word also feeds the first backdown calculation and the temperature comparison in the turbo-timer path. | AID 75 **EGT**, °F. The reported U8 AD597A is a candidate source. |
| **AD5, pin 4** | Two pages of a signed-byte lookup table feed averaged word `0x2008A4`. Main control adds it to the scaled CAN boost byte at `0x519E`. | AID 1 **Boost Pressure**, PSI. The path combines an ADC contribution with a CAN contribution. Which board signal feeds AD5 remains open. |
| **AD6, pin 5** | The firmware uses ADC code divided by eight as an index into a 0–100 table, then averages into `0x2008B0`. It copies the low byte at `0x552E`. | AID 0 **Fuel Pressure**, PSI. The label identifies the software response. The exact sensor and calibration remain open. |
| **AD7, pin 6** | The table descends from 300 to 104. ADC codes 624 and above use a constant 100. The 32-sample result at `0x2008AC` is copied low byte first at `0x5536/0x553A`. | AID 76 **Transmission Temperature**, °F. The display path and lookup direction are established. |

[ADC lookup and averaging](ADC_PIPELINE_REVIEW.md) · [Response stores](CONTROL_RESPONSE_ARITHMETIC_REVIEW.md#response-stores) · [Backdown inputs](BACKDOWN_STRETCH_REVIEW.md#two-backdown-candidates-at-0x499c) · [Turbo-timer fields](COMPOUND_AID_UPDATE_REVIEW.md) · [Startup comparison](INITIAL_STATE_CONFIG_REVIEW.md)

The channel-4 table starts at 32 and tops out at 1,832 before the extra
offset and averaging. This fits the gauge's Fahrenheit scale. Analog
Devices specifies a nominal 10 mV/°C output for the AD597 with Type K
thermocouples. That supports U8 as the EGT front-end candidate on the
reported V2.2 board. The intermediate gain, reference voltage and
connection to AD4 still need board evidence.
[AD597 datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/AD596_597.pdf#page=4) · [V2.2 board report](BOARD_V2_2_COMPONENTS.md)

## One ADC threshold has two effects

When channel 3 is ready, the ADC routine sets `0x200AFE` to 0 below ADC
code 676 and to 1 at or above 676. On this MCU, AD3 shares the PA20
pad, pin 16. That byte selects the AD5 lookup page and controls the
oil-pressure response path at `0x5564..0x557E`. Page 0 directly publishes
the captured oil-pressure byte. Page 1 feeds the same byte through a second
32-sample filter. The reviewed CAN boost parser also checks this byte
for its optional offset adjustment. There is no established conversion
from the AD3 threshold to a physical switch state or voltage.
[ADC and page flag](ADC_PIPELINE_REVIEW.md#cycle-entry-0x4214) · [Oil-pressure filter](CONTROL_RESPONSE_ARITHMETIC_REVIEW.md#second-floating-ratio-and-byte-filter-branch) · [CAN boost arithmetic](CAPTURE_SIGNAL_FLOW_REVIEW.md#what-the-control-loop-uses)

Eight original control cycles compare ADC3 codes 675 and 676 with two
channel-4 offsets, both starting page values and a matching steady
averaging history for the four analog channels. The test supplies an oil capture value of 80
and a zero-filled oil filter. When AD3 selects page 1, oil readback is
2 on the first update, which is `floor(80/32)`. With that same captured
oil value, page 0 reports 80. For the fixed AD5 sample of 640 the boost
response changes from 66 to 63. Adding 20 to the AD4 offset changes both
EGT and the backdown input from 1,055 to 1,075.
[Eight original-byte cases](../audit/data/vehicle_sensor_sources.json)

The runs execute the original ADC routine, control cycle and response
reader. They use supplied ADC values and seeded filter history. Response
numbers establish the software paths under those conditions. No sensor
voltage, oil-pressure transient, installed calibration or truck response
was measured.

```sh
uv run --with unicorn==2.1.4 python audit/tools/emulate_vehicle_sensor_sources.py firmware_v2.8.4HF.bin --output audit/data/vehicle_sensor_sources.json --json
```
