# How the cooldown mode is scheduled

Quadzilla documents a TurboGuard mode that can keep the truck running after
key-off. The iQuad instructions offer a timed mode and an EGT mode.
In the exact V2.8.4HF application, the matching foreground state sets a
GPIO output, continues the control loop while its exit tests permit, and
clears the output on exit. The image identifies the MCU pads and software
conditions. The driver circuit and connection to the ignition feed remain open.
[Quadzilla product description](https://quadzillapower.com/1998-5-2002-dodge-5-9l-cummins-adrenaline-kit/) · [iQuad instructions, page 10](https://quadzillapower.com/content/Forms/Instructions/iQuad_Instructions.pdf#page=10)

## From the setting to the output

AID 152 stores the enable bit at `0x2006DF`, the timed-mode bit at
`0x2006DE` and its 16-bit value at `0x2006E0`. In ordinary state 1, PA28
low permits continued normal control. With PA28 high, the path checks the
setting. PA28 is an ignition-sense candidate based on the state changes.
PA24 is the candidate keep-running command based on the output writes.
The board connections and polarity at the harness remain unverified.
[AID handler](COMPOUND_AID_UPDATE_REVIEW.md) · [Main dispatcher](MAIN_LOOP_STATE_REVIEW.md#dispatcher-and-state-bytes) · [Atmel pinout, table 4-1](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=10)

| Branch | Verified instruction behavior |
| --- | --- |
| Timed mode enabled | State 1 loads the long counter limit with the setting multiplied by 10,000, clears expiry, enables the counter and changes to state 2. At the nominal 100 µs timer period, that is approximately one second per unit of the setting, conditional on one callback per compare. |
| EGT mode enabled | State 1 saves the configured EGT target, starts state 2 and loads a long counter limit of 6,000,000. At the same nominal cadence that is about ten minutes in this image. The older Pulse V2 manual describes 15 minutes. [Pulse V2 instructions, page 7](https://www.dieselbombers.com/attachments/24-valve-2nd-gen-dodge-cummins-98-5-02-89/fix-my-speedo-100761/pulse_instructions_12_10-25298d1345088347#page=7) |
| Normal state 2 | It commands PA25 clear at `0x79B0`, then PA24 set at `0x79B6`. In timed mode it continues the normal control cycle while the long expiry is clear, the pedal word is zero and captured RPM is nonzero. The EGT mode can also exit when its short timer expires. An above-target EGT clears that short expiry. |
| Exit from state 2 | At `0x7A06` it commands PA24 clear and changes to state 3. The bounded original-code cases reach this transition on timer expiry, nonzero pedal, zero RPM or the expired EGT short timer at or below target. |
| Separate latch branch | If the PA17-derived status byte and the RXB1 latch are both set, state 1 can load a fixed limit of 100,000 before consulting the normal enable bits. Within state 2 that predicate selects a branch that still checks long expiry and skips the ordinary pedal and RPM tests. The installed role of the CAN message that sets the latch remains unknown. |

The TC2 callback sets long expiry when the count **before** its increment
exceeds the configured limit. From zero, the branch fires on call
`limit + 2`, assuming no other reset or writer. The EGT condition uses
a different short counter with a prior-count condition of 4,001 or more,
about 0.4 seconds at one callback per compare. The actual elapsed time
requires interrupt and clock evidence. [TC2 counter rules](TC2_CALLBACK_REVIEW.md#counter-and-flag-transitions) · [Conditional 100 µs hardware period](TIMER_PIN_SIGNAL_FLOW_REVIEW.md#what-the-compare-value-means)

## Which EGT sample can keep cooldown active

In state 2, `0x79B6` first commands PA24 set. On the normal branch,
`0x79C0..0x79C8` compares the saved target with the most recently stored EGT
average. If the average is above target, the routine requests a short-counter
reset and clears its active and expiry bytes at `0x79D2..0x79DA`. If the average
is at or below target, `0x79CC` enables the short counter. The decision to keep
running can then call control, where the ADC routine can store a new average.
An exit through `0x7A06` clears PA24 before that iteration reaches ADC polling.

An original-byte replay applies a completed iQuad AID 152 update with a
target of 351, runs the ordinary RXB0 RPM path and supplies an AD4 average
history at 362. PA28 high enters state 2. State 2 starts one iteration with
the average still at 362. The ADC call during that iteration brings the
average down to 351. The following iteration sees equality and enables
the short counter. The original TC2 callback, entered through the IRQ
wrapper, writes the expiry byte on callback 4,002 from the reset. Two
otherwise matching schedules then give different PA24 commands.

| When the same warmer ADC sample is available | EGT average seen by the expiry decision | Result in the replay |
| --- | ---: | --- |
| First available at the dispatcher iteration after expiry | 351 | PA24 set then clear. State becomes 3 with zero ADC calls in that iteration. |
| Sample processed by the prior control iteration | 362 | PA24 stays commanded set. State stays 2 and the hot branch clears the short expiry. |

This is one way the ordering of ADC polling and timer updates affects the
cooldown decision. The sample history, completed receive data, peripheral
readiness and callback arrivals are supplied. PC and instruction lengths
match for 98 starts across the ADC, state-2 and short-counter slices in a
fresh Binary Ninja decode and the byte-verified IDA export. The experiment
does not measure EGT response, ignition voltage or elapsed hold time.
[Original-byte replay](../audit/data/egt_cooldown.json) · [ADC gate timing](ADC_PIPELINE_REVIEW.md#when-the-rolling-averages-take-a-sample)

## When the unlisted AD4 offset changes cooldown

AID 10 changes the byte added to the AD4 lookup result. Two original-byte
runs use the same AID 152 EGT target of 351, captured RPM of 800, 32-sample
starting history of 362, and next AD4 code of zero. Only the AID 10 update
differs. The original ADC calculation gives a cold sample of 32 with offset
zero and 52 with offset 20. Integer averaging then gives 351 and 352.

| AID 10 offset | Stored EGT average | Short timer and PA24 after 4,002 supplied TC2 callbacks |
| ---: | ---: | --- |
| 0 | 351 | Equality enables the short timer. The callback records expiry. The next foreground iteration commands PA24 set then clear and enters state 3. |
| 20 | 352 | Above-target EGT leaves the short timer inactive. The next foreground iteration commands PA24 set and remains in state 2. |

The reviewed iQuad app excludes AID 10 from normal tune activation. The
experiment supplies its completed update in emulated memory and uses the
same ADC inputs and callback schedule in both cases. The table describes
MCU register commands. Physical output voltage, elapsed time and any
connection to the V2.2 board's reported fault remain open.
[Offset replay](../audit/data/egt_offset_cooldown.json) · [Tune import](TUNE_FILE_IMPORT_REVIEW.md)

## Relation to the key-on symptom

An intended cooldown command exists in the image. Its MCU output sequence
is established, including the clear command on exit. The owner's V2.2
module reportedly powers the key-on circuit while connected, and changing
MOSFETs did not resolve it. Quadzilla's troubleshooting page separately
lists key-out cluster illumination after a jump or charger event and
attributes that reported failure pattern to processor damage. The offline
evidence establishes neither which component failed on this module nor
whether its PA24 output is involved.
[Quadzilla troubleshooting](https://quadzillapower.com/troubleshoot/) · [Truck integration notes](VEHICLE_INTEGRATION.md)

## Reproduce the evidence

```sh
uv run --with unicorn==2.1.4 python audit/tools/emulate_turbo_timer_state.py firmware_v2.8.4HF.bin --output audit/data/turbo_timer_state.json --json
uv run --with unicorn==2.1.4 python audit/tools/emulate_egt_cooldown.py firmware_v2.8.4HF.bin --output audit/data/egt_cooldown.json --json
uv run --with unicorn==2.1.4 python audit/tools/emulate_egt_cooldown.py firmware_v2.8.4HF.bin --offset-setting --output audit/data/egt_offset_cooldown.json --json
```

The [replay](../audit/data/turbo_timer_state.json) records four entry cases,
eight state-2 decisions and two TC2 count-boundary calls. It runs original
dispatcher and callback instructions with supplied memory and pin state.
It records GPIO command writes as evidence of firmware intent. Those
writes do not establish relay or transistor conduction, key-circuit
voltage, or a specific root cause.
