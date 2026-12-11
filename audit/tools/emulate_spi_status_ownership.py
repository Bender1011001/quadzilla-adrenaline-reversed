#!/usr/bin/env python3
"""Follow normal CAN receive and output scheduling across original control cycles."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from emulate_aid255_control_admission import AdmissionControlRunner
from emulate_control_scalar_integration import ROOT
from emulate_integer_runtime import SHA
from emulate_spi_transfers import PIO_PDSR, SPI

SPI_SR = SPI + 0x10
SPI_RPR = SPI + 0x100
SPI_RCR = SPI + 0x104
SPI_TPR = SPI + 0x108
SPI_TCR = SPI + 0x10C
PIO_CODR = 0xFFFFF434
RXB0 = 0x2005C4
RXB1 = 0x200AB4


class StatusRunner(AdmissionControlRunner):
    def __init__(self, raw):
        super().__init__(raw)
        self.events = []
        self.reset_status()
        self.cpu.hook_add(self.uc.UC_HOOK_MEM_READ, self.status_read, begin=SPI_SR, end=SPI_SR)

    def reset_status(self):
        self.rx_buffer = None
        self.tx_buffer = None
        self.rx_remaining = 0
        self.tx_remaining = 0
        self.endrx = False

    def status_read(self, cpu, access, address, size, value, user):
        status = (int(self.endrx) << 4) | (int(self.tx_remaining == 0) << 5)
        cpu.mem_write(address, struct.pack("<I", status))
        self.events.append({"event": "status", "site": self.site(), "status": hex(status),
                            "rx_buffer": self.rx_buffer, "tx_remaining": self.tx_remaining})

    def site(self):
        return hex(self.cpu.reg_read(self.arm.UC_ARM_REG_PC))

    def write(self, cpu, access, address, size, value, user):
        super().write(cpu, access, address, size, value, user)
        if address == SPI_RPR:
            self.rx_buffer = hex(value)
        elif address == SPI_TPR:
            self.tx_buffer = hex(value)
        elif address == SPI_RCR:
            self.rx_remaining = value
            self.endrx = False
            self.events.append({"event": "arm_receive", "site": self.site(), "buffer": self.rx_buffer, "count": value})
        elif address == SPI_TCR:
            self.tx_remaining = value
            self.events.append({"event": "arm_transmit", "site": self.site(), "buffer": self.tx_buffer, "count": value})
        elif address == PIO_CODR and value == 0x200:
            self.events.append({"event": "pa9_clear", "site": self.site(), "rx_buffer": self.rx_buffer,
                                "endrx": self.endrx, "tx_remaining": self.tx_remaining})

    def seed(self):
        self.reset_status()
        self.sample(dict(capture=2000, percent=50, clock_enabled=False))
        for address, value in ((0x2005E0, SPI), (0x200728, 0xFFFA0080), (0x2007E8, 0x2007F0),
                               (0x2005E4, 1750), (0x2005E8, 1200)):
            self.cpu.mem_write(address, struct.pack("<I", value))
        for address, value in ((0x2005D7, 58), (0x200BC3, 31), (0x2005DE, 0), (0x2005DF, 1),
                               (0x200AD2, 0), (0x200AFD, 0), (0x200792, 0), (0x20042A, 1),
                               (0x20042D, 1)):
            self.cpu.mem_write(address, bytes((value,)))

    def clock(self, shifts, completed_buffer=None):
        if not 0 <= shifts <= self.tx_remaining:
            raise ValueError("clock step exceeds the programmed transmit count")
        before = self.rx_remaining
        self.tx_remaining -= shifts
        self.rx_remaining = max(0, self.rx_remaining - shifts)
        completed = before > 0 and self.rx_remaining == 0
        if completed_buffer is not None:
            if not completed or len(completed_buffer) != before or self.rx_buffer is None:
                raise ValueError("receive fixture does not match the modeled completion")
            self.cpu.mem_write(int(self.rx_buffer, 0), completed_buffer)
        if completed:
            self.endrx = True
        return {"shifts": shifts, "rx_completed": self.rx_buffer if completed else None}

    def cycle(self, pins):
        self.events.clear()
        self.cpu.mem_write(PIO_PDSR, struct.pack("<I", pins))
        self.invoke(0x76CC)
        return {"receive_state": self.byte(0x2005DE), "output_state": self.byte(0x2005DF),
                "events": self.events.copy()}


def replay(runner, scenario):
    runner.seed()
    steps = [runner.cycle(0x814)]
    steps[-1]["clock_after"] = runner.clock(9, b"\0" + struct.pack("<HHHH", 1750, 0x2211, 1200, 8000))
    steps.append(runner.cycle(0x81C))
    steps[-1]["clock_after"] = runner.clock(4)
    steps.append(runner.cycle(0x81C))
    steps.append(runner.cycle(0x81C))
    expected = [(2, 1), (1, 1), (0, 2), (0, 5)]
    if [(step["receive_state"], step["output_state"]) for step in steps] != expected:
        raise ValueError(f"{scenario}: receive and output state order changed")
    receives = [e for step in steps for e in step["events"] if e["event"] == "arm_receive"]
    if receives != [{"event": "arm_receive", "site": "0x6bc2", "buffer": hex(RXB0), "count": 9}]:
        raise ValueError(f"{scenario}: unexpected RXB0 programming {receives}")
    transmit = [e for e in steps[-1]["events"] if e["event"] == "arm_transmit"]
    if transmit != [{"event": "arm_transmit", "site": "0x6b82", "buffer": "0x2006c0", "count": 9}]:
        raise ValueError(f"{scenario}: unexpected TXB2 programming {transmit}")
    if scenario == "new_rxb1":
        steps[-1]["clock_after"] = runner.clock(9)
        steps.append(runner.cycle(0x80C))
        if (steps[-1]["receive_state"], steps[-1]["output_state"]) != (2, 5):
            raise ValueError("new receive did not defer the state-5 action")
        steps[-1]["clock_after"] = runner.clock(14, bytes.fromhex("00c7eaee00087800000000000000"))
    elif scenario == "transmit_drained":
        steps[-1]["clock_after"] = runner.clock(9)
    final = runner.cycle(0x81C)
    steps.append(final)
    edges = [e for step in steps for e in step["events"] if e["event"] == "pa9_clear"]
    owner = hex(RXB1 if scenario == "new_rxb1" else RXB0)
    # In the RXB1 case, capture arms its own interrupt-clear write before
    # the same cycle reaches the output routine.
    expected_remaining = {"transmit_pending": 9, "transmit_drained": 0, "new_rxb1": 4}
    if (final["output_state"] != 1 or len(edges) != 1 or not edges[0]["endrx"]
            or edges[0]["rx_buffer"] != owner or edges[0]["tx_remaining"] != expected_remaining[scenario]):
        raise ValueError(f"{scenario}: unexpected modeled PA9 action {edges}")
    return {"scenario": scenario, "cycles": steps, "pa9_clear": edges[0]}


def receive_counter_context():
    """Carry forward the source-bound ordinary writer and its direct callers."""
    path = ROOT / "audit/data/peripheral_store_context.json"
    source = json.loads(path.read_bytes())
    if source["raw_sha256"] != SHA:
        raise ValueError(f"wrong source identity in {path.name}")
    rows = [row for row in source["stores"] if hex(SPI_RCR) in row["addresses"]]
    calls = source["incoming_direct_transfers"]["0x6b9c"]["sites"]
    if len(rows) != 1 or rows[0]["site"] != "0x6bc2" or calls != ["0x57cc", "0x5a7c"]:
        raise ValueError(f"reconcile the ordinary receive-counter store and callers in {path.name}")
    return {"source": path.relative_to(ROOT).as_posix(), "store": rows[0]["site"],
            "ordinary_address": hex(SPI_RCR), "known_direct_calls": calls,
            "condition": rows[0]["condition"]}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    runner = StatusRunner(raw)
    cases = [replay(runner, scenario) for scenario in ("transmit_pending", "transmit_drained", "new_rxb1")]
    return {"format": "quadzilla-spi-status-ownership-v1", "raw_sha256": SHA, "cases": cases,
            "receive_counter_context": receive_counter_context(),
            "limits": ["Original CPU instructions with a two-counter SPI status model",
                       "Explicit count progress and completed receive buffers between cycles",
                       "No serializer, SPI/CAN hardware, interrupts, or elapsed-time model",
                       "Output ordering is conditional on the model schedule and supplied pin levels"]}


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
        parser.exit(1, f"SPI status replay: {error}. Check the exact firmware and Unicorn 2.1.4.\n")
    count = len(report["cases"])
    summary = {"schedules": count, "cycles": sum(len(c["cycles"]) for c in report["cases"]),
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"{count} original-code schedules. Evidence: {args.output}")


if __name__ == "__main__":
    main()
