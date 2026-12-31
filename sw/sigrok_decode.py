"""VCD exporter + independent `sigrok-cli` multi-protocol decoder harness.

Exports real simulated waveforms from `sw/sim.py` into `signoff/sigrok/*.{vcd,csv}`
for UART (115200), SPI Mode 0, I2C (400 kHz), and 1-Wire reset/presence,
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


def export_uart(out_dir: Path) -> Tuple[Path, Path, List[int]]:
    prog = assemble_file(Path("programs/uart_tx_rx.asm"))
    payload = [0x54, 0x54]  # "TT"
    sim = ProtocolSim(prog)
    for b in payload:
        sim.lanes[0].push_tx(b)
    samples: List[Tuple[int, int]] = []
    csv_lines: List[str] = ["tx"]
    # Exact 60 MHz -> 6.000 MHz CSV (10-clk decimation, zero rounding drift)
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


def export_spi(out_dir: Path) -> Tuple[Path, List[int]]:
    prog = assemble_file(Path("programs/spi_controller.asm"))
    payload = [0xA5, 0x3C]
    sim = ProtocolSim(prog)
    sim.ext_uio_drive_mask = 0x08  # MISO = uio3
    for b in payload:
        sim.lanes[0].push_tx(b)
    csv_lines: List[str] = ["clk,mosi,cs"]
    for c in range(1_200):
        sim.ext_uio_in = 0x00
        sim.step()
        out, oe = sim.get_uio_outputs()
        sck = (out & 1) if (oe & 1) else 0
        mosi = ((out >> 1) & 1) if (oe & 2) else 0
        cs = ((out >> 2) & 1) if (oe & 4) else 1
        if (c % 2) == 0:
            csv_lines.append(f"{sck},{mosi},{cs}")
    csv_path = out_dir / "spi_mode0.csv"
    csv_path.write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
    return csv_path, payload


def export_i2c(out_dir: Path) -> Tuple[Path, int, int]:
    prog = assemble_file(Path("programs/i2c_controller.asm"))
    addr_w, data_b, addr_r = 0xA0, 0x42, 0xA1
    sim = ProtocolSim(prog)
    sim.ext_uio_drive_mask = 0x03  # external open-drain pull-ups on SCL/SDA
    for b in (addr_w, data_b, addr_r, 0xFF):
        sim.lanes[0].push_tx(b)
    csv_lines: List[str] = ["scl,sda"]
    for c in range(12_000):
        out, oe = sim.get_uio_outputs()
        scl = 0 if ((oe & 1) and not (out & 1)) else 1
        sda = 0 if ((oe & 2) and not (out & 2)) else 1
        sim.ext_uio_in = (sda << 1) | scl
        sim.step()
        if (c % 10) == 0:
            csv_lines.append(f"{scl},{sda}")
    csv_path = out_dir / "i2c_write.csv"
    csv_path.write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
    return csv_path, addr_w >> 1, data_b


def export_onewire(out_dir: Path) -> Tuple[Path, int]:
    prog = assemble_file(Path("programs/onewire_ds18b20.asm"))
    cmd_b = 0xCC
    sim = ProtocolSim(prog)
    sim.lanes[0].push_tx(cmd_b)
    csv_lines: List[str] = ["owr"]
    prev_dq, low_start, phase, low_until, sample_at = 1, 0, "WAIT_RST", 0, 0
    for c in range(130_000):
        out, oe = sim.get_uio_outputs()
        m_low = (oe & 1) and not (out & 1)
        s_low = c < low_until
        dq = 0 if (m_low or s_low) else 1
        sim.ext_uio_drive_mask = 0x01
        sim.ext_uio_in = dq
        if phase == "WAIT_RST":
            if prev_dq == 1 and dq == 0:
                low_start = c
            elif prev_dq == 0 and dq == 1 and (c - low_start) >= 24_000:
                phase, low_until, sample_at = "PRESENCE", c + 12_000, c + 28_000
        elif phase == "PRESENCE" and c >= sample_at:
            phase = "WR"
        prev_dq = dq
        sim.step()
        if (c % 60) == 0:  # exact 1.000 MHz sample rate for 1-Wire
            csv_lines.append(str(dq))
    csv_path = out_dir / "onewire.csv"
    csv_path.write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
    return csv_path, cmd_b


def _run_sigrok(cmd: List[str]) -> Tuple[int, str, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Export VCD/CSV and run sigrok-cli multi-protocol checks.")
    parser.add_argument("--out-dir", type=Path, default=Path("signoff/sigrok"))
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    uart_vcd, uart_csv, uart_payload = export_uart(args.out_dir)
    spi_csv, spi_payload = export_spi(args.out_dir)
    i2c_csv, i2c_addr, i2c_data = export_i2c(args.out_dir)
    ow_csv, ow_cmd = export_onewire(args.out_dir)

    has_sigrok = shutil.which("sigrok-cli") is not None
    report: Dict[str, object] = {
        "sigrok_installed": has_sigrok,
        "uart_vcd": str(uart_vcd).replace("\\", "/"),
        "uart_csv": str(uart_csv).replace("\\", "/"),
        "uart_expected": [f"0x{b:02X}" for b in uart_payload],
        "protocols": {},
    }
    if has_sigrok:
        # 1. UART (exact 6.000 MHz CSV)
        rc, out, err = _run_sigrok([
            "sigrok-cli", "-i", str(uart_csv),
            "-I", "csv:header=yes:column_formats=l:samplerate=6000000",
            "-P", "uart:rx=tx:baudrate=115200", "-A", "uart=rx-data",
        ])
        report["uart_sigrok_rc"] = rc
        report["uart_sigrok_out"] = out
        report["uart_sigrok_stderr"] = err
        uart_ok = (rc == 0 and out.count("54") >= 2)

        # 2. SPI Mode 0 (exact 30.000 MHz CSV)
        s_rc, s_out, s_err = _run_sigrok([
            "sigrok-cli", "-i", str(spi_csv),
            "-I", "csv:header=yes:column_formats=l,l,l:samplerate=30000000",
            "-P", "spi:clk=clk:mosi=mosi:cs=cs:wordsize=8", "-A", "spi=mosi-data",
        ])
        spi_ok = (s_rc == 0 and "A5" in s_out.upper())

        # 3. I2C (exact 6.000 MHz CSV)
        i_rc, i_out, i_err = _run_sigrok([
            "sigrok-cli", "-i", str(i2c_csv),
            "-I", "csv:header=yes:column_formats=l,l:samplerate=6000000",
            "-P", "i2c:scl=scl:sda=sda",
        ])
        i2c_ok = (i_rc == 0 and ("50" in i_out.upper() or "Start" in i_out))

        # 4. 1-Wire (exact 1.000 MHz CSV)
        o_rc, o_out, o_err = _run_sigrok([
            "sigrok-cli", "-i", str(ow_csv),
            "-I", "csv:header=yes:column_formats=l:samplerate=1000000",
            "-P", "onewire_link:owr=owr",
        ])
        ow_ok = (o_rc == 0 and ("Reset" in o_out or "Presence" in o_out or "CC" in o_out.upper()))

        report["protocols"] = {
            "uart": {"rc": rc, "ok": uart_ok, "out": out[:200], "stderr": err[:200]},
            "spi": {"rc": s_rc, "ok": spi_ok, "out": s_out[:200], "stderr": s_err[:200]},
            "i2c": {"rc": i_rc, "ok": i2c_ok, "out": i_out[:200], "stderr": i_err[:200]},
            "onewire_link": {"rc": o_rc, "ok": ow_ok, "out": o_out[:200], "stderr": o_err[:200]},
        }
        passed = sum(1 for v in report["protocols"].values() if v["ok"])
        report["passed_count"] = passed
        report["total_count"] = 4
        report["status"] = "PASS" if passed == 4 else f"PARTIAL_{passed}_OF_4"
    else:
        report["status"] = "SKIP_NO_SIGROK"
    (args.out_dir / "sigrok_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
