"""One-command judge replay (`make judge-demo` / `python sw/judge_demo.py`).

Completes in <5 seconds from a fresh clone:
  1. Compiles `programs/eth_10baset.pdl` via proof-carrying `sw/pdlcc.py` (+ Lean cert)
  2. Exhaustively proves the `manchester` LCT table via `sw/lct.py`
  3. Runs `Tape-Teach` blind capture -> infer -> synthesize -> 0-jitter hot-swap
  4. Runs `Wave2Lane` WaveDrom -> `.asm` round-trip check
  5. Simulates 10BASE-T IEEE 802.3 CRC-32 FCS + OpenOCD/ARP digital interop
  6. Counts all 100 `.asm` + 6 `.pdl` protocol programs & checks `sigrok-cli`
"""

from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sw.asm import assemble_file  # noqa: E402
from sw.interop.eth_arp_responder import run_arp_interop_test  # noqa: E402
from sw.interop.openocd_bitbang import make_idcode_scan_stream, run_remote_bitbang_session  # noqa: E402
from sw.lct import LIBRARY, prove_lct  # noqa: E402
from sw.pdlcc import compile_pdl  # noqa: E402
from sw.sim import ProtocolSim  # noqa: E402
from sw.tape_teach import run_tape_teach  # noqa: E402
from sw.wave2lane import compile_wavedrom  # noqa: E402
import json  # noqa: E402


def render_ascii_wave(label: str, bits: list[int]) -> str:
    hi = "".join("‾‾" if b else "  " for b in bits)
    lo = "".join("  " if b else "__" for b in bits)
    return f"  {label:10s} |{hi}|\n  {'':10s} |{lo}|"


def main() -> None:
    t0 = time.perf_counter()
    print("=" * 74)
    print("Protocol Synthesis Engine v4-crown — Judge One-Command Replay")
    print("NOTICE: Unfabricated ASIC (frozen v3-rtl-freeze 63c1079; zero RTL edits)")
    print("=" * 74)

    pdl_path = REPO_ROOT / "programs" / "eth_10baset.pdl"
    res = compile_pdl(pdl_path.read_text(encoding="utf-8"), name=pdl_path.name)
    print(f"[1/6] pdlcc WCET check: {res.certificate['status']} ({res.word_count} words)")
    for b in res.certificate["budgets"]:
        print(f"      @budget {b['name']}: {b['wcet_cycles']} <= {b['budget_cycles']} cycles [{b['verdict']}]")

    receipt = prove_lct(LIBRARY["manchester"])
    print(f"[2/6] LCT proof (manchester): {receipt.label} | R_max={receipt.max_edge_free_run} | tol=+/-{receipt.cdr_clock_tol_pct:.2f}%")

    tt = run_tape_teach(seed=879826646236892377)
    print(
        f"[3/6] Tape-Teach (seed {tt['seed']}): rle_words={tt['tape_words_captured']} "
        f"| recovered={tt['exact_bits_recovered']} | pdlcc={tt['pdlcc_status']} "
        f"| ack={tt['valid_ack_high_cycles']} cyc | l0_jitter={tt['l0_max_jitter_cycles']} cyc"
    )

    wd_spec = json.loads((REPO_ROOT / "examples" / "wavedrom" / "spi_mode0_burst.json").read_text(encoding="utf-8"))
    w2l = compile_wavedrom(wd_spec)
    print(f"[4/6] Wave2Lane (spi_mode0_burst.json): round_trip={'PASS' if w2l.round_trip_pass else 'FAIL'} ({w2l.slots_matched}/{w2l.total_slots * len(w2l.signal_names)} slots, {w2l.word_count} words)")

    prog = assemble_file(REPO_ROOT / "programs" / "eth_10baset_tx.asm")
    sim = ProtocolSim(prog)
    sim.lanes[0].push_tx(0x55)
    sim.lanes[0].push_tx(0xD5)
    txp, txn = [], []
    for c in range(100):
        sim.step()
        out, oe = sim.get_uio_outputs()
        if (oe & 3) == 3 and (c % 3) == 0 and len(txp) < 28:
            txp.append(out & 1)
            txn.append((out >> 1) & 1)
    print("[5/6] 10BASE-T 10.000 Mbit/s Manchester (3 clk = 50.0 ns/half-bit):")
    print(render_ascii_wave("TX+ (L0)", txp))
    print(render_ascii_wave("TX- (diff)", txn))

    arp = run_arp_interop_test()
    jtag = run_remote_bitbang_session(make_idcode_scan_stream())
    asm_n = len(list((REPO_ROOT / "programs").glob("*.asm")))
    pdl_n = len(list((REPO_ROOT / "programs").glob("*.pdl")))
    sig = "FOUND" if shutil.which("sigrok-cli") else "NOT INSTALLED LOCALLY (runs in CI test.yaml)"
    print(f"[6/6] Firmwares: {asm_n} .asm + {pdl_n} .pdl | ARP CRC-32={arp['hw_fcs_hex']} | OpenOCD IDCODE={jtag['idcode_hex']} | sigrok-cli={sig}")
    print(f"Done in {time.perf_counter() - t0:.2f}s.")


if __name__ == "__main__":
    main()
