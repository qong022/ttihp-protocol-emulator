"""Exhaustive Finite-State Line-Coding Lookup Table (`LCT`) Builder & Prover.

Models the exact `src/lct_unit.v` hardware table format:
  - TX LUT (32 x 8-bit, index `(tx_state << 1) | tx_sym`):
      [7:4] next_state, [3:2] out_bits (phase0=bit2, phase1=bit3),
      [1] out_len_is_2 (emit phase0 then phase1), [0] consume_in_bit
  - RX LUT (32 x 8-bit, index `(rx_state << 1) | rx_sym`):
      [7:4] next_state, [3] data_bit, [2] data_valid, [1] err_flag, [0] reserved

Exhaustively traverses every reachable `(tx_state, rx_state)` tuple across the
coupled TX+RX automaton to prove:
  1. Exact lossless symbol round-trip recovery (`recovered == [d]`, `err_flag == 0`).
  2. Exact maximum edge-free run length `R_max` (in line symbols) over all infinite walks.
  3. Theoretical CDR clock-error tolerance `+/- (50 / R_max)%` (half-symbol margin).

Any user-supplied custom table outside the verified library is explicitly labeled
`"tested, not proved"` unless it passes `prove_lct(...)`.
"""

from __future__ import annotations

import argparse
import json
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple


def pack_tx(next_state: int, p0: int, p1: int = 0, len2: bool = False, consume: bool = True) -> int:
    return (
        ((next_state & 0xF) << 4)
        | ((p1 & 1) << 3)
        | ((p0 & 1) << 2)
        | ((1 if len2 else 0) << 1)
        | (1 if consume else 0)
    )


def pack_rx(next_state: int, data_bit: int = 0, valid: bool = False, err: bool = False) -> int:
    return (
        ((next_state & 0xF) << 4)
        | ((data_bit & 1) << 3)
        | ((1 if valid else 0) << 2)
        | ((1 if err else 0) << 1)
    )


def unpack_tx(byte: int) -> Tuple[int, Tuple[int, ...], bool]:
    nxt = (byte >> 4) & 0xF
    p0 = (byte >> 2) & 1
    p1 = (byte >> 3) & 1
    len2 = bool((byte >> 1) & 1)
    consume = bool(byte & 1)
    return nxt, ((p0, p1) if len2 else (p0,)), consume


def unpack_rx(byte: int) -> Tuple[int, int, bool, bool]:
    nxt = (byte >> 4) & 0xF
    data_bit = (byte >> 3) & 1
    valid = bool((byte >> 2) & 1)
    err = bool((byte >> 1) & 1)
    return nxt, data_bit, valid, err


@dataclass
class LctTable:
    name: str
    description: str
    tx_lut: List[int]
    rx_lut: List[int]
    init_tx: int = 0
    init_rx: int = 0
    init_line: Optional[int] = None
    max_stuff_steps: int = 2
    provenance: str = "library"

    def tx_bytes(self) -> List[int]:
        return [b & 0xFF for b in self.tx_lut[:32]]

    def rx_bytes(self) -> List[int]:
        return [b & 0xFF for b in self.rx_lut[:32]]


@dataclass
class LctProofReceipt:
    name: str
    proved: bool
    label: str
    reachable_pairs: int
    transitions_checked: int
    max_edge_free_run: Optional[int]
    cdr_clock_tol_pct: Optional[float]
    failure_reason: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "proved": self.proved,
            "label": self.label,
            "reachable_pairs": self.reachable_pairs,
            "transitions_checked": self.transitions_checked,
            "max_edge_free_run": self.max_edge_free_run,
            "cdr_clock_tol_pct": self.cdr_clock_tol_pct,
            "failure_reason": self.failure_reason,
        }


# ---------------------------------------------------------------------------
# Library of 8 real-world line encodings fitting natively in 16-state LCT
# ---------------------------------------------------------------------------
def _build_nrz() -> LctTable:
    tx = [pack_tx(0, sym, 0, False, True) for _ in range(16) for sym in (0, 1)]
    rx = [pack_rx(0, sym, True, False) for _ in range(16) for sym in (0, 1)]
    return LctTable("nrz", "Transparent NRZ-L identity", tx, rx, init_tx=0, init_rx=0)


