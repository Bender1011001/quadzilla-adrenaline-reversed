#!/usr/bin/env python3
"""Follow the startup scalar-table alias into a staged CAN timing field."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from emulate_startup_table_lifetime import prepare_startup_case, SHA, TABLES

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from model_scalar_telemetry import calculate
from x2com_crc import add_crc

DISPATCH = 0x78E4
PIO_STATUS = 0xFFFFF43C
SPI_STATUS = 0xFFFE0010
SPI_RPR, SPI_RCR = 0xFFFE0100, 0xFFFE0104
SPI_TPR, SPI_TCR = 0xFFFE0108, 0xFFFE010C
PA9_CLEAR_SITE = 0x5730
TIMING = 0x200604
TXB2 = 0x2006C0
RXB0, RXB1 = 0x2005C4, 0x200AB4
SETTINGS = ((15, 11), (9, 5), (59, 50), (60, 100))
RECORDS = (
    ("coolant", RXB1, bytes.fromhex("00 c7 ea ee 00 08 6e 00 00 00 00 00 00 00")),
    ("rpm_and_base", RXB0, b"\0" + struct.pack("<4H", 1800, 0x2211, 1500, 8000)),
    ("speed", RXB1, bytes.fromhex("00 c7 ea f1 00 08 00 00 64 00 00 00 00 00")),
    ("pedal_16", RXB1, bytes.fromhex("00 67 88 03 00 08 00 28 00 00 00 00 00 00")),
    ("pedal_96", RXB1, bytes.fromhex("00 67 88 03 00 08 00 f0 00 00 00 00 00 00")),
    ("pedal_100", RXB1, bytes.fromhex("00 67 88 03 00 08 00 fa 00 00 00 00 00 00")),
    ("boost_row_1", RXB1, bytes.fromhex("00 c7 ea f6 00 08 00 07 00 00 00 00 00 00")),
    ("pedal_0", RXB1, bytes.fromhex("00 67 88 03 00 08 00 00 00 00 00 00 00 00")),
    ("pedal_6", RXB1, bytes.fromhex("00 67 88 03 00 08 00 0f 00 00 00 00 00 00")),
    ("rpm_and_release", RXB0, b"\0" + struct.pack("<4H", 1800, 0x2211, 1500, 8000)),
)


def schedule():
    steps = [("first_cycle", 0x81C, None, None)]
    for name, address, data in RECORDS:
        selected_pin = 0x814 if address == RXB0 else 0x80C
        steps.extend(((f"{name}_arm", selected_pin, (address, len(data)), None),
                      (name, selected_pin, None, (address, data)),
                      (f"{name}_release", 0x81C, None, None)))
    return steps + [(name, 0x81C, None, None) for name in ("txb2_load", "tx_request", "readback_cycle")]


class StartupScalarReplay:
    def __init__(self, raw, vector_match, settings):
        import unicorn

        self.cpu, self.arm, _, self.initial = prepare_startup_case(
            raw, {"vector_match": vector_match, "config_accepted": False, "pin17": 0, "spi_ready": True}
        )
        self.steps = schedule()
        self.settings = settings
        self.cycles = []
        self.pending = None
        self.endrx = True
        self.finished = False
        self.wait_releases = 0
        self.flash_requests = []
        self.lookup_stores = []
        self.scalar = None
        self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.on_code)
        self.cpu.hook_add(unicorn.UC_HOOK_MEM_READ, self.on_read)
        self.cpu.hook_add(unicorn.UC_HOOK_MEM_WRITE, self.on_write)

    def get(self, address, size=1):
        return int.from_bytes(self.cpu.mem_read(address, size), "little")

    def put(self, address, value, size=1):
        self.cpu.mem_write(address, value.to_bytes(size, "little"))

    def registers(self, **values):
        for register, value in values.items():
            self.cpu.reg_write(getattr(self.arm, "UC_ARM_REG_" + register), value)

    def get_register(self, register):
        return self.cpu.reg_read(getattr(self.arm, "UC_ARM_REG_" + register))

    def dispatcher(self):
        if self.cycles:
            last = self.cycles[-1]
            last["end"] = {"timing": self.get(TIMING, 4), "aid149_buffer": self.get(0x200BB6, 2),
                           "aid9_buffer": self.get(0x200BC4), "output_state": self.get(0x2005DF),
                           "response_source": "capture" if last["response_source_select"] else "computed"}
        if len(self.cycles) == len(self.steps):
            self.finished = True
            self.cpu.emu_stop()
            return
        name, pins, expected_arm, completed = self.steps[len(self.cycles)]
        self.cycles.append({"name": name, "pins": hex(pins), "events": [], "timing_stores": []})
        self.put(PIO_STATUS, pins, 4)
        if completed is not None:
            address, data = completed
            if self.pending != (address, len(data)):
                raise ValueError(f"{name} requires an original paired SPI descriptor, got {self.pending}")
            self.cpu.mem_write(address, data)
            self.endrx = True
            self.pending = None
            self.cycles[-1]["events"].append({"event": "supply_completed_spi_receive", "address": hex(address),
                                              "length": len(data)})
        if name == "coolant" and self.settings:
            payload = bytes(value for pair in SETTINGS for value in pair)
            address = self.get(0x2007E8, 4)
            if address not in (0x2007F0, 0x200800):
                raise ValueError(f"unexpected completed USART buffer address {address:#x}")
            self.cpu.mem_write(address, add_crc(bytes((0x11 + len(payload),)) + payload))
            self.put(0x200AFD, 1)
            self.cycles[-1]["events"].append({"event": "supply_completed_usart_update", "address": hex(address)})
        self.cycles[-1]["expected_spi_receive"] = [hex(expected_arm[0]), expected_arm[1]] if expected_arm else None

    def on_code(self, cpu, address, size, user):
        if address == 0x7836 and self.wait_releases == 0:
            self.put(0x200718, 1)
            self.wait_releases += 1
        if address == DISPATCH:
            self.dispatcher()
        if not self.cycles:
            return
        cycle = self.cycles[-1]
        if address == 0x6028:
            cycle["receive_status"] = self.get_register("R0")
        if address == 0x4D38:
            row = self.get(self.get_register("SP"))
            column = self.get_register("R3")
            selector = self.get_register("R1")
            boost = self.get(0x20044C, 4)
            scale = self.get(0x200589)
            pedal = self.get(0x2005F0, 4)
            expected_row = min(19 * boost // scale, 19) if scale else (19 if boost else 0)
            if (row, column) != (expected_row, min(19 * pedal // 100, 19)):
                raise ValueError(f"{cycle['name']} supplied scalar axes differ from the original axes")
            self.scalar = dict(mode=self.get(0x200425), refresh=self.get(0x200426),
                               response_flags=[self.get(a) for a in (0x200BED, 0x200BF1, 0x200BF3, 0x200BF4)],
                               gate_sum=[self.get(0x200433), self.get(0x200434)], selector=selector,
                               enabled=self.get(0x200432), base=self.get(0x2005E8, 4), capture=self.get(0x2005EC, 4),
                               knots=[self.get(a, 4) for a in range(0x200458, 0x20046C, 4)],
                               coefficient=self.get(0x200588), response=self.get(0x200BC2),
                               threshold=self.get(0x2005B3), working61=self.get(0x20046C, 4),
                               status=self.get(0x2005D7), percent0=self.get(0x2005B0), percent1=self.get(0x2005B1),
                               cell=self.get(0x200000 + 20 * row + column))
            cycle["scalar"] = {"row": row, "column": column, "boost": boost, "pedal_percent": pedal,
                               "coolant_word": self.get(0x2005F4, 4), "rpm": self.scalar["capture"],
                               "selector": selector, "edge_enable": self.scalar["enabled"], "read": None}
        if address == 0x4E84:
            bits = self.get_register("R0")
            cycle["scalar"]["read"]["sign_extended"] = bits if bits < 0x80000000 else bits - 0x100000000
        if address == 0x5262:
            expected = calculate(self.scalar)
            returned = self.get_register("R0")
            if returned != expected["return"]:
                raise ValueError(f"{cycle['name']} scalar arithmetic differs from its model")
            cycle["scalar"].update(r0=hex(returned), cap=expected["cap"], mode=expected["mode"],
                                   subtraction=expected["subtraction"], caller_store=expected["caller_store"])
        if address == 0x53A2:
            cycle["response_source_select"] = self.get(0x2005D4)

    def on_read(self, cpu, access, address, size, value, user):
        if address == 0xFFFC0000:
            self.put(address, 0, 4)
        if self.cycles and address == SPI_STATUS:
            self.put(address, 0x20 | (0x10 if self.endrx else 0), 4)
        if self.cycles and self.get_register("PC") == 0x4E82:
            row = self.cycles[-1]["scalar"]
            if size != 1 or address != 0x200000 + 20 * row["row"] + row["column"]:
                raise ValueError("unexpected scalar table load")
            row["read"] = {"site": "0x4e82", "address": hex(address), "size": size}

    def on_write(self, cpu, access, address, size, value, user):
        site = self.get_register("PC")
        if address == 0xFFFFFF64:
            self.flash_requests.append({"site": hex(site), "value": hex(value)})
        if 0x200000 <= address < 0x200424:
            self.lookup_stores.append({"site": hex(site), "address": hex(address), "size": size,
                                       "value": hex(value), "before_dispatcher": not self.cycles})
        if not self.cycles:
            return
        cycle = self.cycles[-1]
        if address == SPI_RCR:
            self.pending = (self.get(SPI_RPR, 4), value)
            self.endrx = False
            actual = [hex(self.pending[0]), self.pending[1]]
            if actual != cycle["expected_spi_receive"]:
                raise ValueError(f"{cycle['name']} armed an unexpected receive {actual}")
            cycle["events"].append({"event": "arm_spi_receive", "site": hex(site),
                                    "address": actual[0], "length": actual[1]})
        if address == SPI_TCR and self.get(SPI_TPR, 4) == TXB2:
            data = bytes(cpu.mem_read(TXB2, value))
            if site != 0x6B82 or len(data) != 9 or data[0] != 0x45:
                raise ValueError("unexpected TXB2 descriptor")
            cycle["txb2"] = {"site": hex(site), "tpr": hex(TXB2), "count": value,
                             "spi_data": data.hex(), "timing_d4_d5": int.from_bytes(data[5:7], "little")}
        if address == 0xFFFFF434 and value == 0x200 and site == PA9_CLEAR_SITE:
            cycle["events"].append({"event": "clear_pa9", "site": hex(site)})
        if address == TIMING:
            cycle["timing_stores"].append({"site": hex(site), "value": value})

    def run(self):
        self.registers(CPSR=0x13, SP=0x203000, LR=0x3F00)
        self.cpu.emu_start(0x77B9, 0x3F00, count=300000)
        if not self.finished or self.pending or self.wait_releases != 1 or self.get(0x200790) != 1:
            raise ValueError(f"startup replay stopped at {self.get_register('PC'):#x} before completing state 1")
        for cycle, step in zip(self.cycles, self.steps):
            name, _, expected_arm, _ = step
            if not cycle["timing_stores"] or cycle["timing_stores"][0] != {"site": "0x5278", "value": cycle["scalar"]["caller_store"]}:
                raise ValueError(f"{cycle['name']} timing caller does not agree with the scalar model")
            if cycle["timing_stores"][-1]["value"] != cycle["end"]["timing"]:
                raise ValueError(f"{cycle['name']} has an unexpected final timing word")
            armed = [e for e in cycle["events"] if e["event"] == "arm_spi_receive"]
            if len(armed) != int(expected_arm is not None):
                raise ValueError(f"{name} did not match the number of scheduled receives")
        return self.cycles


def run_case(raw, vector_match, settings):
    runner = StartupScalarReplay(raw, vector_match, settings)
    cycles = runner.run()
    names = {cycle["name"]: cycle for cycle in cycles}
    if [c["name"] for c in cycles if c["receive_status"]] != (["coolant"] if settings else []):
        raise ValueError("unexpected USART admission order")
    if settings and names["coolant"]["receive_status"] != 1:
        raise ValueError("ordinary settings did not pass the original receive path")
    for cycle in cycles:
        if (cycle["scalar"]["read"] is not None) != (settings and cycle["scalar"]["edge_enable"] != 0):
            raise ValueError(f"{cycle['name']} lookup did not follow the selected startup gates")
    final = {name: bytes(runner.cpu.mem_read(address, count)) for address, count, name in TABLES}
    expected_prefix = bytearray(raw[:128])
    for i in range(1, 6):
        word = (int.from_bytes(raw[4*i:4*i+4], "little") + 0x1000) & 0xFFFFFFFF
        expected_prefix[4*i:4*i+4] = word.to_bytes(4, "little")
    expected_table = (runner.initial["scalar"] if vector_match
                      else bytes(expected_prefix) + runner.initial["scalar"][128:])
    if final["scalar"] != expected_table or any(final[n] != runner.initial[n] for n in ("stretch", "capture")):
        raise ValueError("a lookup table later changed unexpectedly")
    if len(runner.lookup_stores) != (0 if vector_match else 37) or any(
        not row["before_dispatcher"] for row in runner.lookup_stores
    ):
        raise ValueError("expected only the bounded startup lookup-table stores")
    transfers = [c["name"] for c in cycles if "txb2" in c]
    if transfers != (["txb2_load"] if settings else []):
        raise ValueError(f"unexpected TXB2 transfer schedule {transfers}")
    if settings:
        stage = names["txb2_load"]
        if stage["txb2"]["timing_d4_d5"] != stage["end"]["timing"]:
            raise ValueError("expected a nonnegative low-16-bit timing value in the staged CAN record")
        edge = {"event": "clear_pa9", "site": hex(PA9_CLEAR_SITE)}
        if edge not in names["tx_request"]["events"] or names["readback_cycle"]["end"]["response_source"] != "computed":
            raise ValueError("expected the PA9 command and later computed AID 149 publication")
    # Keep one row per dispatcher iteration, with the detailed samples and
    # peripheral events beside it under stable cycle names.
    results = []
    visited_cells = set()
    for cycle in cycles:
        sample = cycle["scalar"]["read"]
        first_cell_visit = sample is not None and sample["address"] not in visited_cells
        if sample is not None:
            visited_cells.add(sample["address"])
        row = {"name": cycle["name"], "timing": cycle["end"]["timing"],
               "aid149_buffer": cycle["end"]["aid149_buffer"],
               "table_load": sample["address"] if sample else None}
        if first_cell_visit or cycle["name"] in ("coolant", "txb2_load", "tx_request", "readback_cycle"):
            row["scalar"] = cycle["scalar"]
            row["timing_stores"] = cycle["timing_stores"]
            row["end"] = cycle["end"]
        for key in ("events", "txb2"):
            if cycle.get(key):
                row[key] = cycle[key]
        if cycle["receive_status"]:
            row["receive_status"] = cycle["receive_status"]
        results.append(row)
    return {"vector_comparison": "equal" if vector_match else "different",
            "settings_supplied": settings, "wait_event_releases": runner.wait_releases,
            "lookup_stores_before_dispatcher": len(runner.lookup_stores),
            "flash_register_requests": runner.flash_requests,
            "initial_scalar_sha256": hashlib.sha256(runner.initial["scalar"]).hexdigest(),
            "final_scalar_sha256": hashlib.sha256(final["scalar"]).hexdigest(),
            "cycles": results}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    cases = [run_case(raw, vector_match, settings)
             for settings in (True, False) for vector_match in (True, False)]
    equal, different, no_settings_equal, no_settings_different = cases
    no_settings_timing = [[c["timing"] for c in case["cycles"]]
                          for case in (no_settings_equal, no_settings_different)]
    if no_settings_timing[0] != no_settings_timing[1]:
        raise ValueError("the no-settings comparison differs despite both scalar gates bypassing the table")
    if equal["cycles"][-3]["txb2"]["timing_d4_d5"] == different["cycles"][-3]["txb2"]["timing_d4_d5"]:
        raise ValueError("the two supplied startup paths did not produce different staged timing bytes")
    return {"format": "quadzilla-startup-scalar-output-v1", "raw_sha256": SHA,
            "ordinary_update_raw_values": {str(aid): value for aid, value in SETTINGS},
            "cases": cases,
            "limits": ["The actual descriptor initializer and original post-descriptor startup execute.",
                       "Synthetic page zero is chosen as an equal control or the application image prefix.",
                       "Flash registers, an event flag, GPIO states and completed peripheral buffers are supplied.",
                       "SPI ENDTX is supplied high at each scheduled readiness sample; ENDRX tracks scripted completion.",
                       "USART buffers already contain a complete ordinary command when the pending flag is supplied.",
                       "The replay observes firmware RAM and register writes. It models no physical CAN delivery or timing."]}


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
        parser.exit(1, f"Startup scalar replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    cases = report["cases"]
    summary = {"cases": len(cases), "cycles": sum(len(c["cycles"]) for c in cases), "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"{summary['cycles']} original startup cycles. Evidence: {args.output}")


if __name__ == "__main__":
    main()
