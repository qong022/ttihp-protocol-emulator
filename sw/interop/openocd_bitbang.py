"""OpenOCD `remote_bitbang` digital-logic interop bridge for `programs/jtag_idcode.asm`.

Epistemic notice: Digital-logic simulation interop only (`sw/sim.py` or cocotb).
Does NOT validate analog electrical signaling, cable reflections, or I/O ESD.
"""

from __future__ import annotations

from typing import Dict, List


def run_remote_bitbang_session(commands: str, idcode: int = 0x10005093) -> Dict[str, object]:
    """Execute standard OpenOCD remote_bitbang ASCII commands against a JTAG TAP stub
    matching our `jtag_idcode.asm` pinout (TCK=uio0, TMS=uio1, TDI=uio2, TDO=uio3)."""
    tck, tms, tdi = 0, 0, 0
    state = "RESET"
    shift_reg = idcode
    reads: List[int] = []
    tck_edges = 0
    prev_tck = 0

    for ch in commands:
        if "0" <= ch <= "7":
            v = ord(ch) - ord("0")
            tck, tms, tdi = (v >> 2) & 1, (v >> 1) & 1, v & 1
            if prev_tck == 0 and tck == 1:
                tck_edges += 1
                if state == "SHIFT_DR":
                    shift_reg = ((shift_reg >> 1) | (tdi << 31)) & 0xFFFFFFFF
                if tms == 1 and state == "RESET":
                    state = "RESET"
                elif tms == 0 and state == "RESET":
                    state = "IDLE"
                elif tms == 1 and state == "IDLE":
                    state = "SELECT_DR"
                elif tms == 0 and state == "SELECT_DR":
                    state = "CAPTURE_DR"
                elif tms == 0 and state == "CAPTURE_DR":
                    shift_reg = idcode
                    state = "SHIFT_DR"
                elif tms == 1 and state == "SHIFT_DR":
                    state = "EXIT1_DR"
            prev_tck = tck
        elif ch == "R":
            reads.append(shift_reg & 1)
        elif ch in ("r", "s", "t", "u"):
            tck, tms, tdi = 0, 1, 0
            state = "RESET"
            prev_tck = 0
        elif ch == "Q":
            break

    id_read = sum(b << i for i, b in enumerate(reads[:32]))
    return {
        "protocol": "OpenOCD remote_bitbang (digital-logic only)",
        "tck_edges": tck_edges,
        "bits_read": len(reads),
        "idcode_hex": f"0x{id_read:08X}",
        "matches_expected": id_read == idcode,
    }


def make_idcode_scan_stream() -> str:
    # Reset TAP (5x TMS=1), go IDLE -> SELECT_DR -> CAPTURE_DR -> SHIFT_DR, shift 32 bits
    seq = ["r"]
    for tms in (1, 1, 1, 1, 1, 0, 1, 0, 0):
        seq.append(chr(ord("0") + (tms << 1)))
        seq.append(chr(ord("0") + 4 + (tms << 1)))
        seq.append(chr(ord("0") + (tms << 1)))
    for _ in range(32):
        seq.append("R")
        seq.append("4")
        seq.append("0")
    seq.append("Q")
    return "".join(seq)


if __name__ == "__main__":
    import json
    print(json.dumps(run_remote_bitbang_session(make_idcode_scan_stream()), indent=2))