def _build_manchester() -> LctTable:
    # IEEE 802.3: 0 -> (1, 0), 1 -> (0, 1)
    tx = [pack_tx(0, 1 - sym, sym, True, True) for _ in range(16) for sym in (0, 1)]
    # RX states: 0 = waiting first half, 1 = saw first half 0 (expect 1->data=1), 2 = saw first half 1 (expect 0->data=0)
    rx = [pack_rx(0, 0, False, True)] * 32
    rx[(0 << 1) | 0] = pack_rx(1, 0, False, False)
    rx[(0 << 1) | 1] = pack_rx(2, 0, False, False)
    rx[(1 << 1) | 1] = pack_rx(0, 1, True, False)
    rx[(1 << 1) | 0] = pack_rx(0, 0, False, True)
    rx[(2 << 1) | 0] = pack_rx(0, 0, True, False)
    rx[(2 << 1) | 1] = pack_rx(0, 0, False, True)
    return LctTable("manchester", "IEEE 802.3 Manchester (0=HL, 1=LH)", tx, rx, init_tx=0, init_rx=0)


def _build_diff_manchester() -> LctTable:
    # Differential Manchester: always transition mid-bit; transition at bit start iff data == 0
    # TX state = prev_level (0 or 1)
    tx = [pack_tx(0, 0, 0, False, True)] * 32
    for prev in (0, 1):
        # data=0: start transitions to 1-prev, mid-bit transitions back to prev
        tx[(prev << 1) | 0] = pack_tx(prev, 1 - prev, prev, True, True)
        # data=1: start holds prev, mid-bit transitions to 1-prev
        tx[(prev << 1) | 1] = pack_tx(1 - prev, prev, 1 - prev, True, True)
    # RX state encoding:
    #   0: wait first half, prev_end=0   1: wait first half, prev_end=1
    #   2: got first==prev (d=1), expect second=1   3: got first==prev (d=1), expect second=0
    #   4: got first!=prev (d=0), expect second=1   5: got first!=prev (d=0), expect second=0
    rx = [pack_rx(0, 0, False, True)] * 32
    for prev in (0, 1):
        for s0 in (0, 1):
            if s0 == prev:
                # no start transition -> bit is 1, expect second = 1 - s0
                rx[(prev << 1) | s0] = pack_rx(2 if (1 - s0) == 1 else 3, 0, False, False)
            else:
                # start transition -> bit is 0, expect second = 1 - s0
                rx[(prev << 1) | s0] = pack_rx(4 if (1 - s0) == 1 else 5, 0, False, False)
    rx[(2 << 1) | 1] = pack_rx(1, 1, True, False)
    rx[(3 << 1) | 0] = pack_rx(0, 1, True, False)
    rx[(4 << 1) | 1] = pack_rx(1, 0, True, False)
    rx[(5 << 1) | 0] = pack_rx(0, 0, True, False)
    return LctTable(
        "diff_manchester",
        "IEEE 802.5 Differential Manchester",
        tx,
        rx,
        init_tx=1,
        init_rx=1,
        init_line=1,
    )


