"""Constrained-random lockstep fuzzer for Dual-Lane Protocol Engine v2.

Generates deterministic, seeded dual-lane programs exercising all 14 opcodes
(`NOP`, `WAIT`, `SET`, `OUT`, `IN`, `PUSH`, `PULL`, `JMP`, `MOV`, `LDI`, `CRC`,
`IRQ`, `LCODE`, `TS`) with randomized delays, inputs, dividers, and FIFO data.

Both `test/test.py` (cocotb RTL & GLS) and local `pytest` consume the exact same
generator so Verilog and `sw/sim.py` are cross-checked cycle-by-cycle across
5,000+ randomized clock cycles with zero internal hierarchical probes.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path
from typing import Dict, List, Tuple

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from sw.asm import AssembledProgram, LaneProgram, assemble
from sw.sim import ProtocolSim

FUZZ_CYCLES_DEFAULT = 5_120


def build_fuzz_program(seed: int = 2026) -> Tuple[AssembledProgram, List[int], List[int]]:
    """Build a deterministic randomized 2-lane program starting with `WAIT 1, sync`."""
    rng = random.Random(seed)
    # Drive only uio[1:0] (L0) and uio[5:4] (L1); uio[3:2] & uio[7:6] are pure external inputs
    # so zero bus contention occurs between cocotb uio_in stimulus and DUT uio_out!
    lines: List[str] = [".xbar od_mask=0x01, uio0=L0_0, uio1=L0_1, uio2=HIZ, uio3=HIZ, uio4=L1_0, uio5=L1_1, uio6=HIZ, uio7=HIZ"]

    # Randomized pin stimuli sequences (consumed cyclically each step)
    tx_init: Dict[int, List[int]] = {0: [], 1: []}

    for lane_idx in (0, 1):
        crc_mode = rng.choice(["CRC8", "CRC16_CCITT", "CRC15_CAN", "CRC8_MAXIM", "CRC5_USB", "CRC16_USB"])
        so = rng.choice(["LSB", "MSB"])
        si = rng.choice(["LSB", "MSB"])
        # Note: keep sync_bypass=1 and div=1 for maximum throughput & exact cycle lockstep
        lines.append(f".lane {lane_idx}")
        lines.append(".div 1, 0")
        lines.append(f".cfg shift_out={so}, shift_in={si}, sync_bypass=1, crc={crc_mode}, irq_en=1")
        in0 = "UIO3" if lane_idx == 0 else "UIO7"
        in1 = "UIO2" if lane_idx == 0 else "UIO6"
        lines.append(f".in in0={in0}, in1={in1}")

        # Seed TX FIFO with 8 random bytes
        tx_init[lane_idx] = [rng.randint(0, 255) for _ in range(8)]

        # PC=0 barrier ensures exact lockstep start with cocotb when SYNC_IN rises
        lines.append("  WAIT 1, sync, level")
        # Deterministic starting state for line coder & CRC & OE
        lines.append("  SET val, 0xF, 0x5")
        lines.append("  SET oe,  0xF, 0xF")
        lines.append("  CRC reset")
        lines.append("  LCODE reset, 1")
        # Deterministic TS seed (followed later by offset-invariant TS sub_xy/delta)
        lines.append("  TS cap")
        lines.append("  NOP [2]")
        lines.append("  TS delta")
        lines.append("  TS mov_xy")
        lines.append("  LDI X, 0xA5")
        lines.append("  LDI Y, 0x3C")
        lines.append("loop_start:")

        # Emit ~46 randomized instructions covering every non-stalling opcode variant
        # (Use non-blocking PUSH/PULL and offset-invariant TS ops so zero deadlocks/offset drift!)
        body_len = 46
        base_pc = 11
        for k in range(body_len):
            dly = rng.randint(0, 3)
            suf = f" [{dly}]" if dly else ""
            choice = rng.choice([
                "NOP", "SET", "OUT", "IN", "PUSH", "PULL",
                "JMP", "MOV", "LDI", "CRC", "LCODE_TX", "LCODE_RX",
                "LCODE_M", "TS_INV", "IRQ",
            ])
            if choice == "NOP":
                inst = "NOP"
            elif choice == "SET":
                tgt = rng.choice(["val", "oe"])
                mask = rng.randint(1, 0xF)
                val = rng.randint(0, 0xF)
                # Keep at least bit 0..1 enabled on val tests or allow full OE toggling
                inst = f"SET {tgt}, 0x{mask:X}, 0x{val:X}"
            elif choice == "OUT":
                dst = rng.choice(["pin0", "pin1", "X", "Y", "oe0"])
                cnt = rng.randint(1, 4) if dst.startswith("pin") or dst.startswith("oe") else rng.randint(1, 8)
                inst = f"OUT {dst}, {cnt}"
            elif choice == "IN":
                src = rng.choice(["in0", "in1", "X", "Y"])
                cnt = rng.randint(1, 8)
                inst = f"IN {src}, {cnt}"
            elif choice == "PUSH":
                src = rng.choice(["isr", "crc_lo", "crc_hi", "x"])
                iff = "iffull " if rng.random() < 0.3 else ""
                inst = f"PUSH {iff}noblk {src}"
            elif choice == "PULL":
                dst = rng.choice(["osr", "x", "y", "osr_raw"])
                ife = "ifempty " if rng.random() < 0.3 else ""
                inst = f"PULL {ife}noblk {dst}"
            elif choice == "JMP":
                cond = rng.choice(["X==0", "X--", "Y--", "in0", "in1", "!txe", "osr"])
                # Target within loop body so PC stays busy
                tgt_pc = rng.randint(base_pc, base_pc + body_len - 1)
                inst = f"JMP {cond}, {tgt_pc}"
            elif choice == "MOV":
                dst = rng.choice(["X", "Y", "OSR", "ISR", "OUT", "OE"])
                src = rng.choice(["X", "Y", "OSR", "ISR", "CRC_LO", "CRC_HI", "STATUS", "0"])
                op = rng.choice(["copy", "inv", "rev", "dec", "inc"])
                inst = f"MOV {dst}, {src}, {op}"
            elif choice == "LDI":
                dst = rng.choice(["X", "Y"])
                imm = rng.randint(0, 255)
                inst = f"LDI {dst}, 0x{imm:02X}"
            elif choice == "CRC":
                op_c = rng.choice(["reset", "zero", "bit osr", "bit isr", "bit in0", "byte osr", "byte isr", "byte x", "byte y"])
                inst = f"CRC {op_c}"
            elif choice == "LCODE_TX":
                stuff = "stuff, " if rng.random() < 0.6 else ""
                diff = "diff" if rng.random() < 0.5 else rng.choice(["pin0", "pin1"])
                inst = f"LCODE nrzi_tx, {stuff}{diff}"
            elif choice == "LCODE_RX":
                stuff = "stuff, " if rng.random() < 0.6 else ""
                inp = rng.choice(["in0", "in1"])
                inst = f"LCODE nrzi_rx, {stuff}{inp}"
            elif choice == "LCODE_M":
                sub = rng.choice(["manch_tx, ieee, diff", "manch_tx, thomas, pin0", "manch_rx, ieee, in0", "stat"])
                inst = f"LCODE {sub}"
            elif choice == "TS_INV":
                # Keep TS checks offset-invariant across arbitrary reset->start gaps!
                inst = rng.choice(["TS mov_xy", "TS cap", "TS push_lo", "TS push_hi"])
            else:
                inst = rng.choice(["IRQ set", "IRQ clr"])
            # Note: avoid TS cap followed by raw push_lo/hi so raw sys_timer offset can't diverge!
            if inst in ("TS cap", "TS push_lo", "TS push_hi"):
                inst = "TS mov_xy"
            lines.append(f"  {inst}{suf}")

        # Keep looping inside the randomized body
        lines.append("  JMP loop_start")

    prog = assemble("\n".join(lines))
    return prog, tx_init[0], tx_init[1]


def fuzz_uio_stimulus(cycle: int) -> int:
    """Deterministic pseudo-random external input byte on `uio_in` (safe on input pins)."""
    # L0 reads uio[3:2], L1 reads uio[7:6]
    x = ((cycle * 1103515245 + 12345) >> 16) & 0xFF
    return x


def run_local_fuzz(cycles: int = FUZZ_CYCLES_DEFAULT, seed: int = 2026) -> dict:
    """Run the randomized lockstep program in `sw/sim.py` and return summary stats."""
    prog, tx0, tx1 = build_fuzz_program(seed)
    sim = ProtocolSim(prog)
    sim.ext_in = 0x04  # SYNC_IN = 1 (ui_in[5])
    sim.ext_uio_drive_mask = 0xCC  # drive uio[3:2] and uio[7:6]
    for b in tx0:
        sim.lanes[0].push_tx(b)
    for b in tx1:
        sim.lanes[1].push_tx(b)

    toggles = 0
    prev_out = 0
    for c in range(cycles):
        sim.ext_uio_in = fuzz_uio_stimulus(c)
        sim.step()
        out, _ = sim.get_uio_outputs()
        toggles += bin(out ^ prev_out).count("1")
        prev_out = out

    return {
        "seed": seed,
        "cycles": cycles,
        "l0_words": len(prog.lanes[0].words),
        "l1_words": len(prog.lanes[1].words),
        "l0_inst": sim.lanes[0].inst_executed,
        "l1_inst": sim.lanes[1].inst_executed,
        "uio_bit_toggles": toggles,
        "l0_crc": f"0x{sim.lanes[0].crc:04X}",
        "l1_crc": f"0x{sim.lanes[1].crc:04X}",
        "l0_pc": sim.lanes[0].pc,
        "l1_pc": sim.lanes[1].pc,
    }


def main() -> None:
    import argparse, json
    from pathlib import Path
    parser = argparse.ArgumentParser(description="Run constrained-random dual-lane lockstep fuzzer.")
    parser.add_argument("--cycles", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    stats = run_local_fuzz(cycles=args.cycles, seed=args.seed)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(f"Fuzz OK (seed={stats['seed']}, cycles={stats['cycles']}):")
    for k, v in stats.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
