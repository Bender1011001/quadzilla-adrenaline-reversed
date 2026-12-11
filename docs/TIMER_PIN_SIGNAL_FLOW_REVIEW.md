# From the stretch calculation to the MCU timer pins

V2.8.4HF configures two timer outputs at the MCU. TC0 drives PA0 and TC1
drives PA15 through the SAM7S64 peripheral multiplexer. The module can start
both channels from the same PA30 input callback. Main control writes the
calculated stretch compare value to TC0. The PCB and harness routes between
these pins and the VP44 remain open.
[Atmel SAM7S64 pin map, table 10-3](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=35)

## Which pin does what

| Pin or channel | Original code and register behavior |
| --- | --- |
| **PA30** | Startup configures it as a GPIO input and enables its input-change interrupt. Callback `0x7448` checks that PA30 reads low and byte `0x200788` is nonzero. If `0x200789` is also nonzero, it writes the enable-and-trigger command to TC1 at `0x746C`. It then sends the command to TC0 at `0x7470` and masks and clears the PIO interrupt source. |
| **PA0 / TC0 TIOA0** | PIO_BSR and PIO_PDR route peripheral B to PA0. Main control writes a new RC through `0x6FA0` when its control gates pass and TC0's `CLKSTA` reads clear. It publishes the admitted-write flag to `0x200788` at `0x53B0`. The PA30 callback can later use the flag to start the timer. The initializer has its own start command. |
| **PA15 / TC1 TIOA1** | The setup similarly routes peripheral B to PA15. The optional clamp branch publishes its flag to `0x200789` at `0x53A8`. The PA30 callback can then command TC1 before TC0. The TC1 completion callback disables the counter and conditionally writes `0x2583` to its RC. The second waveform's board load and purpose remain open. |
| **TC2** | The setup uses an internal clock and resets the counter on each RC compare. It leaves both TIOA compare actions disabled and does not hand PA26, the TIOA2 pad, to the timer. Its RC compare interrupt runs the reviewed software service callback. |

