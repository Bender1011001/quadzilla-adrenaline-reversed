#!/usr/bin/env python3
"""Execute ARM reset and exception wrappers using original installed callbacks."""
import argparse
import hashlib
import json
from pathlib import Path

from emulate_aic_vector_installation import OVERRIDES, SPURIOUS, VECTORS
from emulate_startup_table_lifetime import prepare_startup_case, SHA

AIC = 0xFFFFF000
IRQ_VECTOR, FIQ_VECTOR, IRQ_EOI = AIC + 0x100, AIC + 0x104, AIC + 0x130
IRQ_SP, SVC_SETUP_SP, RETURN_PC = 0x204000, 0x203FA0, 0x3F00
DISPATCH, WAIT = 0x78E4, 0x7836


class ExceptionReplay:
    def __init__(self, raw, stop_at_wait=False):
        import unicorn

        self.cpu, self.arm, _, _ = prepare_startup_case(
            raw, {"vector_match": True, "config_accepted": False, "pin17": 0, "spi_ready": True}
        )
        self.reset_frames = []
        self.startup_aic_commands = []
        self.exception_reads = []
        self.exception_writes = []
        self.callback_state = None
        self.stack_floor = {}
        self.target = None
        self.wait_releases = 0
        self.stop_at_wait = stop_at_wait
        self.resume_pc = RETURN_PC
        self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.code)
        self.cpu.hook_add(unicorn.UC_HOOK_MEM_READ, self.read)
        self.cpu.hook_add(unicorn.UC_HOOK_MEM_WRITE, self.write)
        self.put(0xFFFFFC68, 0xD)
        self.set_reg("CPSR", 0xD3)
        self.cpu.emu_start(0x4000, RETURN_PC, count=60000)
        if (self.reg("PC"), self.reg("SP"), self.wait_releases) != (
            WAIT if stop_at_wait else DISPATCH, SVC_SETUP_SP - 20, int(not stop_at_wait)
        ):
            raise ValueError("original ARM reset failed to reach the selected initialized boundary")
        if self.reset_frames != [
            {"site": "0x406c", "mode_control": "0xd2", "sp": hex(IRQ_SP)},
            {"site": "0x4070", "mode_control": "0x13", "sp": hex(IRQ_SP)},
            {"site": "0x4074", "mode_control": "0x13", "sp": hex(SVC_SETUP_SP)},
        ]:
            raise ValueError("ARM startup stack or unmask ordering differs")

    def reg(self, name):
        return self.cpu.reg_read(getattr(self.arm, "UC_ARM_REG_" + name))

    def set_reg(self, name, value):
        self.cpu.reg_write(getattr(self.arm, "UC_ARM_REG_" + name), value)

    def word(self, addr):
        return int.from_bytes(self.cpu.mem_read(addr, 4), "little")

    def put(self, addr, value, width=4):
        self.cpu.mem_write(addr, value.to_bytes(width, "little"))

    def code(self, cpu, address, size, user):
        if self.target is not None:
            mode = self.reg("CPSR") & 0x1F
            sp = self.reg("SP")
            self.stack_floor[mode] = min(self.stack_floor.get(mode, sp), sp)
            if self.callback_state is None and address == (self.target & ~1):
                self.callback_state = {"site": hex(address), "cpsr_control": hex(self.reg("CPSR") & 0xFF),
                                       "sp": hex(self.reg("SP")), "lr": hex(self.reg("LR"))}
            if address == self.resume_pc:
                cpu.emu_stop()
            return
        if address == WAIT and self.wait_releases == 0:
            if self.stop_at_wait:
                cpu.emu_stop()
                return
            self.put(0x200718, 1, 1)
            self.wait_releases += 1
        if address in (0x406C, 0x4070, 0x4074):
            self.reset_frames.append({"site": hex(address), "mode_control": hex(self.reg("CPSR") & 0xFF),
                                      "sp": hex(self.reg("SP"))})
        if address == DISPATCH:
            cpu.emu_stop()

    def read(self, cpu, access, address, size, value, user):
        if self.target is None:
            if address == 0xFFFC0000:
                self.put(address, 0)
        elif address in (IRQ_VECTOR, FIQ_VECTOR):
            self.exception_reads.append({"site": hex(self.reg("PC")), "address": hex(address), "value": hex(self.word(address))})

    def write(self, cpu, access, address, size, value, user):
        if self.target is not None:
            self.exception_writes.append({"site": hex(self.reg("PC")), "address": hex(address), "size": size,
                                          "value": hex(value & ((1 << (8 * size)) - 1)),
                                          "mode_control": hex(self.reg("CPSR") & 0xFF)})
        elif address in (AIC + 0x120, AIC + 0x124):
            self.startup_aic_commands.append({"site": hex(self.reg("PC")), "address": hex(address), "value": hex(value)})

    def invoke_exception(self, is_irq, target, saved, resume_pc):
        self.target = target
        self.resume_pc = resume_pc
        self.set_reg("CPSR", 0x92 if is_irq else 0xD1)
        self.set_reg("LR", resume_pc + 4)
        self.set_reg("SPSR", saved)
        self.put(IRQ_VECTOR if is_irq else FIQ_VECTOR, target)
        self.cpu.emu_start(0x4018 if is_irq else 0x401C, resume_pc, count=4096)

    def run(self, kind, source, saved, fallback):
        is_irq = kind == "irq"
        source_address = SPURIOUS if source is None else VECTORS + 4 * source
        target = self.word(source_address)
        if not target:
            raise ValueError(f"the supplied vector at {source_address:#x} is absent")
        self.target = target
        # Emulate CPU state at entry, with a recognizable interrupted context
        # on the original banked stacks. The AIC response is supplied from its
        # initialized source or spurious vector slot.
        supervisor_sp = self.reg("SP")
        self.set_reg("CPSR", saved & ~0x20)
        frame = [0x34567800 + n for n in range(13)]
        saved_lr = 0x77DD
        for n, value in enumerate(frame):
            self.set_reg(f"R{n}", value)
        self.set_reg("LR", saved_lr)
        vector_reg = IRQ_VECTOR if is_irq else FIQ_VECTOR
        if source == 2:
            self.put(0x200788, 1, 1)
            self.put(0x200789, 1, 1)
            self.put(0xFFFFF43C, 0x818)
        if source == 6:
            self.put(0xFFFC0014, 0x100)
        self.invoke_exception(is_irq, target, saved, RETURN_PC)
        returned = self.reg("PC") == RETURN_PC
        if self.callback_state is None or returned == fallback or (fallback and self.reg("PC") != target):
            raise ValueError(f"{kind} from slot {source} stopped at {self.reg('PC'):#x}")
        if returned:
            if self.reg("CPSR") != saved or self.reg("SP") != supervisor_sp or self.reg("LR") != saved_lr:
                raise ValueError(f"{kind} failed to restore the original supervisor frame")
            if [self.reg(f"R{n}") for n in range(13)] != frame:
                raise ValueError(f"{kind} from slot {source} changed an interrupted register")
            self.set_reg("CPSR", 0xD2)
            if self.reg("SP") != IRQ_SP:
                raise ValueError("the banked IRQ frame did not restore its stack")
            self.set_reg("CPSR", 0xD1)
            if self.reg("R8") != AIC or self.reg("SP") != 0:
                raise ValueError("FIQ bank did not retain the original startup values")
            self.set_reg("CPSR", saved)
        expected_callback = ("0x33" if target & 1 else "0x13") if is_irq else ("0xf3" if target & 1 else "0xd3")
        if (self.callback_state["cpsr_control"], self.callback_state["sp"]) != (
            expected_callback, hex(supervisor_sp - 20)
        ):
            raise ValueError(f"{kind} callback mode or ABI differs for slot {source}")
        vector_reads = [{"site": "0x40a8" if is_irq else "0x4020",
                         "address": hex(vector_reg), "value": hex(target)}]
        acknowledgements = [row for row in self.exception_writes if int(row["address"], 0) in (IRQ_VECTOR, IRQ_EOI)]
        if self.exception_reads != vector_reads or [w["site"] for w in acknowledgements] != (
            (["0x40ac"] if fallback else ["0x40ac", "0x40cc"]) if is_irq else []
        ):
            raise ValueError("unexpected vector read or AIC acknowledgement sequence")
        banks = {"irq": {"entry_sp": hex(IRQ_SP), "maximum_stack_depth": IRQ_SP - self.stack_floor.get(0x12, IRQ_SP)},
                 "supervisor": {"entry_sp": hex(supervisor_sp),
                                "maximum_stack_depth": supervisor_sp - self.stack_floor[0x13]}}
        if banks["irq"]["maximum_stack_depth"] != (12 if is_irq else 0):
            raise ValueError("banked IRQ stack usage differs from the wrapper frame")
        return {"kind": kind, "source": source if source is not None else "spurious", "handler": hex(target),
                "source_mode_word": hex(self.word(AIC + 4 * source)) if source is not None else None,
                "supplied_saved_cpsr": hex(saved), "callback": self.callback_state, "vector_reads": vector_reads,
                "return_to_supervisor_verified": returned, "stop_pc": hex(RETURN_PC if returned else target),
                "stack": banks, "aic_writes": acknowledgements,
                "callback_mmio_writes": [w for w in self.exception_writes
                                         if w["site"] not in ("0x40ac", "0x40cc") and int(w["address"], 0) >= 0xFFFA0000]}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    cases = []
    reset = None
    for kind, source, fallback in [("irq", n, False) for n in OVERRIDES] + [
        ("irq", None, False), ("fiq", None, False), ("irq", 1, True), ("fiq", 0, True)
    ]:
        replay = ExceptionReplay(raw)
        reset = replay.reset_frames
        saved = 0xA0000033 if len(cases) % 2 == 0 else 0x60000013
        cases.append(replay.run(kind, source, saved, fallback))
    return {"format": "quadzilla-arm-exception-frames-v1", "raw_sha256": SHA,
            "original_reset_stack_order": reset, "cases": cases,
            "limits": ["Original application reset and exception bytes execute in an ARM926 instruction surrogate.",
                       "The saved status and exception link are supplied as CPU entry state.",
                       "A selected IRQ or FIQ vector value comes from the vector registers written by original reset code.",
                       "Peripheral registers, AIC selection, ready events and flags are synthetic. No IRQ arbitration, nesting or measured time.",
                       "Stack depths measure the lowest SP reached in each mode in these bounded callbacks. They do not prove a worst-case watermark."]}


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
        parser.exit(1, f"Exception replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"cases": len(report["cases"]), "returns": sum(r["return_to_supervisor_verified"] for r in report["cases"]),
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"{summary['cases']} original exception cases. Evidence: {args.output}")


if __name__ == "__main__":
    main()
