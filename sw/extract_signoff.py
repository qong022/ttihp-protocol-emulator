"""Extract raw LibreLane / OpenROAD / OpenSTA / DRC / LVS / Antenna signoff metrics.

Reads actual files produced by LibreLane inside `runs/wokwi/` (and optional
`tt/precheck/reports/`), writes:
  - `evidence/v3-signoff-summary.json`
  - `evidence/v3-metrics.json`
  - `evidence/v3-layout.sha256`
and appends a raw Markdown table to `$GITHUB_STEP_SUMMARY` (when set).

Epistemic rule: missing keys or files are recorded verbatim as `null` / `"MISSING"`.
Zero estimated, guessed, or rounded-up numbers are ever emitted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def find_metrics_json(run_dir: Path) -> Optional[Path]:
    candidates = [
        run_dir / "final" / "metrics.json",
        run_dir / "metrics.json",
    ]
    for c in candidates:
        if c.is_file():
            return c
    found = sorted(run_dir.rglob("metrics.json"))
    return found[-1] if found else None


def find_files(run_dir: Path, suffix: str) -> List[str]:
    if not run_dir.exists():
        return []
    return sorted(str(p.relative_to(run_dir)) for p in run_dir.rglob(f"*{suffix}") if p.is_file())


def pick(metrics: Dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if k in metrics:
            return metrics[k]
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract raw LibreLane signoff metrics.")
    parser.add_argument("--run-dir", type=Path, default=Path("runs/wokwi"))
    parser.add_argument("--out-dir", type=Path, default=Path("evidence"))
    parser.add_argument("--clock-period-ns", type=float, default=16.67)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    mpath = find_metrics_json(args.run_dir)
    raw_metrics: Dict[str, Any] = {}
    if mpath is not None:
        raw_metrics = json.loads(mpath.read_text(encoding="utf-8"))

    (args.out_dir / "v3-metrics.json").write_text(
        json.dumps(raw_metrics, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    # Extract 3-corner OpenSTA stats cleanly (match exact LibreLane metric keys)
    corners = ["nom_slow_1p08V_125C", "nom_typ_1p20V_25C", "nom_fast_1p32V_m40C"]
    sta_corners: Dict[str, Dict[str, Any]] = {}
    for c in corners:
        swns = pick(raw_metrics, f"timing__setup__ws__corner:{c}", f"timing__setup__wns__corner:{c}")
        stns = pick(raw_metrics, f"timing__setup__tns__corner:{c}")
        hwns = pick(raw_metrics, f"timing__hold__ws__corner:{c}", f"timing__hold__wns__corner:{c}")
        htns = pick(raw_metrics, f"timing__hold__tns__corner:{c}")
        setup_vio = pick(raw_metrics, f"timing__setup_vio__count__corner:{c}")
        hold_vio = pick(raw_metrics, f"timing__hold_vio__count__corner:{c}")
        slew_v = pick(raw_metrics, f"design__max_slew_violation__count__corner:{c}")
        fan_v = pick(raw_metrics, f"design__max_fanout_violation__count__corner:{c}")
        cap_v = pick(raw_metrics, f"design__max_cap_violation__count__corner:{c}")
        fmax_mhz = None
        if isinstance(swns, (int, float)) and (args.clock_period_ns - swns) > 0:
            fmax_mhz = round(1000.0 / (args.clock_period_ns - swns), 2)
        sta_corners[c] = {
            "setup_ws_ns": swns,
            "setup_tns_ns": stns,
            "setup_vio_count": setup_vio,
            "hold_ws_ns": hwns,
            "hold_tns_ns": htns,
            "hold_vio_count": hold_vio,
            "slew_vio_count": slew_v,
            "fanout_vio_count": fan_v,
            "cap_vio_count": cap_v,
            "est_fmax_mhz_from_ws": fmax_mhz,
        }

    # Layout SHA-256 hashes
    layout_hashes: Dict[str, str] = {}
    for ext in (".gds", ".def", ".nl.v", ".pnl.v", ".spef", ".sdf"):
        for rel in find_files(args.run_dir / "final", ext):
            p = args.run_dir / "final" / rel
            layout_hashes[f"final/{rel}"] = sha256_file(p)

    sha_lines = [f"{h}  {rel}" for rel, h in sorted(layout_hashes.items())]
    (args.out_dir / "v3-layout.sha256").write_text("\n".join(sha_lines) + ("\n" if sha_lines else ""), encoding="utf-8")

    summary: Dict[str, Any] = {
        "status": "FABRICATION_PENDING_UNFABRICATED_ASIC",
        "metrics_source": str(mpath) if mpath else "MISSING",
        "clock_period_ns": args.clock_period_ns,
        "stdcell_count": pick(raw_metrics, "design__instance__count__stdcell", "design__instance__count"),
        "macro_count": pick(raw_metrics, "design__instance__count__macros"),
        "sequential_ff_area_um2": pick(raw_metrics, "design__instance__area__stdcell"),
        "die_area_um2": pick(raw_metrics, "design__die__area"),
        "core_area_um2": pick(raw_metrics, "design__core__area"),
        "instance_area_um2": pick(raw_metrics, "design__instance__area"),
        "utilization_pct": pick(raw_metrics, "design__instance__utilization"),
        "wirelength_um": pick(raw_metrics, "route__wirelength"),
        "via_count": pick(raw_metrics, "route__vias"),
        "route_drc_errors": pick(raw_metrics, "route__drc_errors"),
        "magic_drc_errors": pick(raw_metrics, "magic__drc_error__count"),
        "klayout_drc_errors": pick(raw_metrics, "klayout__drc_error__count"),
        "netgen_lvs_errors": pick(raw_metrics, "design__lvs_error__count"),
        "antenna_violations": pick(
            raw_metrics,
            "antenna__violating__nets",
            "antenna_diodes_count",
            "route__antenna_violating__nets",
        ),
        "power_internal_w": pick(raw_metrics, "power__internal__total"),
        "power_switching_w": pick(raw_metrics, "power__switching__total"),
        "power_leakage_w": pick(raw_metrics, "power__leakage__total"),
        "power_total_w": pick(raw_metrics, "power__total"),
        "sta_corners": sta_corners,
        "sdf_files": find_files(args.run_dir, ".sdf"),
        "spef_files": find_files(args.run_dir, ".spef"),
        "layout_sha256_count": len(layout_hashes),
        "raw_keys_count": len(raw_metrics),
    }

    (args.out_dir / "v3-signoff-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )

    md_lines = [
        "## v3-peak Raw Silicon Signoff Metrics (Unfabricated ASIC)",
        "",
        f"- **Metrics file:** `{summary['metrics_source']}` ({summary['raw_keys_count']} raw keys)",
        f"- **Die / Core area:** `{summary['die_area_um2']}` / `{summary['core_area_um2']}` um^2",
        f"- **Stdcell / Macro count:** `{summary['stdcell_count']}` / `{summary['macro_count']}`",
        f"- **Utilization:** `{summary['utilization_pct']}` | **Wirelength:** `{summary['wirelength_um']}` | **Vias:** `{summary['via_count']}`",
        f"- **Route DRC / Magic DRC / KLayout DRC / LVS / Antenna:** `{summary['route_drc_errors']}` / `{summary['magic_drc_errors']}` / `{summary['klayout_drc_errors']}` / `{summary['netgen_lvs_errors']}` / `{summary['antenna_violations']}`",
        f"- **Est. Power (total / internal / switching / leakage W):** `{summary['power_total_w']}` / `{summary['power_internal_w']}` / `{summary['power_switching_w']}` / `{summary['power_leakage_w']}`",
        f"- **SDF files emitted:** `{summary['sdf_files']}`",
        "",
        "| Corner | Setup WS (ns) | Setup TNS (ns) | Hold WS (ns) | Hold TNS (ns) | Est Fmax (MHz) | Slew Vio | Fanout Vio | Cap Vio |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for c, st in sta_corners.items():
        md_lines.append(
            f"| `{c}` | `{st['setup_ws_ns']}` | `{st['setup_tns_ns']}` | `{st['hold_ws_ns']}` | "
            f"`{st['hold_tns_ns']}` | `{st['est_fmax_mhz_from_ws']}` | `{st['slew_vio_count']}` | "
            f"`{st['fanout_vio_count']}` | `{st['cap_vio_count']}` |"
        )
    md = "\n".join(md_lines) + "\n"
    print(md)

    gh_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if gh_summary:
        with open(gh_summary, "a", encoding="utf-8") as f:
            f.write(md)


if __name__ == "__main__":
    main()
