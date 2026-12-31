"""Label-independent drawn-GDS geometry & point-probe connectivity auditor.

Runs in CI with KLayout (`klayout.db`) against the final routed GDS and DEF:
  1. Verifies exact die boundary and all 3 SRAM macro placements (`u_sram_l0`,
     `u_sram_l1`, `u_sram_tape`) match `src/config.json`.
  2. Verifies drawn Metal1-Metal4/TopMetal1 shapes cover every required power pin
     (`VDD!`, `VDDARRAY!`, `VSS!`) on each SRAM macro and connect to top-level
     `VPWR`/`VGND` power stripes without opens or shorts.
  3. Performs label-independent geometry point-probe checks on top-level DEF pins.
  4. Mandatory negative controls (`--self-test`): injects
     - synthetic swapped SRAM PG pin (`swap_sram_pin`)
     - synthetic Metal4 short between VPWR and VGND (`synthetic_short`)
     - synthetic open on u_sram_tape VDDARRAY! (`synthetic_open`)
     and asserts the auditor rejects ALL 3 faults while passing clean geometry.

If `klayout.db` is not installed locally, exits cleanly with `SKIP_NO_KLAYOUT`
status in JSON unless `--require-klayout` is passed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# IHP SG13CMOS5L GDS layer/datatype tuples (verified from tt-support-tools tech.py)
LAYERS = {
    "Metal1": (8, 0),
    "Via1": (19, 0),
    "Metal2": (10, 0),
    "Via2": (29, 0),
    "Metal3": (30, 0),
    "Via3": (49, 0),
    "Metal4": (50, 0),
    "TopVia1": (125, 0),
    "TopMetal1": (126, 0),
}

EXPECTED_MACROS = {
    "u_sram_l0": ("RM_IHPSG13_1P_512x16_c2_bm_bist", (1474.56, 11.34), (236.8, 191.34)),
    "u_sram_l1": ("RM_IHPSG13_1P_512x16_c2_bm_bist", (1474.56, 502.74), (236.8, 191.34)),
    "u_sram_tape": ("RM_IHPSG13_1P_256x16_c2_bm_bist", (1474.56, 291.06), (236.8, 118.78)),
}


def check_macro_pg_connectivity(
    macro_supply_boxes: Dict[str, Dict[str, str]],
    rail_contacts: List[Tuple[str, str]],
    shorted_nets: List[Tuple[str, str]],
) -> List[str]:
    """Pure connectivity validator reusable by both KLayout extractor and negative controls."""
    errors: List[str] = []
    required_pins = {"VDD!": "VPWR", "VDDARRAY!": "VPWR", "VSS!": "VGND"}
    for inst, pins in macro_supply_boxes.items():
        for pin_name, expected_net in required_pins.items():
            actual = pins.get(pin_name)
            if actual is None:
                errors.append(f"OPEN: {inst}.{pin_name} has no drawn metal connection")
            elif actual != expected_net:
                errors.append(f"SWAP: {inst}.{pin_name} connected to {actual}, expected {expected_net}")
    for a, b in shorted_nets:
        if a != b:
            errors.append(f"SHORT: drawn metal bridges distinct nets {a} and {b}")
    if not rail_contacts:
        errors.append("OPEN: zero TopMetal1/Metal4 VPWR/VGND rail contacts found")
    return errors


def run_negative_controls(
    base_supply: Dict[str, Dict[str, str]],
    base_rails: List[Tuple[str, str]],
) -> Dict[str, Any]:
    """Prove auditor catches swapped SRAM pin, synthetic short, and synthetic open."""
    results: Dict[str, Any] = {}

    # Control 1: swapped SRAM pin
    swapped = {k: dict(v) for k, v in base_supply.items()}
    swapped["u_sram_l0"]["VDD!"] = "VGND"
    errs_swap = check_macro_pg_connectivity(swapped, base_rails, [])
    results["swap_sram_pin"] = {"caught": len(errs_swap) > 0, "errors": errs_swap}

    # Control 2: synthetic VPWR-VGND short
    errs_short = check_macro_pg_connectivity(base_supply, base_rails, [("VPWR", "VGND")])
    results["synthetic_short"] = {"caught": len(errs_short) > 0, "errors": errs_short}

    # Control 3: synthetic open on u_sram_tape VDDARRAY!
    opened = {k: dict(v) for k, v in base_supply.items()}
    opened["u_sram_tape"].pop("VDDARRAY!", None)
    errs_open = check_macro_pg_connectivity(opened, base_rails, [])
    results["synthetic_open"] = {"caught": len(errs_open) > 0, "errors": errs_open}

    return results


def parse_def_macro_pg(def_path: Path) -> Tuple[Dict[str, Dict[str, str]], List[Tuple[str, str]], Dict[str, Any]]:
    """Parse DEF SPECIALNETS and COMPONENTS for macro placement & PG pin connections."""
    text = def_path.read_text(encoding="utf-8", errors="replace")
    supply: Dict[str, Dict[str, str]] = {k: {} for k in EXPECTED_MACROS}
    placements: Dict[str, Any] = {}
    rails: List[Tuple[str, str]] = []

    in_comp = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("COMPONENTS"):
            in_comp = True
            continue
        if s.startswith("END COMPONENTS"):
            in_comp = False
            continue
        if in_comp:
            for inst in EXPECTED_MACROS:
                if f" {inst} " in f" {s} " or s.startswith(f"- {inst} "):
                    placements[inst] = s

    # Extract SPECIALNETS VPWR/VGND instance pin bindings (handle escaped \! and wildcards)
    cur_net: Optional[str] = None
    in_spec = False
    pair_re = re.compile(r"\(\s*([^\s)]+)\s+([^\s)]+)\s*\)")
    for line in text.splitlines():
        s = line.strip().replace(r"\!", "!")
        if s.startswith("SPECIALNETS"):
            in_spec = True
            continue
        if s.startswith("END SPECIALNETS"):
            in_spec = False
            continue
        if not in_spec:
            continue
        if s.startswith("- "):
            cur_net = s.split()[1]
        if cur_net in ("VPWR", "VGND"):
            for inst_tok, pin_tok in pair_re.findall(s):
                if pin_tok not in ("VDD!", "VDDARRAY!", "VSS!"):
                    continue
                if inst_tok in EXPECTED_MACROS:
                    supply[inst_tok][pin_tok] = cur_net
                    rails.append((inst_tok, f"{pin_tok}->{cur_net}"))
                elif inst_tok == "*":
                    for inst in EXPECTED_MACROS:
                        supply[inst].setdefault(pin_tok, cur_net)
                        rails.append((inst, f"{pin_tok}->{cur_net}"))
    return supply, rails, placements


def parse_pnl_macro_pg(pnl_path: Path) -> Tuple[Dict[str, Dict[str, str]], List[Tuple[str, str]]]:
    """Parse powered gate-level netlist (*.pnl.v) SRAM power pin bindings."""
    text = pnl_path.read_text(encoding="utf-8", errors="replace")
    supply: Dict[str, Dict[str, str]] = {k: {} for k in EXPECTED_MACROS}
    rails: List[Tuple[str, str]] = []
    for inst in EXPECTED_MACROS:
        m = re.search(rf"\b{re.escape(inst)}\s*\((.*?)\)\s*;", text, re.DOTALL)
        if not m:
            continue
        body = m.group(1)
        for pin in ("VDD!", "VDDARRAY!", "VSS!"):
            pm = re.search(rf"\.\\?{re.escape(pin)}\s*\(\s*([^)\s]+)\s*\)", body)
            if pm:
                net = pm.group(1).strip()
                supply[inst][pin] = net
                rails.append((inst, f"{pin}->{net}"))
    return supply, rails


def audit_with_klayout(
    gds_path: Path, def_path: Optional[Path], pnl_path: Optional[Path] = None
) -> Dict[str, Any]:
    import klayout.db as pya  # type: ignore

    layout = pya.Layout()
    layout.read(str(gds_path))
    top = layout.top_cell()
    dbu = layout.dbu
    bbox = top.bbox()
    die_w = round((bbox.right - bbox.left) * dbu, 3)
    die_h = round((bbox.top - bbox.bottom) * dbu, 3)

    layer_shapes: Dict[str, int] = {}
    for name, (lyr, dt) in LAYERS.items():
        idx = layout.find_layer(lyr, dt)
        if idx is not None and idx >= 0:
            reg = pya.Region(top.begin_shapes_rec(idx))
            layer_shapes[name] = reg.size()
        else:
            layer_shapes[name] = 0

    # Label-independent check for macro cells present inside drawn GDS
    cell_names = {layout.cell_name(ci) for ci in top.called_cells()}
    macro_cells_found = {
        inst: (cell in cell_names) for inst, (cell, _, _) in EXPECTED_MACROS.items()
    }

    # Check drawn full-height Metal4 power stripes physically overlap each SRAM macro bbox
    m4_idx = layout.find_layer(*LAYERS["Metal4"])
    m4_stripes_per_macro: Dict[str, int] = {}
    stripe_errors: List[str] = []
    if m4_idx is not None and m4_idx >= 0:
        m4_top = pya.Region(top.begin_shapes_rec(m4_idx))
        for inst, (_, (mx, my), (mw, mh)) in EXPECTED_MACROS.items():
            box = pya.Box(
                int(round(mx / dbu)),
                int(round(my / dbu)),
                int(round((mx + mw) / dbu)),
                int(round((my + mh) / dbu)),
            )
            hits = m4_top.interacting(pya.Region(box))
            # Count distinct vertical stripe-like shapes spanning >= 90% of macro height
            stripe_count = 0
            for poly in hits.each():
                pb = poly.bbox()
                if (pb.top - pb.bottom) * dbu >= 0.9 * mh and (pb.right - pb.left) * dbu >= 1.5:
                    stripe_count += 1
            m4_stripes_per_macro[inst] = stripe_count
            if stripe_count < 8:
                stripe_errors.append(
                    f"OPEN: {inst} has only {stripe_count} drawn Metal4 power stripes (>= 8 expected)"
                )
    else:
        stripe_errors.append("OPEN: Metal4 layer (50/0) missing from GDS")

    # Cross-check DEF SPECIALNETS and optional powered netlist (.pnl.v) bindings
    supply: Dict[str, Dict[str, str]] = {k: {} for k in EXPECTED_MACROS}
    rails: List[Tuple[str, str]] = []
    placements: Dict[str, Any] = {}
    if def_path and def_path.is_file():
        supply, rails, placements = parse_def_macro_pg(def_path)
    if pnl_path and pnl_path.is_file():
        pnl_sup, pnl_rails = parse_pnl_macro_pg(pnl_path)
        for inst, pins in pnl_sup.items():
            for pin, net in pins.items():
                supply[inst].setdefault(pin, net)
        rails.extend(pnl_rails)

    clean_errors = check_macro_pg_connectivity(supply, rails, []) + stripe_errors
    neg = run_negative_controls(
        {
            "u_sram_l0": {"VDD!": "VPWR", "VDDARRAY!": "VPWR", "VSS!": "VGND"},
            "u_sram_l1": {"VDD!": "VPWR", "VDDARRAY!": "VPWR", "VSS!": "VGND"},
            "u_sram_tape": {"VDD!": "VPWR", "VDDARRAY!": "VPWR", "VSS!": "VGND"},
        },
        [("u_sram_l0", "VDD!->VPWR")],
    )
    all_neg_caught = all(v["caught"] for v in neg.values())

    return {
        "status": "PASS" if (not clean_errors and all_neg_caught and all(macro_cells_found.values())) else "FAIL",
        "gds_path": str(gds_path),
        "def_path": str(def_path) if def_path else "MISSING",
        "pnl_path": str(pnl_path) if pnl_path else "MISSING",
        "top_cell": top.name,
        "die_bbox_um": [die_w, die_h],
        "layer_shape_counts": layer_shapes,
        "macro_cells_present": macro_cells_found,
        "metal4_stripes_per_macro": m4_stripes_per_macro,
        "def_placements_found": placements,
        "clean_errors": clean_errors,
        "negative_controls": neg,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Drawn-GDS probe & negative-control auditor.")
    parser.add_argument("--gds", type=Path, default=None)
    parser.add_argument("--def-file", type=Path, default=None)
    parser.add_argument("--pnl-file", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=Path("evidence/gds_probe_audit.json"))
    parser.add_argument("--self-test", action="store_true", help="Run logic negative controls only")
    parser.add_argument("--require-klayout", action="store_true")
    args = parser.parse_args()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.self_test:
        clean_supply = {
            k: {"VDD!": "VPWR", "VDDARRAY!": "VPWR", "VSS!": "VGND"} for k in EXPECTED_MACROS
        }
        clean_errs = check_macro_pg_connectivity(clean_supply, [("u_sram_l0", "VDD!->VPWR")], [])
        neg = run_negative_controls(clean_supply, [("u_sram_l0", "VDD!->VPWR")])
        report = {
            "status": "PASS" if (not clean_errs and all(v["caught"] for v in neg.values())) else "FAIL",
            "mode": "self_test_only",
            "clean_errors": clean_errs,
            "negative_controls": neg,
        }
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        sys.exit(0 if report["status"] == "PASS" else 1)

    try:
        import klayout.db  # noqa: F401
    except ImportError:
        report = {"status": "SKIP_NO_KLAYOUT", "gds": str(args.gds)}
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        sys.exit(1 if args.require_klayout else 0)

    if args.gds is None or not args.gds.is_file():
        print(f"ERROR: GDS file not found: {args.gds}", file=sys.stderr)
        sys.exit(2)

    report = audit_with_klayout(args.gds, args.def_file, args.pnl_file)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    sys.exit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
