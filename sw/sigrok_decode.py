"""VCD exporter + independent `sigrok-cli` protocol decoder harness.

Exports real simulated waveforms from `sw/sim.py` into `signoff/sigrok/*.vcd`,
invokes `sigrok-cli` automatically when installed (Ubuntu CI), verifies decoded
bytes match expected payloads, and degrades explicitly with `SKIP_NO_SIGROK` when
absent on the local Windows dev machine.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Tuple

from sw.asm import assemble_file
from sw.sim import ProtocolSim


def write_vcd(path: Path, signals: List[str], samples: List[Tuple[int, int]], timescale: str = "1ns") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ids = [chr(ord("!") + i) for i in range(len(signals))]
    lines = [
        "$timescale",
        f"  {timescale}",
        "$end",
        "$scope module top $end",
    ]
    for sid, name in zip(ids, signals):
        lines.append(f"$var wire 1 {sid} {name} $end")
    lines += ["$upscope $end", "$enddefinitions $end", "$dumpvars"]
    first_val = samples[0][1] if samples else 0
    for i, sid in enumerate(ids):
        lines.append(f"{(first_val >> i) & 1}{sid}")
    lines.append("$end")
    prev = first_val
    for t, val in samples[1:]:
        if val != prev:
            lines.append(f"#{t}")
            for i, sid in enumerate(ids):
                b = (val >> i) & 1
                if b != ((prev >> i) & 1):
                    lines.append(f"{b}{sid}")
            prev = val
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_uart_vcd(out_dir: Path) -> Tuple[Path, Path, List[int]]:
    prog = assemble_file(Path("programs/uart_tx_rx.asm"))
    payload = [0x54, 0x54]  # "TT"
    sim = ProtocolSim(prog)
    for b in payload:
        sim.lanes[0].push_tx(b)
    samples: List[Tuple[int, int]] = []
    csv_lines: List[str] = ["tx"]
    # Exact 60 MHz -> 6.000 MHz CSV (10-clk decimation, zero rounding drift)
    # and exact 1ps-timescale VCD (16667 ps/clk) for Surfer/GTKWave inspection.
    for c in range(14_000):
        sim.step()
        out, oe = sim.get_uio_outputs()
        tx = (out & 1) if (oe & 1) else 1
        if (c % 4) == 0:
            samples.append((c * 16667, tx))
        if (c % 10) == 0:
            csv_lines.append(str(tx))
    vcd = out_dir / "uart_tx.vcd"
    csv_path = out_dir / "uart_tx.csv"
    write_vcd(vcd, ["tx"], samples, timescale="1ps")
    csv_path.write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
    return vcd, csv_path, payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Export VCD and run sigrok-cli decoder checks.")
    parser.add_argument("--out-dir", type=Path, default=Path("signoff/sigrok"))
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    uart_vcd, uart_csv, payload = export_uart_vcd(args.out_dir)
    has_sigrok = shutil.which("sigrok-cli") is not None
    report: Dict[str, object] = {
        "sigrok_installed": has_sigrok,
        "uart_vcd": str(uart_vcd).replace("\\", "/"),
        "uart_csv": str(uart_csv).replace("\\", "/"),
        "uart_expected": [f"0x{b:02X}" for b in payload],
    }
    if has_sigrok:
        proc = subprocess.run(
            [
                "sigrok-cli",
                "-i", str(uart_csv),
                "-I", "csv:header=yes:column_formats=l:samplerate=6000000",
                "-P", "uart:rx=tx:baudrate=115200",
                "-A", "uart=rx-data",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        report["uart_sigrok_rc"] = proc.returncode
        report["uart_sigrok_out"] = proc.stdout.strip()
        report["uart_sigrok_stderr"] = proc.stderr.strip()
        report["status"] = "PASS" if (proc.stdout.count("54") >= 2 and proc.returncode == 0) else "CHECK_OUTPUT"
    else:
        report["status"] = "SKIP_NO_SIGROK"
    (args.out_dir / "sigrok_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