The PIO setup writes B-select mask `0x00088001` and handoff mask
`0x0008F861`. Both include bits 0 and 15. The GPIO setup leaves PA30 under
PIO control and enables its interrupt. The [pin setup](PIO_INTERRUPT_REVIEW.md#direct-setup-sequence-at-0x74e8),
[control flags](CONTROL_RESPONSE_ARITHMETIC_REVIEW.md) and
[timer callback](TC2_CALLBACK_REVIEW.md) reviews record the original-byte evidence.

## What the compare value means

TC0 and TC1 both use `TC_CMR = 0x000980C0`. That selects waveform mode,
up counting, the internal `MCK/2` clock, no external event, set TIOA
on the RA compare and clear it on RC. The RC compare stops and disables
the clock. A software trigger resets and starts the counter without directly
changing TIOA. With RA at 3, RC greater than 3 and no intervening event,
TIOA goes high at count 3 and low at RC. The startup RC value of 27
therefore gives 24 high ticks. [Atmel clock assignment](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=447) · [Atmel waveform mode, §33.6.5](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=469)

Main control calculates `24 × R6 + 3` for TC0. The RC field uses the low
16 bits. When the result fits, subtracting RA from RC leaves exactly 24
ticks per unit of R6. The two provisional MCU crystal interpretations
(18.400 MHz and 18.432 MHz) imply a timer clock of 23.986–24.027 MHz.
Each R6 unit is therefore approximately one microsecond at the MCU in the
uninterrupted, admitted and triggered case. An original control probe with
R6 = 1,700 writes RC = 40,803, giving a calculated 40,800 high ticks, about
1.70 ms. A separate probe reaches the optional cap at R6 = 2,730, with
RC = 65,523 inside the hardware's 16-bit field. The connector pulse and
any changes through the board's output circuitry remain unmeasured.
[Clock derivation](STARTUP_VECTOR_CLOCK_REVIEW.md) · [Original TC0 probes](../audit/data/control_timer_tail_emulation.json) · [Atmel TC_RC register](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=475)

If TC1's conditional callback write to `0x2583` takes effect and a later
trigger runs that count, the same arithmetic gives 9,600 high ticks on
PA15, approximately 400 µs. The code does not establish what the board
does with PA15. [TC1 callback results](../audit/data/timer_setup_emulation.json)

The distinct TC2 mode `0xC000` uses the same provisional clock with
RC `0x963` (2,403 ticks), which implies a hardware compare period of
100.01–100.18 µs. Actual ISR invocation and time spent in it depend on
interrupt delivery, masking and priorities.
[Timer setup](TIMER_SETUP_REVIEW.md) · [TC2 callback](TC2_CALLBACK_REVIEW.md)

## How the trigger is rearmed

When the original PA30 callback starts TC0 at `0x7470`, it masks AIC
source 2 and clears its pending flag. The later TC0 completion callback
at `0x6C48` disables TC0 and sets the active and reset bytes for the
separate counter at `0x200770`. TC2 consumes the reset on its next call.
With a prior count of 6, it increments to 7 and reads back the source-2
mask bit. It issues an enable command if the bit remains clear. The
command is an observed CPU store; the replay models the corresponding
AIC mask update so TC2 can finish.

In the replay, the PIO and TC0 callbacks enter through the original IRQ
wrapper. TC2 re-enables source 2 on its seventh supplied callback after
the completion. The comparison with the same PIO trigger and eight TC2
callbacks but no TC0 completion remains masked. With the provisional
TC2 period, seven regularly delivered callbacks correspond to about
0.70 ms from the completion, with unknown phase to the first callback
and unmeasured interrupt delay.
[Original callback chain](../audit/data/pump_trigger_rearm.json) · [Compare period](#what-the-compare-value-means)

The rearm also clears byte `0x200ADD` and resets its age counter
`0x200780`. The same TC2 call then increments that counter to 1.
In the uninterrupted test sequence the age flag first rises on TC2 call
1,008 after the supplied TC0 completion, 1,001 further callbacks after
the rearm. The foreground can use this aged flag at `0x5396` to set the
rearm-active byte after a successful TC0 compare write. That is a separate
source of the active byte from TC0 completion. Its influence under live
foreground and interrupt interleavings remains open.
[TC2 counter review](TC2_CALLBACK_REVIEW.md#counter-and-flag-transitions) · [Foreground timer condition](CONTROL_RETENTION_BRANCH_REVIEW.md#optional-timer-paths)

## When TC0 completes during a TC2 callback

The firmware configures TC0 IRQ source 12 at priority 6 and TC2 source 14
at priority 5. The IRQ wrapper unmasks interrupts in Supervisor mode before
calling the handler. With those sources enabled, the AIC priority rules
permit a TC0 completion to preempt TC2. An equal-priority source must
wait until the current handler acknowledges the interrupt.
[Timer source setup](TIMER_SETUP_REVIEW.md) · [Original IRQ frame](ARM_EXCEPTION_FRAME_REVIEW.md#callback-entry-and-return) · [Atmel priority and nesting rules, §23.7.3](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=168)

The original-byte replay first runs the PA30 trigger callback, then places
the higher-priority completion at two instruction boundaries within TC2.
Both runs return from TC0 to the interrupted Thumb instruction and then
from TC2 to the dispatcher. Each preserves the supplied registers and
acknowledges TC0 before TC2. The two runs use 24 bytes below the IRQ stack
top and 60 below the interrupted foreground Supervisor SP.

| TC0 completion supplied | When TC2 first counts the rearm interval | First later TC2 callback that enables PA30 IRQ |
| --- | --- | ---: |
| Before TC2 reads the reset byte at `0x6DA4` | In the interrupted TC2 callback | 6 |
| At `0x6DB2`, after TC2 has loaded and tested the old active byte | In the next TC2 callback | 7 |

The host models the AIC priority decision, vector response and mask bits.
Original code performs both ARM exception entries and returns and all
timer and GPIO callbacks. A fresh Binary Ninja decode and the byte-verified
IDA export agree on 57 instruction boundaries across the wrapper and the
two timer slices. No pin transitions, IRQ delivery delays or
maximum stack depth across other schedules were measured.
[Nested original-byte replay](../audit/data/nested_timer_irq.json)

```sh
uv run --with unicorn==2.1.4 python audit/tools/emulate_pump_trigger_rearm.py firmware_v2.8.4HF.bin --output audit/data/pump_trigger_rearm.json --json
uv run --with unicorn==2.1.4 python audit/tools/emulate_nested_timer_irq.py firmware_v2.8.4HF.bin --output audit/data/nested_timer_irq.json --json
```

## Reproduce the evidence

```sh
python audit/tools/audit_timer_pin_signal_flow.py firmware_v2.8.4HF.bin --output audit/data/timer_pin_signal_flow.json --json
```

The [artifact](../audit/data/timer_pin_signal_flow.json) joins the source-bound
timer, PIO, startup and control evidence. It records setup instructions,
register values, the pin multiplexer, two conditional clock calculations and
seven previous control probes. The calculations use the published peripheral
rules. The prior emulators record CPU stores to register memory. Physical
pulses and the meaning of PA30's signal require board evidence.
