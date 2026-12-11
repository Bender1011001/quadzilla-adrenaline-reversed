# ARM reset and exception frames

The original V2.8.4HF IRQ wrapper saves its return context on the banked
IRQ stack and calls the selected handler on the supervisor stack. The FIQ
wrapper uses banked registers and masks both kinds of interrupts during
its callback. The replay executes the original ARM vectors and callbacks
from a supplied exception state after the original reset sequence has
installed their pointers.
[Ten-case frame and register trace](../audit/data/arm_exception_frames.json)

## Stack setup and the interrupt window

The replay enters the application reset vector at `0x4000` and follows the
original clock and memory setup into the first dispatcher iteration. It
supplies the oscillator-ready bits, a matching page-zero word, flash-ready
status and the software event that releases the startup wait.

| Boundary | Processor control and stack in the replay |
|---|---|
| Before `0x406C` | IRQ mode, both interrupt masks set, banked IRQ SP `0x204000` |
| Before `0x4070` | Supervisor mode, both masks clear, supervisor SP still `0x204000` |
| Before `0x4074` | Supervisor SP now `0x203FA0`, leaving 96 bytes between the initial stacks |

The interval between the CPSR update and the SP update leaves both stacks
at the same top address. If an IRQ were admitted at that boundary, its
12-byte banked frame and its first 20 bytes of supervisor saves would
overlap. The replay confirms the register ordering. Admission also depends
on the AIC and pending sources during startup, which are outside the model.
[Original reset code](STARTUP_VECTOR_CLOCK_REVIEW.md#arm-vectors-and-reset-path) · [Store offsets](ARM_TEMPLATE_STORE_REVIEW.md#exception-and-numeric-paths)

## Callback entry and return

| Wrapper | What the original instructions do |
|---|---|
| IRQ, `0x4090` | Save adjusted LR, SPSR and R0 on the IRQ stack. Read AIC_IVR at `0x40A8` and write it at `0x40AC`. Switch to supervisor mode with IRQ and FIQ unmasked, save R1–R3, R12 and supervisor LR, and branch through the selected pointer. After return, switch to masked IRQ mode, write AIC_EOICR at `0x40CC`, then restore registers, status and PC. |
| FIQ, `0x401C` | Save R0 in banked R9 and read AIC_FVR at `0x4020`. Switch to supervisor mode with both masks set and use the same five-register supervisor save. Return through banked LR and SPSR. No AIC_EOICR store is present in that wrapper. |

The IRQ write immediately after the vector read is compatible with AIC
Protect Mode. Atmel documents that the normal-mode write has no effect.
The FIQ vector read and any peripheral acknowledgement depend on the
configured interrupt source and mode. This replay supplies the vector
register value from a source slot or the spurious slot that the original
firmware programmed. It does not select sources through a hardware AIC
priority stack. [Atmel AIC vectoring and Protect Mode, sections 23.7.4–23.7.5](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=170)

The six installed returning IRQ callbacks restore the supplied interrupted
registers, SP, LR and CPSR. The IRQ and FIQ spurious-stub cases also return.
The two startup fallback targets remain in their original self-loops in
the instruction budget. The IRQ fallback performs the vector-register
write and never reaches the end-of-interrupt instruction during that run.

| IRQ source | Installed callback | Configured priority | Maximum supervisor stack depth below interrupted SP in the replay |
|---|---|---:|---:|
| 2 | PIO | 7 | 28 bytes |
| 5 | SPI return-only stub | 1 | 20 bytes |
| 6 | USART0 | 1 | 32 bytes |
| 12 | TC0 | 6 | 20 bytes |
| 13 | TC1 | 6 | 20 bytes |
| 14 | TC2 | 5 | 40 bytes |

Each IRQ uses a separate 12-byte banked frame. The
supervisor counts measure the lowest SP reached under the sampled callback
conditions. In the PIO case the original wrapper reaches the callback's
TC1 and TC0 startup commands and then acknowledges the IRQ. Interrupt
nesting, delivery time and maximum stack use still require independent
evidence. [AIC vector installation](AIC_VECTOR_INSTALLATION_REVIEW.md) · [PA30 and timer path](TIMER_PIN_SIGNAL_FLOW_REVIEW.md)

The [nested TC0 and TC2 replay](TIMER_PIN_SIGNAL_FLOW_REVIEW.md#when-tc0-completes-during-a-tc2-callback)
checks two selected preemptions. The original wrappers restore both frames
with inner-before-outer acknowledgement. The host supplies interrupt
arbitration and arrival. These two schedules do not establish total stack
use in service.

## Reproduce

A fresh Binary Ninja ARM decode has 41 instruction starts across the
startup and wrapper spans. Each has the same boundary and ARM state in
the byte-verified IDA export.

```sh
uv run --with unicorn==2.1.4 python audit/tools/emulate_arm_exception_frames.py firmware_v2.8.4HF.bin --output audit/data/arm_exception_frames.json --json
```
