# Configured ratio scorer at `0x46D0`

This bounded review uses only the 32,000-byte V2.8.4HF image with SHA-256
`1ae519ba6194e8f7bdaaa94333a83a9e6fda3b0563f87f7d48383b37288c1780`.
The [bounded Thumb decode](../audit/data/drivetrain_score_binaryninja.json)
covers `0x46D0` through its return at `0x478E`; literal words begin at `0x4790`.
The [original-byte execution artifact](../audit/data/drivetrain_score_emulation.json)
records the table values, initialization bytes, inputs, every candidate's full
converted integer, the stored byte, selected code and returned score. No
controller, peripheral, live input range or engine effect was measured.

## Data and call path

`0x50F0` calls the routine at `0x55AC` with R0 loaded from word `0x2005EC`
and R1 retaining byte `0x2005D7`. The caller stores its R0 return byte at
`0x200BCE`. The routine also writes its chosen code to `0x200BD0`; R4–R7 and
SP are restored. If the R1 byte is zero, it writes `0xF2` to `0x200BD0` and
returns 100 without visiting a candidate.

The firmware table at `0x9F88` has three 28-byte rows. Their candidate counts
are 4, 5 and 6, followed by binary32 ratios:

| Selector `0x2006E6` | Candidate ratios (approximate decimal display) |
|---:|---|
| 0 | 2.45, 1.45, 1.00, 0.69 |
| 1 | 5.61, 3.04, 1.67, 1.00, 0.75 |
| 2 | 5.63, 3.38, 2.04, 1.39, 1.00, 0.73 |

Five more binary32 coefficients at `0x9FDC`, selected by byte `0x2006E7`,
are approximately 3.73, 4.10, 1.00, 3.54 and 3.55. The exact bit patterns
are in the artifact. Startup's initialized-RAM template sets the two selector
bytes to 0 and 4, followed by binary32 `95.6` at `0x2006E8`. The AID 226
write case at `0x66AC` accepts a new first selector only below 3, a second
only below 5, and a word-derived binary32 circumference only when its
binary64 comparison exceeds the constant with bit pattern 1, the smallest
positive binary64 subnormal. For the unsigned word divided by ten, that
means any positive input word passes. This establishes bounds on the
identified handler. [AID 226 handler](REMAINING_AID_UPDATE_REVIEW.md)
The [profile reference](AID_REFERENCE.md) lists 95.7–120.9 inches for AID
226. The image initializes 95.6 and this handler has no corresponding
120.9 upper bound.

The executed instruction sequence multiplies a row ratio, selected coefficient,
R1's low byte and binary32 `1056.0`. It divides the product of R0 and the
word at `0x2006E8` by that value, subtracts 1.0, multiplies by 100.0, clears
the sign bit, and converts binary64 to signed 32-bit integer. In compact form,
ignoring intermediate binary32 rounding:

```text
candidate = int(abs(100 * ((R0 * circumference)
              / (R1_low_byte * row_ratio * selected_coefficient * 1056) - 1)))
```