def _build_biphase_mark() -> LctTable:
    # Bi-phase mark (AES3/S/PDIF): always transition at bit start; mid-bit transition iff data == 1
    tx = [pack_tx(0, 0, 0, False, True)] * 32
    for prev in (0, 1):
        start_lvl = 1 - prev
        # data=0: no mid transition
        tx[(prev << 1) | 0] = pack_tx(start_lvl, start_lvl, start_lvl, True, True)
        # data=1: mid transition
        tx[(prev << 1) | 1] = pack_tx(1 - start_lvl, start_lvl, 1 - start_lvl, True, True)
    # RX states: 0/1 = idle prev_end, 2 = saw first=0, 3 = saw first=1
    rx = [pack_rx(0, 0, False, True)] * 32
    rx[(0 << 1) | 1] = pack_rx(3, 0, False, False)
    rx[(1 << 1) | 0] = pack_rx(2, 0, False, False)
    rx[(2 << 1) | 0] = pack_rx(0, 0, True, False)
    rx[(2 << 1) | 1] = pack_rx(1, 1, True, False)
    rx[(3 << 1) | 1] = pack_rx(1, 0, True, False)
    rx[(3 << 1) | 0] = pack_rx(0, 1, True, False)
    return LctTable(
        "biphase_mark",
        "Bi-phase mark / FM1 (AES3 / S/PDIF)",
        tx,
        rx,
        init_tx=1,
        init_rx=1,
        init_line=1,
    )


def _build_nrzi_ones_stuff(name: str, desc: str, stuff_k: int) -> LctTable:
    # State = level * (stuff_k + 1) + ones_count  (USB stuff_k=6 -> 14 states; HDLC stuff_k=5 -> 12 states)
    base = stuff_k + 1
    assert 2 * base <= 16
    tx = [pack_tx(0, 0, 0, False, True)] * 32
    rx = [pack_rx(0, 0, False, True)] * 32
    for level in (0, 1):
        for ones in range(base):
            st = level * base + ones
            if ones == stuff_k:
                # Stuffed transition (consumes 0 input bits on TX, drops 0 on RX)
                nxt_lvl = 1 - level
                nst = nxt_lvl * base + 0
                tx[(st << 1) | 0] = pack_tx(nst, nxt_lvl, 0, False, False)
                tx[(st << 1) | 1] = pack_tx(nst, nxt_lvl, 0, False, False)
                rx[(st << 1) | nxt_lvl] = pack_rx(nst, 0, False, False)
            else:
                # Data 0 -> transition, ones=0
                nxt_lvl0 = 1 - level
                nst0 = nxt_lvl0 * base + 0
                tx[(st << 1) | 0] = pack_tx(nst0, nxt_lvl0, 0, False, True)
                rx[(st << 1) | nxt_lvl0] = pack_rx(nst0, 0, True, False)
                # Data 1 -> hold level, ones+1
                nst1 = level * base + (ones + 1)
                tx[(st << 1) | 1] = pack_tx(nst1, level, 0, False, True)
                rx[(st << 1) | level] = pack_rx(nst1, 1, True, False)
    return LctTable(name, desc, tx, rx, init_tx=base, init_rx=base, init_line=1)


def _build_nrz_run_stuff(name: str, desc: str, run_limit: int, invert: bool = False) -> LctTable:
    # CAN bit-stuffing: after `run_limit` identical bits, insert opposite bit
    # State encoding: run_cnt in 0..run_limit-1, last_bit in 0..1
    # States 0..4: last_bit=0, count=1..5; States 5..9: last_bit=1, count=1..5
    assert 2 * run_limit <= 16
    tx = [pack_tx(0, 0, 0, False, True)] * 32
    rx = [pack_rx(0, 0, False, True)] * 32

    def st_id(bit: int, cnt: int) -> int:
        return bit * run_limit + (cnt - 1)

    for lb in (0, 1):
        for cnt in range(1, run_limit + 1):
            st = st_id(lb, cnt)
            if cnt == run_limit:
                # Force stuffed opposite bit (consume=False on TX, valid=False on RX)
                sb = 1 - lb
                nst = st_id(sb, 1)
                line_b = (1 - sb) if invert else sb
                tx[(st << 1) | 0] = pack_tx(nst, line_b, 0, False, False)
                tx[(st << 1) | 1] = pack_tx(nst, line_b, 0, False, False)
                rx[(st << 1) | line_b] = pack_rx(nst, 0, False, False)
            else:
                for d in (0, 1):
                    ncnt = (cnt + 1) if d == lb else 1
                    nst = st_id(d, ncnt)
                    line_b = (1 - d) if invert else d
                    tx[(st << 1) | d] = pack_tx(nst, line_b, 0, False, True)
                    rx[(st << 1) | line_b] = pack_rx(nst, d, True, False)
    init = st_id(1, 1)
    return LctTable(name, desc, tx, rx, init_tx=init, init_rx=init, init_line=(0 if invert else 1))


