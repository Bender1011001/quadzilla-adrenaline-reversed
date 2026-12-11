#!/usr/bin/env python3
"""Compose ordinary USART requests with the original scheduler and TC2 pacing."""
import argparse
import hashlib
import json
from pathlib import Path

from emulate_arm_exception_frames import DISPATCH, IRQ_EOI, VECTORS, ExceptionReplay, SHA
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from x2com_crc import add_crc, check_frame

US_STATUS = 0xFFFC0014
RCR, TPR, TCR, PTSR = 0xFFFC0104, 0xFFFC0108, 0xFFFC010C, 0xFFFC0124
RETURN = 0x3F00
READY, TX_ACTIVE, TX_RESET, TX_COUNTER = 0x20070B, 0x200709, 0x20070A, 0x200750
RX_PENDING, RX_BUFFER = 0x200AFD, 0x2007E8
RESPONSE_COUNT, RESPONSE_FLAG = 0x2007CE, 0x2007CF


def byte(replay, address):
    return replay.cpu.mem_read(address, 1)[0]


def snapshot(replay):
    return {"tx_ready": byte(replay, READY), "tx_delay_active": byte(replay, TX_ACTIVE),
            "tx_delay_reset": byte(replay, TX_RESET), "tx_delay_counter": replay.word(TX_COUNTER),
            "rx_pending": byte(replay, RX_PENDING), "request_queued": byte(replay, RESPONSE_FLAG),
            "request_list_count": byte(replay, RESPONSE_COUNT), "current_tx_count": replay.word(TCR),
            "completed_rx_buffer_pointer": hex(replay.word(RX_BUFFER))}


def irq(replay, slot):
    replay.exception_writes.clear()
    replay.exception_reads.clear()
    replay.callback_state = None
    replay.stack_floor.clear()
    status = replay.reg("CPSR")
    regs = ("SP", "LR", *(f"R{n}" for n in range(13)))
    before = [replay.reg(n) for n in regs]
    replay.invoke_exception(True, replay.word(VECTORS + 4 * slot), status, DISPATCH)
    if replay.reg("PC") != DISPATCH or replay.reg("CPSR") != status or [replay.reg(n) for n in regs] != before:
        raise ValueError(f"source {slot} failed to resume its original caller state")
    if [w["site"] for w in replay.exception_writes if int(w["address"], 0) == IRQ_EOI] != ["0x40cc"]:
        raise ValueError(f"source {slot} did not complete the original wrapper")


def foreground(replay, entry):
    sp = replay.reg("SP")
    replay.set_reg("LR", RETURN)
    replay.cpu.emu_start(entry | 1, RETURN, count=15000)
    if replay.reg("PC") != RETURN or replay.reg("SP") != sp:
        raise ValueError(f"foreground helper {entry:#x} did not return with a balanced stack")
    return replay.reg("R0")


def receive(replay, request, trace):
    pointer = replay.word(RX_BUFFER)
    if pointer not in (0x2007F0, 0x200800):
        raise ValueError(f"unexpected original receive buffer {pointer:#x}")
    if replay.word(RCR) != 16:
        raise ValueError("expected the original USART receive descriptor")
    replay.cpu.mem_write(pointer, request)
    replay.put(US_STATUS, 0x100)
    irq(replay, 6)
    trace.append({"step": "usart_rx_timeout", "supplied_buffer": hex(pointer), **snapshot(replay)})
    if byte(replay, RX_PENDING) != 1 or replay.word(RCR) != 0:
        raise ValueError("original USART callback did not finalize the received buffer")
    foreground(replay, 0x601C)
    alternate = 0x200800 if pointer == 0x2007F0 else 0x2007F0
    if (byte(replay, RX_PENDING), byte(replay, RESPONSE_FLAG), byte(replay, RESPONSE_COUNT),
        replay.word(RCR), replay.word(RX_BUFFER)) != (0, 1, 1, 16, alternate):
        raise ValueError("the normal request did not arm a response and rearm the alternate RX buffer")
    trace.append({"step": "foreground_ingest", **snapshot(replay)})


def schedule(replay, expected, trace):
    replay.exception_writes.clear()
    code = foreground(replay, 0x81A8)
    if code != expected:
        raise ValueError(f"outgoing scheduler returned {code}, expected {expected}")
    descriptor = [w for w in replay.exception_writes if int(w["address"], 0) in (TPR, TCR)]
    count, pointer = replay.word(TCR), replay.word(TPR)
    row = {"step": "foreground_schedule", "return": code, **snapshot(replay)}
    if code == 9:
        if pointer != 0x200890 or count != 4 or [int(w["address"], 0) for w in descriptor] != [TPR, TCR]:
            raise ValueError("expected one four-byte response in the original TX descriptor")
        data = bytes(replay.cpu.mem_read(pointer, count))
        if (data[:3] != bytes((0x53, 9, byte(replay, 0x200BC4))) or not check_frame(data)
            or byte(replay, RESPONSE_FLAG) or byte(replay, READY)):
            raise ValueError("unexpected type-5 AID 9 response")
        row.update(tx_pointer=hex(pointer), tx_frame=data.hex(), descriptor_stores=descriptor)
    elif descriptor or not byte(replay, RESPONSE_FLAG):
        raise ValueError("the blocked scheduler should preserve pending work without programming TX")
    trace.append(row)


def run(raw, pdc_enabled_at_endtx):
    replay = ExceptionReplay(raw)
    trace = []
    request = add_crc(bytes((0x42, 9)))
    receive(replay, request, trace)
    schedule(replay, 9, trace)
    replay.put(TCR, 0)  # The host supplies an exhausted DMA descriptor and status.
    replay.put(PTSR, 0x100 if pdc_enabled_at_endtx else 0)
    replay.put(US_STATUS, 0x10)
    irq(replay, 6)
    trace.append({"step": "usart_tx_end", "supplied_pdc_tx_enabled": pdc_enabled_at_endtx, **snapshot(replay)})
    if byte(replay, TX_ACTIVE) != int(pdc_enabled_at_endtx):
        raise ValueError("ENDTX arming did not follow the supplied transmit-enabled bit")
    receive(replay, request, trace)
    schedule(replay, 7, trace)
    for number in range(1, 103):
        irq(replay, 14)
        if number in (1, 101, 102):
            trace.append({"step": "tc2", "callback_number": number, **snapshot(replay)})
        if byte(replay, READY) != int(pdc_enabled_at_endtx and number == 102):
            raise ValueError(f"unexpected TX-ready state at TC2 callback {number}")
    schedule(replay, 9 if pdc_enabled_at_endtx else 7, trace)
    return {"endtx_pdc_enabled": pdc_enabled_at_endtx, "events": trace}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    return {"format": "quadzilla-usart-request-turnaround-v1", "raw_sha256": SHA,
            "cases": [run(raw, enabled) for enabled in (True, False)],
            "limits": ["Original application reset, IRQ wrappers, USART and TC2 callbacks, ingest and outgoing scheduler execute.",
                       "The host supplies complete normal requests, USART timeout/ENDTX, PDC status, drain and IRQ timing.",
                       "Direct foreground calls isolate the actual receive and scheduler helpers without modeling a full dispatcher history.",
                       "TX bytes are observed in SRAM and the PDC descriptor. No external message, bus delivery or timeout duration is measured."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="print the result summary as JSON")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        parser.exit(1, f"USART turnaround replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"cases": len(report["cases"]), "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked two original USART turnaround cases. Evidence: {args.output}")


if __name__ == "__main__":
    main()
