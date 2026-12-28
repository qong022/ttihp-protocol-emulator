"""Golden-Model Mutation Testing Suite (`sw/mutation_test.py` — 40 diverse mutants).

Plants 40 realistic semantic bugs into isolated temporary copies of `sw/sim.py`
(ALU, branch, delay, CRC-8/16/15/MAXIM/5/32, residuals, LCT, LCODE, TS, WAIT_AT,
REFLEX, FJOIN, PIN_OWNER, OD clamp, reset clamp, Tape SRAM, fractional divider,
prefetch loop buffer, CSR/shift directions) and verifies the pytest suite kills them.

Honesty note: Mutants target the Python golden reference model (`sw/sim.py`).
Separate RTL/CDC formal mutants live in `formal/formal_mutants.py` (22 SBY mutants).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List


@dataclass(frozen=True)
class Mutant:
    mid: str
    old: str
    new: str
    tests: str = "sw/test_toolchain.py sw/test_v3_features.py sw/test_protocols.py"


MUTANTS: List[Mutant] = [
    Mutant("G01_crc8_poly", "return (nxt ^ 0x07) if fb else nxt", "return (nxt ^ 0x09) if fb else nxt", "sw/test_toolchain.py"),
    Mutant("G02_crc16_ccitt_poly", "return (nxt ^ 0x1021) if fb else nxt", "return (nxt ^ 0x1023) if fb else nxt", "sw/test_toolchain.py"),
    Mutant("G03_crc15_can_poly", "return (nxt ^ 0x4599) if fb else nxt", "return (nxt ^ 0x459B) if fb else nxt", "sw/test_toolchain.py"),
    Mutant("G04_crc8_maxim_poly", "return (nxt ^ 0x8C) if fb else nxt", "return (nxt ^ 0x8E) if fb else nxt", "sw/test_toolchain.py"),
    Mutant("G05_crc5_usb_poly", "return (nxt ^ 0x14) if fb else nxt", "return (nxt ^ 0x16) if fb else nxt", "sw/test_toolchain.py"),
    Mutant("G06_crc16_usb_poly", "return (nxt ^ 0xA001) if fb else nxt", "return (nxt ^ 0xA003) if fb else nxt", "sw/test_toolchain.py"),
    Mutant("G07_crc32_poly", "return (nxt ^ 0xEDB88320) if fb else nxt", "return (nxt ^ 0xEDB88321) if fb else nxt", "sw/test_v3_features.py"),
    Mutant("G08_crc32_residual", "return (crc & 0xFFFFFFFF) == 0xDEBB20E3", "return (crc & 0xFFFFFFFF) == 0x2144DF1C", "sw/test_v3_features.py"),
    Mutant("G09_crc16_usb_init", "if mode in (1, 5):\n        return 0x0000FFFF", "if mode in (1, 5):\n        return 0x00000000", "sw/test_toolchain.py"),
    Mutant("G10_crc32_init", "if mode == 6:\n        return 0xFFFFFFFF", "if mode == 6:\n        return 0x00000000", "sw/test_v3_features.py"),
    Mutant("G11_crc_byte_refl_dir", "if mode in (3, 4, 5, 6):", "if mode in (3, 4, 5):", "sw/test_v3_features.py"),
    Mutant("G12_crc5_usb_init", "if mode == 4:\n        return 0x0000001F", "if mode == 4:\n        return 0x00000000", "sw/test_toolchain.py"),
    Mutant("G13_od_allows_high", "final_val = 0\n            else:", "final_val = val\n            else:", "sw/test_toolchain.py"),
    Mutant("G14_od_oe_invert", "final_oe = 1 if (oe and not val) else 0", "final_oe = 1 if (oe and val) else 0", "sw/test_toolchain.py"),
    Mutant("G15_reset_clamp_drop", "clamp = 0xFF if (self.rst_n and self.rst_sync2) else 0x00", "clamp = 0xFF", "sw/test_v3_features.py"),
    Mutant("G16_reset_sync_drop", "clamp = 0xFF if (self.rst_n and self.rst_sync2) else 0x00", "clamp = 0xFF if self.rst_n else 0x00", "sw/test_v3_features.py"),
    Mutant("G17_pin_owner_ignore", "if (sel <= 7 or sel == 10) and owner != src_owner:", "if False:", "sw/test_v3_features.py"),
    Mutant("G18_fjoin_tx_cap_8", "if self.fjoin_tx and not self.fjoin_rx:\n            return 16", "if self.fjoin_tx and not self.fjoin_rx:\n            return 8", "sw/test_v3_features.py"),
    Mutant("G19_fjoin_rx_tx_open", "if self.fjoin_rx and not self.fjoin_tx:\n            return 0", "if self.fjoin_rx and not self.fjoin_tx:\n            return 8", "sw/test_v3_features.py"),
    Mutant("G20_delay_skip", "if lane.delay_cnt > 0:\n                lane.delay_cnt -= 1", "if False:\n                lane.delay_cnt -= 1", "sw/test_toolchain.py"),
    Mutant("G21_jmp_xdec_no_dec", "take = lane.x != 0\n                    nxt_x = (lane.x - 1) & 0xFF", "take = lane.x != 0", "sw/test_toolchain.py"),
    Mutant("G22_jmp_xeq0_inv", "take = lane.x == 0", "take = lane.x != 0", "sw/test_protocols.py"),
    Mutant("G23_jmp9_mask_6bit", "next_pc = op & 0x1FF", "next_pc = op & 0x3F", "sw/test_v3_features.py"),
    Mutant("G24_mov_inv_noop", "res = (~src_val) & 0xFF", "res = src_val & 0xFF", "sw/test_toolchain.py"),
    Mutant("G25_mov_rev_noop", "res = bit_reverse8(src_val)", "res = src_val & 0xFF", "sw/test_toolchain.py"),
    Mutant("G26_mov_inc_dec", "res = (src_val + 1) & 0xFF", "res = (src_val - 1) & 0xFF", "sw/test_toolchain.py"),
    Mutant("G27_mov_dec_inc", "res = (src_val - 1) & 0xFF", "res = (src_val + 1) & 0xFF", "sw/test_toolchain.py"),
    Mutant("G28_frac_div_no_carry", "lane.int_cnt = eff_int - 1 + ((s >> 8) & 1)", "lane.int_cnt = eff_int - 1", "sw/test_toolchain.py"),
    Mutant("G29_fifo_push_drops_ovf", "self.tx_ovf = True\n            return False", "return True", "sw/test_v3_features.py"),
    Mutant("G30_lct_tx_ignore_consume", "if ent & 1:\n                            nxt_osr =", "if False:\n                            nxt_osr =", "sw/test_v3_features.py"),
    Mutant("G31_lct_rx_drop_valid", "if (ent >> 2) & 1:\n                        db =", "if False:\n                        db =", "sw/test_v3_features.py"),
    Mutant("G32_nrzi_stuff_at_5", "lane.stuff_cnt == 6", "lane.stuff_cnt == 5", "sw/test_toolchain.py"),
    Mutant("G33_manch_tx_inv", "lc_out = lc_bit if thomas else (lc_bit ^ 1)", "lc_out = (lc_bit ^ 1) if thomas else lc_bit", "sw/test_toolchain.py"),
    Mutant("G34_ts_delta_zero", "delta = (self.sys_timer - lane.ts_cap) & 0xFFFF", "delta = 0", "sw/test_toolchain.py"),
    Mutant("G35_wait_at_add_zero", "nxt_wat = (self.sys_timer + (op & 0x3F)) & 0xFFFF", "nxt_wat = self.sys_timer & 0xFFFF", "sw/test_v3_features.py"),
    Mutant("G36_wait_at_edge_ret_1", "nxt_x = 0\n                        nxt_wat_act = False", "nxt_x = 1\n                        nxt_wat_act = False", "sw/test_v3_features.py"),
    Mutant("G37_reflex_l0_irq_off", "if sel == 1:\n            return self.lanes[0].irq", "if sel == 1:\n            return False", "sw/test_v3_features.py"),
    Mutant("G38_tape_rle_no_write", "self.tape_mem[self.tape_ptr] = ((self._cap_prev & 0xFF) << 8) | (self._cap_run & 0xFF)\n                        self.tape_last_addr = self.tape_ptr", "pass", "sw/test_v3_features.py"),
    Mutant("G39_push_crc_b2_wrong_shift", "(lane.crc >> 16) & 0xFF", "(lane.crc >> 8) & 0xFF", "sw/test_v3_features.py"),
    Mutant("G40_push_crc_b3_wrong_shift", "(lane.crc >> 24) & 0xFF", "(lane.crc >> 16) & 0xFF", "sw/test_v3_features.py"),
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 40-mutant golden-model mutation suite.")
    parser.add_argument("--out", type=Path, default=Path("evidence/golden_mutants.json"))
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)

    repo_root = Path(__file__).resolve().parent.parent
    orig_sim = (repo_root / "sw" / "sim.py").read_text(encoding="utf-8")

    results = []
    killed = 0
    for m in MUTANTS:
        if m.old not in orig_sim:
            results.append({"id": m.mid, "status": "PATTERN_MISSING"})
            print(f"  [MISS    ] {m.mid}")
            continue
        with tempfile.TemporaryDirectory(prefix=f"gmut_{m.mid}_") as td:
            work = Path(td)
            shutil.copytree(repo_root / "sw", work / "sw")
            shutil.copytree(repo_root / "programs", work / "programs")
            (work / "sw" / "sim.py").write_text(orig_sim.replace(m.old, m.new, 1), encoding="utf-8")
            cmd = [sys.executable, "-m", "pytest", "-q", "-x", "--no-header"] + m.tests.split()
            proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=60)
            is_killed = proc.returncode != 0
            if is_killed:
                killed += 1
            results.append({"id": m.mid, "status": "KILLED" if is_killed else "SURVIVED"})
            print(f"  [{'KILLED  ' if is_killed else 'SURVIVED'}] {m.mid}")

    report = {
        "suite": "golden_model_sw_sim_py",
        "killed": killed,
        "total": len(MUTANTS),
        "kill_rate_pct": round(100.0 * killed / len(MUTANTS), 2),
        "results": results,
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nGolden-model mutation score: {killed}/{len(MUTANTS)} ({report['kill_rate_pct']:.1f}%)")
    sys.exit(0 if killed == len(MUTANTS) else 1)


if __name__ == "__main__":
    main()
