"""Real-Verilog RTL Mutation Testing Suite (`test/rtl_mutation_test.py` — 12 mutants).

Injects 12 realistic RTL bugs directly into isolated temporary copies of `src/*.v`
and executes targeted `cocotb` simulations via Icarus Verilog against the pinned
IHP behavioral SRAM Verilog models (`512x16` and `256x16`), verifying every mutant
is killed by the actual hardware testbench (NOT just the Python golden model).

If `iverilog` is absent locally, degrades explicitly with `PENDING_CI_RUN`.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import List


@dataclass(frozen=True)
class RtlMutant:
    mid: str
    rel_file: str
    old: str
    new: str
    cocotb_test: str


MUTANTS: List[RtlMutant] = [
    RtlMutant("R01_chip_id_wrong", "src/tt_um_sajitgazula_protocol_emu.v",
              "4'h3: rd_page0 = 8'hA6;", "4'h3: rd_page0 = 8'hA5;",
              "test_spi_loader_chip_id_and_regs"),
    RtlMutant("R02_crc15_can_poly", "src/crc_unit.v",
              "15'h4599", "15'h459B",
              "test_can_frame_hw_crc15"),
    RtlMutant("R03_crc16_usb_poly", "src/crc_unit.v",
              "16'hA001", "16'hA003",
              "test_usb_ls_tx_bitstuff_crc16"),
    RtlMutant("R04_od_drives_high", "src/pin_crossbar.v",
              "next_pad_out[i] = 1'b0;", "next_pad_out[i] = val_src;",
              "test_i2c_400khz_controller"),
    RtlMutant("R05_od_oe_invert", "src/pin_crossbar.v",
              "next_pad_oe[i]  = oe_src & ~val_src;", "next_pad_oe[i]  = oe_src & val_src;",
              "test_i2c_400khz_controller"),
    RtlMutant("R06_imem_wr_while_run", "src/sram_subsystem.v",
              "l0_imem_err <= 1'b1; // illegal write while running",
              "l0_imem_err <= 1'b0; // mutant",
              "test_spi_loader_chip_id_and_regs"),
    RtlMutant("R07_tape_rd_pipe_short", "src/spi_loader.v",
              "if (rd_reload_pipe[3]) begin", "if (rd_reload_pipe[1]) begin",
              "test_spi_loader_chip_id_and_regs"),
    RtlMutant("R08_jmp_xdec_no_dec", "src/protocol_lane.v",
              "3'd2:    begin take_jmp = (reg_x != 8'd0); next_x = reg_x - 8'd1; end",
              "3'd2:    begin take_jmp = (reg_x != 8'd0); end",
              "test_uart_115200_loopback"),
    RtlMutant("R09_nrzi_stuff_at_5", "src/protocol_lane.v",
              "if (op[5] && (stuff_cnt == 3'd6)) begin",
              "if (op[5] && (stuff_cnt == 3'd5)) begin",
              "test_usb_ls_tx_bitstuff_crc16"),
    RtlMutant("R10_frac_div_no_carry", "src/protocol_lane.v",
              "wire [15:0] next_int_cnt = (eff_int - 16'd1) + {15'd0, frac_sum[8]};",
              "wire [15:0] next_int_cnt = (eff_int - 16'd1);",
              "test_uart_back_to_back_12_bytes"),
    RtlMutant("R11_manch_tx_inv", "src/protocol_lane.v",
              "lc_out           = op[5] ? lc_bit : ~lc_bit;",
              "lc_out           = op[5] ? ~lc_bit : lc_bit;",
              "test_eth_10baset_tx"),
    RtlMutant("R12_fifo_full_off_by_one", "src/fifo.v",
              "wire tx_full8  = (tx_cnt8 == 4'd8);",
              "wire tx_full8  = (tx_cnt8 == 4'd7);",
              "test_uart_back_to_back_12_bytes"),
]


def xml_has_failure(xml_path: Path) -> bool:
    if not xml_path.is_file():
        return True
    tree = ET.parse(xml_path)
    return any(True for _ in tree.iter("failure")) or any(True for _ in tree.iter("error"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run real-Verilog RTL mutation tests via cocotb.")
    parser.add_argument("--sram-dir", type=Path, default=Path(os.environ.get("SRAM_VERILOG_DIR", "/tmp/sram_verilog")))
    parser.add_argument("--out", type=Path, default=Path("evidence/rtl_mutants.json"))
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)

    if shutil.which("iverilog") is None or shutil.which("make") is None:
        report = {
            "status": "PENDING_CI_RUN",
            "reason": "iverilog or make not installed locally",
            "killed": None,
            "total": len(MUTANTS),
        }
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        sys.exit(0)

    repo_root = Path(__file__).resolve().parent.parent
    results = []
    killed = 0

    for m in MUTANTS:
        with tempfile.TemporaryDirectory(prefix=f"rmut_{m.mid}_") as td:
            work = Path(td)
            for d in ("src", "sw", "programs"):
                shutil.copytree(repo_root / d, work / d)
            shutil.copytree(
                repo_root / "test",
                work / "test",
                ignore=shutil.ignore_patterns("sim_build", "__pycache__", "*.fst", "*.vcd", "results.xml"),
            )
            target = work / m.rel_file
            txt = target.read_text(encoding="utf-8")
            if m.old not in txt:
                results.append({"id": m.mid, "status": "PATTERN_MISSING", "test": m.cocotb_test})
                print(f"  [MISS    ] {m.mid}")
                continue
            target.write_text(txt.replace(m.old, m.new, 1), encoding="utf-8")
            env = dict(os.environ)
            env["SRAM_VERILOG_DIR"] = str(args.sram_dir)
            env["COCOTB_TEST_FILTER"] = m.cocotb_test
            proc = subprocess.run(
                ["make"],
                cwd=work / "test",
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            res_xml = work / "test" / "results.xml"
            is_killed = (proc.returncode != 0) or xml_has_failure(res_xml)
            if is_killed:
                killed += 1
            results.append({
                "id": m.mid,
                "status": "KILLED" if is_killed else "SURVIVED",
                "test": m.cocotb_test,
                "rc": proc.returncode,
            })
            print(f"  [{'KILLED  ' if is_killed else 'SURVIVED'}] {m.mid} ({m.cocotb_test})")

    report = {
        "suite": "rtl_verilog_cocotb",
        "killed": killed,
        "total": len(MUTANTS),
        "kill_rate_pct": round(100.0 * killed / len(MUTANTS), 2),
        "results": results,
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nRTL Verilog mutation score: {killed}/{len(MUTANTS)} ({report['kill_rate_pct']:.1f}%)")
    sys.exit(0 if killed == len(MUTANTS) else 1)


if __name__ == "__main__":
    main()