LIBRARY: Dict[str, LctTable] = {
    "nrz": _build_nrz(),
    "usb_ls_nrzi_stuff": _build_nrzi_ones_stuff("usb_ls_nrzi_stuff", "USB Low/Full-Speed NRZI + stuff after 6 ones", 6),
    "can_stuff": _build_nrz_run_stuff("can_stuff", "CAN 2.0 NRZ + bit-stuff after 5 identical bits", 5, invert=False),
    "can_alt_stuff": _build_nrz_run_stuff("can_alt_stuff", "Inverted-polarity CAN NRZ + bit-stuff (5)", 5, invert=True),
    "hdlc": _build_nrzi_ones_stuff("hdlc", "HDLC / PPP NRZI + stuff after 5 ones", 5),
    "manchester": _build_manchester(),
    "diff_manchester": _build_diff_manchester(),
    "biphase_mark": _build_biphase_mark(),
}


def get_lct_preset(name: str) -> LctTable:
    key = name.strip().lower()
    if key not in LIBRARY:
        raise KeyError(f"Unknown LCT preset '{name}'. Available: {sorted(LIBRARY)}")
    return LIBRARY[key]


def _max_edge_free_run(tbl: LctTable) -> Optional[int]:
    """Compute exact max consecutive identical line symbols across all infinite TX walks."""
    # Graph nodes: (tx_state, last_symbol_or_None, run_len_capped)
    # Build transitions (st, sym) -> (nxt_st, emitted_symbols)
    adj: Dict[int, List[Tuple[int, Tuple[int, ...]]]] = {}
    for st in range(16):
        adj[st] = []
        for sym in (0, 1):
            nxt, outs, _ = unpack_tx(tbl.tx_lut[(st << 1) | sym])
            adj[st].append((nxt, outs))

    # Find reachable TX states from init_tx
    seen_tx: Set[int] = {tbl.init_tx}
    q = deque([tbl.init_tx])
    while q:
        s = q.popleft()
        for nxt, _ in adj[s]:
            if nxt not in seen_tx:
                seen_tx.add(nxt)
                q.append(nxt)

    # Track longest run of identical line symbol (cap at 32; cycle with constant symbol => None/unbounded)
    init_node = (tbl.init_tx, tbl.init_line, 1 if tbl.init_line is not None else 0)
    visited: Set[Tuple[int, Optional[int], int]] = {init_node}
    bfs = deque([init_node])
    max_run = init_node[2]
    while bfs:
        st, last_b, rlen = bfs.popleft()
        for nxt, outs in adj[st]:
            cur_b, cur_r = last_b, rlen
            for ob in outs:
                if cur_b is not None and ob == cur_b:
                    cur_r += 1
                else:
                    cur_b = ob
                    cur_r = 1
                if cur_r > 24:
                    return None  # unbounded run (e.g., NRZ)
                if cur_r > max_run:
                    max_run = cur_r
            node = (nxt, cur_b, cur_r)
            if node not in visited:
                visited.add(node)
                bfs.append(node)
    return max_run


