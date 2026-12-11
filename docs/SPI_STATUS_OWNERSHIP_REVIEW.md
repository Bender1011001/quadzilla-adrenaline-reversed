# Which SPI transfer controls the CAN output step?

In V2.8.4HF, the output scheduler can clear PA9 after a receive counter
has finished. That receive counter is shared with the earlier capture
routine in each control cycle. The TXB2 data-loading routine starts a
transmit-only PDC transfer, so the receive flag alone cannot identify its
completion. These are software and register findings for the
[exact application image](FULL_ANALYSIS_PROGRESS.md#full-image-baseline).
The pin connections to the CAN controller remain unmeasured.

## Register ownership

| Firmware path | Relevant operation |
| --- | --- |
| `0x57CC` during initialization and receive paths at `0x5A7C` during capture | The paired helper at `0x6B9C` writes SPI's receive pointer and count at `0x6BC0/0x6BC2`. The capture path can arm the nine-byte RXB0 or fourteen-byte RXB1 receive. The [ordinary peripheral-store audit](../audit/data/peripheral_store_context.json) resolves `0x6BC2` to `SPI_RCR` while the initialized base pointer is intact. |
| `0x5DC8` while output state is 2 | The transmit-only helper at `0x6B64` writes `SPI_TPR` and `SPI_TCR`, with count nine for the TXB2 load. It leaves the receive counter alone. |
| `0x5DD2` after output reaches state 5 | `0x6B8C` reads `SPI_SR.ENDRX`. When set, `0x5DDC` calls the PA9 clear helper and the state returns to 1. This branch does not check `ENDTX`, `TXEMPTY` or the chip-select pin again. |

On the AT91SAM7S, ENDRX and ENDTX belong to independent receive and transmit
PDC counters. Programming a receive count clears the receive-end flag.
Finishing that receive count sets it. Programming only the transmit count
does not clear ENDRX. Therefore, if the RXB0 read has completed and
capture starts no fresh read, state 5 can accept that earlier receive
completion. A new receive can clear it before the output routine samples
it. Neither the receive flag nor the transmit-counter flag establishes
that all bits have left the SPI serializer. [Atmel PDC description, §22.3](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=152) · [Atmel SPI status register, §28.7.5](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=287)

The shared counter matters because the main cycle calls capture, then runs
control, then calls output. The capture phase-2 parser itself gates the
interrupt-clear transmit on ENDTX and the PA11 pin read. Phase 1
checks ENDRX. For RXB0, a high PA3 on that phase sets the pending byte used
by the output scheduler. The installed SPI source-5 callback is a return-only
stub at `0x6B44` in the application. Other asynchronous
effects and altered base pointers remain outside this account.
[Cycle call order](CYCLE_QUEUE_SELECTION_REVIEW.md#cycle-structure) · [Capture phases](CAPTURE_PARSER_REVIEW.md#state-transitions) · [SPI vector](SPI_SETUP_REVIEW.md#call-and-vector-relationship)

## Original code under controlled transfer progress

The replay starts from a controlled idle output state. The original
`0x76CC` cycle arms RXB0 from its pin test, parses it, moves the output
through states 1 and 2, and arms TXB2 before entering state 5. The three
schedules vary SPI count progress between calls. Instrumented register
writes supply the counters in the model. The artifact records each call's
receive state, output state, sampled status and transfer descriptor.

| Schedule at state 5 | Evidence in the original cycle |
| --- | --- |
| RXB0 complete, TXB2 load still pending in the model | With ENDRX set and ENDTX clear, the firmware clears PA9 with nine modeled transmit counts remaining. |
| RXB0 complete, TXB2 load count drained | The firmware clears PA9 from the same retained RXB0 completion. |
| TXB2 load count drained, then capture arms RXB1 | ENDRX clears and the firmware stays in state 5. After modeled RXB1 completion, capture arms its four-count interrupt-clear write and output clears PA9. |

The model supplies pin levels, receive bytes and count progress. It
executes the original CPU instructions without function stubs. The
pending-count case shows an ordering the code permits **under that
schedule**. Physical reachability depends on the SPI clock, serializer,
chip select, time between calls, and board wiring. The result alone
cannot establish a stale CAN frame or any effect on a receiving controller.
[Three schedules, 16 cycles](../audit/data/spi_status_ownership.json)

`SPI_CSR0 = 0x3002` selects eight bits per transfer and an SPI clock divisor
of 48. With the two provisional MCU clock interpretations in the startup
review, SPCK is about 0.999–1.001 MHz. The 72 clock periods for nine bytes
total about 72 µs, before any scheduling or peripheral delays. The interval
from the load to the PA9 clear on the board remains unmeasured.
[SPI setup](SPI_SETUP_REVIEW.md#ordered-setup-writes) · [MCU clock derivation](STARTUP_VECTOR_CLOCK_REVIEW.md) · [Atmel chip-select register, §28.7.9](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=292)

## What the pins suggest

The AT91SAM7S64 pin map assigns NPCS0 to PA11 on peripheral A. The reviewed
setup selects peripheral A and hands PA11–PA14 to the peripheral. The
SPI readiness check's PIO input read can therefore sample NPCS0 directly.
Atmel's PIO status register reports the pad level even in peripheral mode.
The subsequent state-5 predicate checks neither that pin nor serializer-idle.
[PIO setup](PIO_INTERRUPT_REVIEW.md#direct-setup-sequence-at-0x74e8) · [Atmel pin multiplexing, §10.4](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=35) · [Atmel pin input status, §27.4.8](https://jlinkzone.com/wp-content/uploads/2024/03/AT91SAM7S.pdf#page=245)

The firmware enables the MCP2515's two active-low receive-buffer-full
outputs, TX2RTS request mode and the TXB2 interrupt. Its PA3/PA4 low tests
line up with RX0BF/RX1BF, and its PA2 low test and flag-clear sequence line
up with the TXB2 interrupt on INT. PA9 is a candidate for the TX2RTS
connection, which requests transmission on a falling edge in that mode.
These are pin assignments suggested by the software and datasheets.
Board continuity and a passive trace of chip select and the request pin
would determine whether those assignments hold on V2.2.
[Controller command audit](SPI_CAN_CONTROLLER_REVIEW.md) · [Microchip TXRTSCTRL](https://ww1.microchip.com/downloads/en/DeviceDoc/MCP2515-Family-Data-Sheet-DS20001801K.pdf#page=19) · [Microchip buffer-full pins](https://ww1.microchip.com/downloads/en/DeviceDoc/MCP2515-Family-Data-Sheet-DS20001801K.pdf#page=29)

## Reproduce the replay

```sh
uv run --with unicorn==2.1.4 python audit/tools/emulate_spi_status_ownership.py firmware_v2.8.4HF.bin --output audit/data/spi_status_ownership.json --json
```
