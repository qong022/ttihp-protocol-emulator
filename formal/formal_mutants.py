"""Formal RTL & CDC Mutation Suite (`formal/formal_mutants.py`).

Injects 30 targeted RTL and CDC faults into isolated temporary copies of `src/*.v`
and runs SymbiYosys (`sby`) on the matching formal suite to verify every assertion
actually catches the injected bug (non-vacuous proof check!).

If `sby` is not installed locally (e.g. Windows dev box), exits cleanly with
`PENDING_CI_RUN` JSON instead of faking kills.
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
class FormalMutant:
    name: str
    suite: str
    rel_file: str
    old: str
    new: str
    category: str


MUTANTS: List[FormalMutant] = [
    FormalMutant("M01_drop_raw_rst_clamp", "chip_isolation", "src/pin_crossbar.v",
                 "assign uio_oe  = pad_oe & {8{rst_n & rst_sync2}};",
                 "assign uio_oe  = pad_oe & {8{rst_sync2}};", "CDC/Reset"),
    FormalMutant("M02_drop_sync_rst_clamp", "chip_isolation", "src/pin_crossbar.v",
                 "assign uio_oe  = pad_oe & {8{rst_n & rst_sync2}};",
                 "assign uio_oe  = pad_oe & {8{rst_n}};", "CDC/Reset"),
    FormalMutant("M03_drop_all_rst_clamp", "chip_isolation", "src/pin_crossbar.v",
                 "assign uio_oe  = pad_oe & {8{rst_n & rst_sync2}};",
                 "assign uio_oe  = pad_oe;", "CDC/Reset"),
    FormalMutant("M04_od_allows_high_out", "chip_isolation", "src/pin_crossbar.v",
                 "next_pad_out[i] = 1'b0;",
                 "next_pad_out[i] = val_src;", "OpenDrain"),
    FormalMutant("M05_od_inverts_oe", "chip_isolation", "src/pin_crossbar.v",
                 "next_pad_oe[i]  = oe_src & ~val_src;",
                 "next_pad_oe[i]  = oe_src & val_src;", "OpenDrain"),
    FormalMutant("M06_owner_clash_ignored", "chip_isolation", "src/pin_crossbar.v",
                 "oe_src  = 1'b0;\n                val_src = 1'b0;",
                 "oe_src  = oe_src;\n                val_src = val_src;", "Isolation"),
    FormalMutant("M07_imem_wr_while_run", "core_isa", "src/sram_subsystem.v",
                 "if (l0_run) begin\n                    l0_imem_err <= 1'b1;",
                 "if (1'b0) begin\n                    l0_imem_err <= 1'b1;", "SRAM"),
    FormalMutant("M08_imem_no_err_flag", "core_isa", "src/sram_subsystem.v",
                 "l0_imem_err <= 1'b1; // illegal write while running",
                 "l0_imem_err <= 1'b0; // mutant", "SRAM"),
    FormalMutant("M09_sram_l0_rw_simultaneous", "core_isa", "src/sram_subsystem.v",
                 "sram_l0_ren  <= 1'b0;\n                    sram_l0_addr <= l0_host_wr_addr;",
                 "sram_l0_ren  <= 1'b1;\n                    sram_l0_addr <= l0_host_wr_addr;", "SRAM"),
    FormalMutant("M10_host_ready_skip_holdoff", "hostport", "src/spi_loader.v",
                 "if (cs_high_cnt == 4'd7) begin",
                 "if (cs_high_cnt == 4'd0) begin", "CDC/SPI"),
    FormalMutant("M11_host_ready_ignores_rst_sync", "hostport", "src/spi_loader.v",
                 "end else if (!rst_sync_n) begin\n            host_ready  <= 1'b0;",
                 "end else if (1'b0) begin\n            host_ready  <= 1'b0;", "CDC/Reset"),
    FormalMutant("M12_spi_wr_before_ready", "hostport", "src/spi_loader.v",
                 "if (!host_ready || !cs_active) begin",
                 "if (!cs_active) begin", "CDC/SPI"),
    FormalMutant("M13_spi_miso_leaks_before_ready", "hostport", "src/spi_loader.v",
                 "assign spi_miso = (host_ready && cs_active && byte_idx && !cmd_rw) ? tx_shift[7] : 1'b0;",
                 "assign spi_miso = (host_ready && cs_active && byte_idx && !cmd_rw) ? tx_shift[7] : mosi_sample;", "CDC/SPI"),
    FormalMutant("M14_crc32_wrong_poly", "crc_equiv", "src/crc_unit.v",
                 "32'hEDB88320",
                 "32'hEDB88321", "CRC"),
    FormalMutant("M15_crc16_usb_wrong_poly", "crc_equiv", "src/crc_unit.v",
                 "16'hA001",
                 "16'hA003", "CRC"),
    FormalMutant("M16_crc15_can_wrong_poly", "crc_equiv", "src/crc_unit.v",
                 "15'h4599",
                 "15'h459B", "CRC"),
    FormalMutant("M17_crc_byte_wrong_dir", "crc_equiv", "src/crc_unit.v",
                 "tmp = crc_step_bit(tmp, byte_in[i], crc_mode);",
                 "tmp = crc_step_bit(tmp, byte_in[7 - i], crc_mode);", "CRC"),
    FormalMutant("M18_fifo_full_off_by_one", "fifos", "src/fifo.v",
                 "wire tx_full8  = (tx_cnt8 == 4'd8);",
                 "wire tx_full8  = (tx_cnt8 == 4'd7);", "FIFO"),
    FormalMutant("M19_fjoin_tx_full_wrong", "fifos", "src/fifo.v",
                 "wire j_full16  = (j_cnt16 == 5'd16);",
                 "wire j_full16  = (j_cnt16 == 5'd15);", "FIFO"),
    FormalMutant("M20_reflex_off_leaks_irq", "reflex_ts", "src/reflex_crossbar.v",
                 "default: pick_src = 1'b0;",
                 "default: pick_src = s_l0_irq;", "Reflex"),
    FormalMutant("M21_reflex_l1_crc_swap", "reflex_ts", "src/reflex_crossbar.v",
                 "3'd3:    pick_src = s_l0_crc;",
                 "3'd3:    pick_src = s_l1_crc;", "Reflex"),
    FormalMutant("M22_lct_reset_corrupt", "lct_line", "src/lct_unit.v",
                 "tx_lut[i] <= {4'd0, i[0], i[0], 1'b0, 1'b1};",
                 "tx_lut[i] <= {4'd0, ~i[0], ~i[0], 1'b0, 1'b1};", "LCT"),
    FormalMutant("M23_pwm_channel_swap", "pwm_deadtime", "src/pin_crossbar.v",
                 "4'd1:    begin val_src = l0_out_val[1];  oe_src = l0_out_oe[1]; src_owner = 2'b01; end",
                 "4'd1:    begin val_src = l0_out_val[0];  oe_src = l0_out_oe[1]; src_owner = 2'b01; end", "PWM/DeadTime"),
    FormalMutant("M24_tape_capture_no_err", "tape_sram", "src/sram_subsystem.v",
                 "tape_err <= 1'b1; // illegal host write in capture mode",
                 "tape_err <= 1'b0; // mutant", "TapeSRAM"),
    FormalMutant("M25_l1_imem_wr_while_run", "tape_sram", "src/sram_subsystem.v",
                 "if (l1_run) begin\n                    l1_imem_err <= 1'b1;",
                 "if (1'b0) begin\n                    l1_imem_err <= 1'b1;", "SRAM"),
    FormalMutant("M26_tape_reserved_active", "tape_sram", "src/sram_subsystem.v",
                 "// Reserved mode 2'b11 flags CONFIG_ERR[2]\n                        tape_active <= 1'b0;",
                 "// Mutant: active in reserved mode\n                        tape_active <= 1'b1;", "TapeSRAM"),
    FormalMutant("M27_wait_at_add_sub", "pdl_bounds", "src/protocol_lane.v",
                 "next_wait_at_target = sys_timer + {10'd0, op[5:0]};",
                 "next_wait_at_target = sys_timer - {10'd0, op[5:0]};", "Timing/WAIT_AT"),
    FormalMutant("M28_jmp9_mask_6bit", "pdl_bounds", "src/protocol_lane.v",
                 "OP_JMP9: begin\n                    next_pc       = op;",
                 "OP_JMP9: begin\n                    next_pc       = {3'b000, op[5:0]};", "ISA/JMP9"),
    FormalMutant("M29_reset_sync_single_ff", "reset_glitch", "src/pin_crossbar.v",
                 "rst_sync2 <= rst_sync1;",
                 "rst_sync2 <= 1'b1;", "CDC/Reset"),
    FormalMutant("M30_owner_tape_bypass", "owner_atomic", "src/pin_crossbar.v",
                 "if ((sel <= 4'd7 || sel == 4'd10) && (owner != src_owner)) begin",
                 "if ((sel <= 4'd7) && (owner != src_owner)) begin", "Isolation"),
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run SymbiYosys RTL & CDC mutant suite.")
    parser.add_argument("--out", type=Path, default=Path("evidence/formal_mutants.json"))
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)

    if shutil.which("sby") is None:
        report = {
            "status": "PENDING_CI_RUN",
            "reason": "sby binary not installed on local host",
            "mutants_defined": len(MUTANTS),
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
        with tempfile.TemporaryDirectory(prefix=f"fmut_{m.name}_") as td:
            work = Path(td)
            shutil.copytree(repo_root / "src", work / "src")
            shutil.copytree(repo_root / "formal", work / "formal")
            target = work / m.rel_file
            txt = target.read_text(encoding="utf-8")
            if m.old not in txt:
                results.append({"name": m.name, "suite": m.suite, "category": m.category, "status": "PATTERN_MISSING"})
                continue
            target.write_text(txt.replace(m.old, m.new, 1), encoding="utf-8")
            sby_file = work / "formal" / f"{m.suite}.sby"
            task = "prove" if "prove" in sby_file.read_text(encoding="utf-8").splitlines()[1] else "bmc"
            proc = subprocess.run(
                ["sby", "-f", str(sby_file), task],
                cwd=work / "formal",
                capture_output=True,
                text=True,
                timeout=120,
            )
            is_killed = proc.returncode != 0
            if is_killed:
                killed += 1
            results.append({
                "name": m.name,
                "suite": m.suite,
                "category": m.category,
                "status": "KILLED" if is_killed else "SURVIVED",
                "sby_rc": proc.returncode,
            })
            print(f"  [{'KILLED  ' if is_killed else 'SURVIVED'}] {m.name} ({m.suite})")

    report = {
        "status": "PASS" if killed == len(MUTANTS) else "PARTIAL",
        "killed": killed,
        "total": len(MUTANTS),
        "kill_rate_pct": round(100.0 * killed / len(MUTANTS), 2),
        "results": results,
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Formal mutant score: {killed}/{len(MUTANTS)} ({report['kill_rate_pct']:.1f}%)")
    sys.exit(0 if killed == len(MUTANTS) else 1)


if __name__ == "__main__":
    main()