The coefficients are consistent with transmission and axle ratios, and 1056
converts miles per hour to inches per minute. The source trace identifies
R0 as the same captured RPM that feeds AID 78 and R1 as the same corrected
vehicle speed that feeds AID 8. The return byte feeds AID 40 **Transmission
Slip**, the selected code feeds AID 32 **Current Gear**, and a stateful
threshold helper feeds AID 39 **Torque Converter Lock**. The calculations establish what
the gauges report. Installed drivetrain accuracy remains unmeasured.
[Truck signal trace](CAPTURE_SIGNAL_FLOW_REVIEW.md#what-the-control-loop-uses)

## Confirmed byte truncation in the offline path

At `0x476C`, each converted signed score is stored to an 8-bit stack cell.
At `0x4770`–`0x4776`, that **byte** is compared with R7, initially 100, and
the minimum byte becomes the return score. The selection code is candidate
index plus one for indexes 0–3 and plus two for indexes 4–5.

With startup selectors (0, 4), binary32 circumference 95.6, R0=1200 and
R1=5, the original-byte emulator records full candidate integers
149, 322, **512**, and 787. Their stored bytes are 149, 66, **0**, and 19.
The routine therefore returns **0** and selects code 3, even though none of
the full scores is zero. A second sample, R0=500 and R1=1, records full
scores 420, 779, 1175 and 1747; the 779 score becomes byte 11 and wins.
These demonstrate truncation in the callable routine and the source trace
connects the score to the iQuad responses. Installed combinations of
RPM and vehicle speed remain unmeasured.

The arithmetic inherits the [software floating point review's](SOFT_FLOAT_REVIEW.md)
exceptional-value limitations. This review probes a small set of finite inputs
and does not prove all possible selectors, RAM mutation paths or caller states.

## Why the lock and gear readbacks can disagree

The original capture-to-response replay first runs the reset path, then
supplies completed RXB0 RPM and RXB1 wheel-speed records after their
original DMA descriptors. With the image's default ratio selectors and
1,200 captured RPM, the first wheel-speed record yields corrected speed 5.
The original scorer selects code 3 from candidate 512 after its narrowing to
zero. The ordinary control path writes the zero slip score and arms the
converter-lock timer. The original AID reader returns the staged values.

The same score holds while the harness supplies 20,001 TC2 callbacks. On
callback 20,002 the original IRQ handler sets `0x200AD8`. The outgoing
response remains zero until the next foreground call reads the expiry.
That call writes the **Torque Converter Lock** response as 1. The next
wheel-speed record yields corrected speed 6 and no candidate beats the
initial score of 100. In that branch the previous gear code is retained,
the converter response becomes zero, and the same foreground path asks to
reset the timer. The speed-zero branch separately stores gear code `0xF2`.

| Replay state | Speed AID 8 | Gear AID 32 | Lock AID 39 | Slip AID 40 |
| --- | ---: | ---: | ---: | ---: |
| Corrected speed 5, before expiry | 5 | 3 | 0 | 0 |
| Timer expires, before foreground refresh | 5 | 3 | 0 | 0 |
| After foreground uses the expiry | 5 | 3 | 1 | 0 |
| Corrected speed 6, no candidate below 100 | 6 | 3 | 0 | 100 |

With the provisional TC2 compare period, 20,002 regularly delivered callbacks
correspond to approximately two seconds, plus the wait for the next
foreground update. This reports a timer computed from the ratio-fit score.
The replay supplies callback arrivals and ordinary completed records. It
does not measure the converter, actual cadence or app formatting of the
raw values. The threshold helper, call tail and TC2 expiry slice total
45 instruction starts with matching fresh Binary Ninja and byte-verified IDA
boundaries. [Original-byte readbacks](../audit/data/drivetrain_readback.json) · [TC2 counter](TC2_CALLBACK_REVIEW.md#counter-and-flag-transitions) · [Conditional clock](TIMER_PIN_SIGNAL_FLOW_REVIEW.md#what-the-compare-value-means)

## What changes first after a tire-circumference update

A separate replay sends a complete ordinary variable-width AID 226 value
through the original completed-buffer, CRC and handler path. AID 226 is
the only in-table variable-width ID with a staging pointer and non-default
update handler in V2.8.4HF. It has no table-2 response pointer. The original
handler writes the new coefficient before scoring that foreground cycle.
The stored speed byte still comes from the last capture. The next matching
speed record runs the original conversion with the new coefficient.
[Variable-width map](FRAME_READER_REVIEW.md#local-contracts) · [AID 226 handler](REMAINING_AID_UPDATE_REVIEW.md#aid-226-configuration-and-floating-coefficient)

| Sequence at the same supplied 1,200 RPM | Speed AID 8 | Gear AID 32 | Lock AID 39 | Slip AID 40 |
| --- | ---: | ---: | ---: | ---: |
| Before the update | 58 | 4 | 0 | 23 |
| After the 120.9-inch update, before a new speed record | 58 | 4 | 3 | 3 |
| After a new record with the same speed bytes | 74 | 4 | 0 | 24 |

At the intermediate step the raw lock response is 3 because the score is
below six and the timer has yet to expire. The helper returns the score in
that state. The 95.7-inch comparison returns speed 58 and slip 23 at all
three points for the supplied input. [Original reader evidence](../audit/data/drivetrain_readback.json) · [Lock helper](CONTROL_HELPER_REVIEW.md#three-byte-threshold-state-at-0x4698)

### What iQuad does with the value

In the reviewed iQuad Android 2.1.0 APK, the native receive walker stores one
value byte for AID 39. Its JNI getter returns this slot as a four-byte
array. The V2 Dodge profile selects formatter 1, which uses
`AVBooleanFormatter.dataFromAV`. That method tests whether the four-byte
value is zero. A stored `03 00 00 00` sets flag 2, as does `01 00 00 00`.
Both dashboard layouts select the on icon for flag 2. Therefore, once the
app receives and refreshes that value, the raw 3 selects the same icon as
raw 1. This is a static app trace. Actual delivery and whether a transient
value lasts long enough to reach the display remain unmeasured.
[V2 Dodge profile](../vehicles/vehicle_v2_dodge9802.json) · [App identity and decode](TUNE_FILE_IMPORT_REVIEW.md#check-the-evidence-offline) · [Formatter and JNI landmarks](../audit/data/iquad_lock_readback.json)

## What the iQuad circumference setting actually sends

The **Drive Train Info** screen is in Settings. When the user exits that
screen using Back, `DriveTrainInfoActivity.onKeyDown` requests a write of
AID 226. `MainActivity$1.handleMessage` calls
`BluetoothChatService.writeSettingAIDtoDevice` if connected. The service
reads the saved circumference and sends the profile's two option values
through formatter 8, `AVDriveTrainInfoFormatter`. This setting is outside
the normal Custom Tuning import path. Connection setup can also resend the
saved value before activating the tune. [V2 Dodge profile](../vehicles/vehicle_v2_dodge9802.json) · [Settings and tune activation](TUNE_FILE_IMPORT_REVIEW.md#where-the-other-values-come-from)

The formatter parses the circumference as a binary32 float, widens it to
binary64, multiplies by 10 and truncates to an integer. Of the 253 exact
one-decimal strings from 95.7 through 120.9, 101 encode one tenth below
the displayed number. A Java reproduction of those operations matches the
artifact across the full range. For example, 95.7 encodes 956, 100.1 encodes
1000, and 120.9 encodes 1209.

The six formatter bytes carry count 6, transmission, axle ratio, the two
little-endian circumference bytes and a final vehicle-selection byte that
defaults to zero on this path. The app caches that value through JNI and
queues the AID for a type-0 write with acknowledgement. In the exact
arm64-v8a native library, `setAID` starts at `0x4069B8` and the variable-slot
copy is at `0x406A88..0x406A98`. The message-data builder starts at `0x4063BC`,
obtains the variable width from the slot's first byte at `0x4064EC`, and
copies that many bytes from the slot including the count. Matching entry
points and the variable-slot path were checked in the other three APK
architectures. The app and Bluetooth delivery were not exercised.
[Native and formatter landmarks](../audit/data/iquad_drivetrain_formatter.json)

Four original firmware replays admit the six-byte value. They stage an
AID-only acknowledgement through the original USART descriptor. With
No Selection for both selectors, the profile sends 100 for each. The
module retains the previous selectors and still applies the circumference.
There is no separate AID 226 response slot for reading back the accepted
fields. The acknowledgement has the same value for all four cases.

For a supplied 1,200 RPM and the same low-speed CAN record, the app's
encoded 956 and an exact encoded 957 give different gauge values after the
next speed capture. The intermediate speed byte still holds the prior value.

| Setting used in the replay | Stored circumference | Speed AID 8 | Gear AID 32 | Slip AID 40 |
| --- | ---: | ---: | ---: | ---: |
| App formatter given 95.7 | 95.6 in | 4 mph | 242 | 100 |
| Exact 957 comparison | 95.7 in | 5 mph | 3 | 0 |

Gear 242 is the raw response carried into the replayed decision, where
no candidate byte beats the initial score of 100. In the 957 comparison a
candidate score of 512 narrows to zero and selects gear code 3. These are
firmware gauge calculations under supplied inputs. Road speed, physical
gear and the app's live display were not measured.
[Original update, acknowledgement and gauge evidence](../audit/data/iquad_drivetrain_setting.json)

## Reproduction

```text
PYTHONPATH=<Binary Ninja Python path> python audit/tools/decode_image_ranges.py firmware_v2.8.4HF.bin --ranges 0x46d0:0x4790:thumb2 --output audit/data/drivetrain_score_binaryninja.json
uv run --with unicorn==2.1.4 python audit/tools/audit_drivetrain_score.py firmware_v2.8.4HF.bin --output audit/data/drivetrain_score_emulation.json
uv run --with unicorn==2.1.4 python audit/tools/emulate_drivetrain_readback.py firmware_v2.8.4HF.bin --output audit/data/drivetrain_readback.json --json
uv run --with unicorn==2.1.4 python audit/tools/emulate_iquad_drivetrain_setting.py firmware_v2.8.4HF.bin --output audit/data/iquad_drivetrain_setting.json --json
python -m unittest discover -s tests -t .
```

The scorer script rejects a different image hash and maps no peripherals.
The readback script uses supplied peripheral state in memory. Binary
Ninja's selected Thumb decoder accepts a superset of ARMv4T; the decoded
instruction mode and bounds are explicit hypotheses corroborated on these
visited paths by original-byte execution.