def prove_lct(tbl: LctTable, is_custom: bool = False) -> LctProofReceipt:
    """Exhaustively prove exact round-trip recovery over all reachable (tx_s, rx_s) pairs."""
    start = (tbl.init_tx, tbl.init_rx)
    visited: Set[Tuple[int, int]] = {start}
    queue = deque([start])
    checked = 0

    while queue:
        tx_s, rx_s = queue.popleft()
        for data_in in (0, 1):
            cur_tx, cur_rx = tx_s, rx_s
            recovered: List[int] = []
            consumed = False
            for _step in range(tbl.max_stuff_steps):
                nxt_tx, outs, did_consume = unpack_tx(tbl.tx_lut[(cur_tx << 1) | data_in])
                for line_sym in outs:
                    nxt_rx, d_out, valid, err = unpack_rx(tbl.rx_lut[(cur_rx << 1) | line_sym])
                    if err:
                        return LctProofReceipt(
                            name=tbl.name,
                            proved=False,
                            label="FAILED_PROOF",
                            reachable_pairs=len(visited),
                            transitions_checked=checked,
                            max_edge_free_run=None,
                            cdr_clock_tol_pct=None,
                            failure_reason=f"RX error at state ({cur_tx},{cur_rx}) data={data_in} sym={line_sym}",
                        )
                    if valid:
                        recovered.append(d_out)
                    cur_rx = nxt_rx
                cur_tx = nxt_tx
                if did_consume:
                    consumed = True
                    break
            checked += 1
            if not consumed:
                return LctProofReceipt(
                    name=tbl.name,
                    proved=False,
                    label="FAILED_PROOF",
                    reachable_pairs=len(visited),
                    transitions_checked=checked,
                    max_edge_free_run=None,
                    cdr_clock_tol_pct=None,
                    failure_reason=f"TX did not consume input bit within {tbl.max_stuff_steps} steps at ({tx_s},{rx_s})",
                )
            if recovered != [data_in]:
                return LctProofReceipt(
                    name=tbl.name,
                    proved=False,
                    label="FAILED_PROOF",
                    reachable_pairs=len(visited),
                    transitions_checked=checked,
                    max_edge_free_run=None,
                    cdr_clock_tol_pct=None,
                    failure_reason=f"Round-trip mismatch at ({tx_s},{rx_s}) data={data_in}: recovered {recovered}",
                )
            pair = (cur_tx, cur_rx)
            if pair not in visited:
                visited.add(pair)
                queue.append(pair)

    rmax = _max_edge_free_run(tbl)
    tol = round(50.0 / rmax, 2) if rmax is not None and rmax > 0 else None
    label = "PROVED_CUSTOM" if is_custom else "PROVED"
    return LctProofReceipt(
        name=tbl.name,
        proved=True,
        label=label,
        reachable_pairs=len(visited),
        transitions_checked=checked,
        max_edge_free_run=rmax,
        cdr_clock_tol_pct=tol,
    )


def custom_table_status(tbl: LctTable) -> str:
    """Explicitly mark unproved custom tables per epistemic-honesty rule."""
    return "tested, not proved" if tbl.provenance == "custom" else "proved"


def prove_all_library(out_path: Optional[Path] = None) -> Dict[str, dict]:
    receipts: Dict[str, dict] = {}
    for name, tbl in LIBRARY.items():
        r = prove_lct(tbl)
        receipts[name] = {
            **r.to_dict(),
            "description": tbl.description,
            "tx_lut": tbl.tx_bytes(),
            "rx_lut": tbl.rx_bytes(),
        }
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "status": "PASS" if all(v["proved"] for v in receipts.values()) else "FAIL",
                    "count": len(receipts),
                    "tables": receipts,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return receipts


def main() -> None:
    parser = argparse.ArgumentParser(description="Exhaustively prove LCT line-coding tables.")
    parser.add_argument("--out", type=Path, default=Path("evidence/lct_proofs.json"))
    args = parser.parse_args()
    receipts = prove_all_library(args.out)
    print(f"LCT Exhaustive Proofs ({len(receipts)} tables -> {args.out}):")
    for name, r in receipts.items():
        rmax = "unbounded" if r["max_edge_free_run"] is None else str(r["max_edge_free_run"])
        tol = "N/A (framed)" if r["cdr_clock_tol_pct"] is None else f"+/-{r['cdr_clock_tol_pct']:.2f}%"
        print(f"  [{r['label']:6s}] {name:18s} states={r['reachable_pairs']:3d} trans={r['transitions_checked']:3d} R_max={rmax:9s} tol={tol}")


if __name__ == "__main__":
    main()
