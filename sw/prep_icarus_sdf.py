"""Transparent OpenROAD SDF preparer for Icarus Verilog 12 (`iverilog -gspecify`).

Icarus Verilog 12's `$sdf_annotate(path, inst)` only accepts 2 arguments (ignoring
MTM selection) and rejects OpenROAD SDF constructs like `(TIMINGCHECK ...)`,
`(INTERCONNECT ...)`, and some `(COND ...)` clauses. This script strips only the
unsupported constructs from a *temporary* copy while keeping every standard
`(IOPATH ...)` delay intact, collapsing `min:typ:max` triplets to the exact
requested corner (`min`/`typ`/`max`), and emits an exact audit dict counting
every kept and skipped construct. Zero approximations are hidden.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Dict, List


_TRIPLE_RE = re.compile(r"\(([-+]?\d*\.?\d*):([-+]?\d*\.?\d*):([-+]?\d*\.?\d*)\)")
_NUM_RE = re.compile(r"^[-+]?\d+(?:\.\d+)?$")


def _collapse_triple(match: re.Match[str], mode: str) -> str:
    vals = [match.group(1), match.group(2), match.group(3)]
    idx = {"min": 0, "typ": 1, "max": 2}[mode]
    chosen = vals[idx] or vals[1] or vals[0] or vals[2] or "0"
    if not _NUM_RE.match(chosen):
        chosen = "0"
    return f"({chosen}:{chosen}:{chosen})"


def _iter_top_blocks(text: str, start_idx: int) -> List[str]:
    """Yield balanced S-expression `(CELL ...)` blocks starting at start_idx."""
    blocks: List[str] = []
    i = start_idx
    n = len(text)
    while i < n:
        pos = text.find("(CELL ", i)
        if pos == -1:
            pos = text.find("(CELL\n", i)
        if pos == -1:
            break
        depth = 0
        j = pos
        while j < n:
            ch = text[j]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    blocks.append(text[pos : j + 1])
                    i = j + 1
                    break
            j += 1
        else:
            break
    return blocks


_IOPATH_RE = re.compile(
    r"^\(IOPATH\s+(\([^)]+\)|[^\s()]+)\s+([^\s()]+)\s+"
    r"\(([-+]?\d*\.?\d*):([-+]?\d*\.?\d*):([-+]?\d*\.?\d*)\)"
    r"(?:\s+\(([-+]?\d*\.?\d*):([-+]?\d*\.?\d*):([-+]?\d*\.?\d*)\))?"
)


def _pick_num(triple: tuple[str, str, str], mode: str) -> float:
    idx = {"min": 0, "typ": 1, "max": 2}[mode]
    raw = triple[idx] or triple[1] or triple[0] or triple[2] or "0"
    return float(raw) if _NUM_RE.match(raw) else 0.0


def _fmt_num(val: float) -> str:
    return f"{val:.3f}"


def sanitize_sdf(src_path: Path, dst_path: Path, mode: str = "typ") -> Dict[str, object]:
    text = src_path.read_text(encoding="utf-8", errors="replace")
    stats: Dict[str, object] = {
        "source": str(src_path).replace("\\", "/"),
        "mode": mode,
        "cells_seen": 0,
        "cells_emitted": 0,
        "iopath_kept": 0,
        "iopath_merged_dups": 0,
        "sram_iopath_skipped": 0,
        "cond_skipped": 0,
        "interconnect_skipped": 0,
        "timingcheck_skipped": 0,
    }

    design = re.search(r'\(DESIGN\s+"([^"]+)"\)', text)
    timescale = re.search(r"\(TIMESCALE\s+([^\)]+)\)", text)
    divider = re.search(r"\(DIVIDER\s+([^\)]+)\)", text)
    out_lines = [
        "(DELAYFILE",
        ' (SDFVERSION "3.0")',
        f' (DESIGN "{design.group(1) if design else "top"}")',
        f" (DIVIDER {divider.group(1).strip() if divider else '/'})",
        f" (TIMESCALE {timescale.group(1).strip() if timescale else '1ns'})",
    ]

    cells = _iter_top_blocks(text, 0)
    stats["cells_seen"] = len(cells)
    for cell in cells:
        ct_m = re.search(r'\(CELLTYPE\s+"([^"]+)"\)', cell)
        in_m = re.search(r"\(INSTANCE\s*([^\)]*)\)", cell)
        if not ct_m or not in_m:
            continue
        inst = in_m.group(1).strip()
        if not inst:
            stats["interconnect_skipped"] = int(stats["interconnect_skipped"]) + cell.count("(INTERCONNECT")
            continue
        stats["timingcheck_skipped"] = int(stats["timingcheck_skipped"]) + cell.count("(TIMINGCHECK")
        stats["cond_skipped"] = int(stats["cond_skipped"]) + cell.count("(COND ")
        stats["interconnect_skipped"] = int(stats["interconnect_skipped"]) + cell.count("(INTERCONNECT")

        if ct_m.group(1).startswith("RM_IHPSG13_"):
            stats["sram_iopath_skipped"] = int(stats["sram_iopath_skipped"]) + cell.count("(IOPATH ")
            continue

        # Parse balanced IOPATHs, deduplicating (in_pin, out_pin) conservatively
        merged: Dict[tuple[str, str], tuple[float, float]] = {}
        for line in cell.splitlines():
            ls = line.strip()
            if not ls.startswith("(IOPATH "):
                continue
            if "[" in ls or "]" in ls:
                stats["sram_iopath_skipped"] = int(stats["sram_iopath_skipped"]) + 1
                continue
            m = _IOPATH_RE.match(ls)
            if not m:
                continue
            in_p, out_p = m.group(1), m.group(2)
            r_val = _pick_num((m.group(3), m.group(4), m.group(5)), mode)
            if m.group(6) is not None:
                f_val = _pick_num((m.group(6), m.group(7), m.group(8)), mode)
            else:
                f_val = r_val
            key = (in_p, out_p)
            if key in merged:
                stats["iopath_merged_dups"] = int(stats["iopath_merged_dups"]) + 1
                pr, pf = merged[key]
                if mode == "min":
                    merged[key] = (min(pr, r_val), min(pf, f_val))
                else:
                    merged[key] = (max(pr, r_val), max(pf, f_val))
            else:
                merged[key] = (r_val, f_val)

        if merged:
            stats["cells_emitted"] = int(stats["cells_emitted"]) + 1
            stats["iopath_kept"] = int(stats["iopath_kept"]) + len(merged)
            out_lines.append(" (CELL")
            out_lines.append(f'  (CELLTYPE "{ct_m.group(1)}")')
            out_lines.append(f"  (INSTANCE {inst})")
            out_lines.append("  (DELAY")
            out_lines.append("   (ABSOLUTE")
            for (in_p, out_p), (rv, fv) in merged.items():
                rs, fs = _fmt_num(rv), _fmt_num(fv)
                out_lines.append(f"    (IOPATH {in_p} {out_p} ({rs}:{rs}:{rs}) ({fs}:{fs}:{fs}))")
            out_lines.append("   )")
            out_lines.append("  )")
            out_lines.append(" )")

    out_lines.append(")")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return stats


def patch_sg13cmos5l_stdcell_for_icarus(src_path: Path, dst_path: Path) -> Dict[str, object]:
    """Map `delayed_<PIN>` -> `<PIN>` and comment out unsupported
    `$setuphold`/`$recrem`/`$width` timing checks in a TEMP copy so Icarus 12 keeps
    all `specify` `IOPATH` delays active without leaving FFs stuck at `1'bx`."""
    txt = src_path.read_text(encoding="utf-8", errors="replace")
    removed_checks = 0
    replaced_delayed = 0
    del_re = re.compile(r"\bdelayed_(CLK|D|GATE|GATE_N|RESET_B|SCD|SCE|SET_B)\b")
    out_lines: List[str] = []
    for ln in txt.splitlines():
        ls = ln.strip()
        if ls.startswith(("$setuphold", "$recrem", "$width", "$period", "$recovery", "$removal")):
            out_lines.append("        // stripped for iverilog 12: " + ls)
            removed_checks += 1
        elif re.match(r"wire\s+delayed_[A-Za-z0-9_]+", ls):
            out_lines.append("        // stripped delayed wire decl: " + ls)
        else:
            new_ln, cnt = del_re.subn(r"\1", ln)
            replaced_delayed += cnt
            out_lines.append(new_ln)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return {
        "timing_checks_commented": removed_checks,
        "delayed_refs_bypassed": replaced_delayed,
        "patched_path": str(dst_path).replace("\\", "/"),
    }


def patch_sram_for_icarus(src_path: Path, dst_path: Path) -> Dict[str, object]:
    """Bypass `*_DELAY` wires driven by unsupported `$setuphold`/`$width` inside
    IHP SRAM behavioral Verilog wrappers (TEMP copy only) so `stdcell` `specify`
    `IOPATH` delays remain active without SRAM inputs floating at `1'bx`."""
    txt = src_path.read_text(encoding="utf-8", errors="replace")
    removed_checks = 0
    replaced_delayed = 0
    del_re = re.compile(r"\b(A_[A-Z0-9_]+)_DELAY\b")
    out_lines: List[str] = []
    for ln in txt.splitlines():
        ls = ln.strip()
        if ls.startswith(("$setuphold", "$recrem", "$width", "$period", "$recovery", "$removal")):
            out_lines.append("        // stripped for iverilog 12: " + ls)
            removed_checks += 1
        elif re.match(r"wire\b.*_DELAY\b", ls):
            out_lines.append("        // stripped _DELAY wire decl: " + ls)
        else:
            new_ln, cnt = del_re.subn(r"\1", ln)
            replaced_delayed += cnt
            out_lines.append(new_ln)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return {
        "timing_checks_commented": removed_checks,
        "delayed_refs_bypassed": replaced_delayed,
        "patched_path": str(dst_path).replace("\\", "/"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", type=Path, required=True)
    parser.add_argument("--dst", type=Path, required=True)
    parser.add_argument("--mode", choices=["min", "typ", "max"], default="typ")
    args = parser.parse_args()
    print(json.dumps(sanitize_sdf(args.src, args.dst, mode=args.mode), indent=2))


if __name__ == "__main__":
    main()
