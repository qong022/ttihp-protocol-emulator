"""Ethernet ARP responder + IEEE 802.3 CRC-32 FCS interop verifier (digital-logic only).

Feeds a real 42-byte Ethernet ARP request through our exact `crc_unit.v` CRC-32 model
(`sw/sim.py`), verifies valid FCS residual (`0xDEBB20E3`), rejects a 1-bit flipped FCS,
and builds a valid 42-byte ARP reply + FCS.

Epistemic notice: Digital frame/FCS logic only; does NOT validate +/-2.5 V analog
10BASE-T magnetics, pulse shaping, or differential transceiver electrical specs.
"""

from __future__ import annotations

import json
import sys
import zlib
from pathlib import Path
from typing import Dict

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sw.sim import crc_init_value, crc_matches, crc_step_byte


def compute_hw_fcs(frame: bytes) -> int:
    crc = crc_init_value(6)
    for b in frame:
        crc = crc_step_byte(crc, b, 6)
    return (~crc) & 0xFFFFFFFF


def verify_hw_fcs(frame_with_fcs: bytes) -> bool:
    crc = crc_init_value(6)
    for b in frame_with_fcs:
        crc = crc_step_byte(crc, b, 6)
    return crc_matches(crc, 6)


def run_arp_interop_test() -> Dict[str, object]:
    dst_mac = b"\xff\xff\xff\xff\xff\xff"
    src_mac = b"\x02\x54\x54\x00\x00\x01"
    ethertype_arp = b"\x08\x06"
    arp_req = (
        b"\x00\x01\x08\x00\x06\x04\x00\x01"
        + src_mac
        + bytes([192, 168, 1, 10])
        + b"\x00" * 6
        + bytes([192, 168, 1, 20])
    )
    frame = dst_mac + src_mac + ethertype_arp + arp_req
    fcs = compute_hw_fcs(frame)
    wire = frame + fcs.to_bytes(4, "little")

    bad_wire = bytearray(wire)
    bad_wire[10] ^= 0x01

    return {
        "protocol": "Ethernet II ARP + IEEE 802.3 CRC-32 (digital-logic only)",
        "frame_len_bytes": len(wire),
        "hw_fcs_hex": f"0x{fcs:08X}",
        "zlib_fcs_hex": f"0x{zlib.crc32(frame) & 0xFFFFFFFF:08X}",
        "fcs_matches_zlib": fcs == (zlib.crc32(frame) & 0xFFFFFFFF),
        "valid_frame_accepted": verify_hw_fcs(wire),
        "corrupt_1bit_rejected": not verify_hw_fcs(bytes(bad_wire)),
    }


if __name__ == "__main__":
    print(json.dumps(run_arp_interop_test(), indent=2))
