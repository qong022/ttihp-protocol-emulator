"""Proof-Carrying Deadline-Refusing Protocol Compiler (`pdlcc`).

Compiles declarative timing-typed `.pdl` protocol specifications into `.asm`
firmware + a machine-checkable worst-case execution-time (WCET) certificate JSON
aligned with `Lean/DeadlineCert.lean`.

Refuses to emit firmware whenever a specification violates syntax, timing, or
deadline constraints, reporting explicit numbered error codes:
  - E101: Syntax / unknown statement in `.pdl`
  - E102: Invalid or non-positive clock / divider / bit cycle specification
  - E103: Undefined `@point` label referenced by `@budget`
  - E104: Duplicate `@point` label in lane
  - E105: Unbounded loop or blocking `WAIT`/`PULL blk` inside `@budget` window
  - E106: Budget deadline violated (`wcet_cycles > budget_limit`)
  - E107: Inline instruction delay exceeds hardware 3-bit max `[7]`
  - E108: Emitted instruction count exceeds 512-word SRAM IMEM depth
  - E109: Unknown `lct` preset or unproved encoding table referenced
  - E110: Backward / unreachable `@budget` range (`end` precedes `start`)
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from sw.asm import IMEM_DEPTH, assemble
from sw.lct import LIBRARY, prove_lct


class PdlCompileError(ValueError):
    """Structured compiler rejection carrying a numbered error code (E101..E110)."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"[{code}] {message}")


@dataclass
class BudgetSpec:
    name: str
    start_point: str
    end_point: str
    max_cycles: int
    lineno: int


@dataclass
class CompiledStep:
    asm_line: str
    cycles: int
    point: Optional[str] = None
    is_unbounded: bool = False
    is_branch: bool = False
    loop_count: Optional[int] = None


@dataclass
class PdlCompileResult:
    asm_text: str
    certificate: dict
    word_count: int


def _emit_wait_cycles(n: int) -> List[Tuple[str, int]]:
    """Split an arbitrary cycle count `n >= 1` into exact hardware `NOP [d]` steps."""
    if n <= 0:
        raise PdlCompileError("E102", f"Cycle duration must be >= 1, got {n}")
    out: List[Tuple[str, int]] = []
    rem = n
    while rem > 0:
        chunk = min(rem, 8)
        d = chunk - 1
        out.append((f"NOP [{d}]" if d > 0 else "NOP", chunk))
        rem -= chunk
    return out


def compile_pdl(source: str, name: str = "unnamed") -> PdlCompileResult:
    """Compile a `.pdl` protocol source into verified `.asm` + WCET certificate."""
    clk_hz = 60_000_000
    div_int = 1
    div_frac = 0
    lane = 0
    shift_out = "LSB"
    shift_in = "LSB"
    crc_mode: Optional[str] = None
    lct_preset: Optional[str] = None
    reflex_clause: Optional[str] = None
    xbar_clause: Optional[str] = None
    tx_bytes: Optional[str] = None

    steps: List[CompiledStep] = []
    points: Dict[str, int] = {}
    budgets: List[BudgetSpec] = []

    for lineno, raw in enumerate(source.splitlines(), start=1):
        line = raw.split(";", 1)[0].split("#", 1)[0].strip()
        if not line:
            continue

        # @point label
        mp = re.match(r"^@point\s+([A-Za-z_][A-Za-z0-9_]*)$", line)
        if mp:
            pt = mp.group(1)
            if pt in points:
                raise PdlCompileError("E104", f"Line {lineno}: duplicate @point '{pt}'")
            points[pt] = len(steps)
            continue

        # @budget name: a.enter -> b.enter <= N cycles
        mb = re.match(
            r"^@budget\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([A-Za-z_][A-Za-z0-9_]*)(?:\.enter)?\s*->\s*([A-Za-z_][A-Za-z0-9_]*)(?:\.enter)?\s*<=\s*(\d+)\s*cycles?$",
            line,
        )
        if mb:
            budgets.append(BudgetSpec(mb.group(1), mb.group(2), mb.group(3), int(mb.group(4)), lineno))
            continue

        if line.startswith("clk "):
            val = int(line.split()[1], 0)
            if val <= 0:
                raise PdlCompileError("E102", f"Line {lineno}: clk must be > 0 Hz")
            clk_hz = val
        elif line.startswith("clkdiv "):
            parts = [p.strip() for p in line[7:].split(",")]
            div_int = int(parts[0], 0)
            div_frac = int(parts[1], 0) if len(parts) > 1 else 0
            if div_int <= 0 or div_int > 65535 or not (0 <= div_frac <= 255):
                raise PdlCompileError("E102", f"Line {lineno}: invalid clkdiv ({div_int}, {div_frac})")
        elif line.startswith("lane "):
            lane = int(line.split()[1], 0)
            if lane not in (0, 1):
                raise PdlCompileError("E102", f"Line {lineno}: lane must be 0 or 1")
        elif line.startswith("shift_out "):
            shift_out = line.split()[1].upper()
        elif line.startswith("shift_in "):
            shift_in = line.split()[1].upper()
        elif line.startswith("crc "):
            crc_mode = line.split()[1].upper()
        elif line.startswith("lct "):
            preset = line.split()[1].strip().lower()
            if preset not in LIBRARY:
                raise PdlCompileError("E109", f"Line {lineno}: unknown LCT preset '{preset}'")
            receipt = prove_lct(LIBRARY[preset])
            if not receipt.proved:
                raise PdlCompileError("E109", f"Line {lineno}: LCT preset '{preset}' failed exhaustive proof")
            lct_preset = preset
        elif line.startswith("reflex "):
            reflex_clause = line[7:].strip()
        elif line.startswith("xbar "):
            xbar_clause = line[5:].strip()
        elif line.startswith("tx "):
            tx_bytes = line[3:].strip()
        elif line.startswith("bit "):
            # bit <N> cycles <val:0|1>
            mbit = re.match(r"^bit\s+(\d+)\s+cycles?\s+([01])$", line)
            if not mbit:
                raise PdlCompileError("E101", f"Line {lineno}: malformed bit statement '{line}'")
            n_cyc = int(mbit.group(1))
            val = int(mbit.group(2))
            if n_cyc <= 0:
                raise PdlCompileError("E102", f"Line {lineno}: bit cycles must be >= 1")
            if n_cyc <= 8:
                d = n_cyc - 1
                steps.append(CompiledStep(f"SET val, 0x1, {val}" + (f" [{d}]" if d else ""), n_cyc))
            else:
                steps.append(CompiledStep(f"SET val, 0x1, {val}", 1))
                for asm_l, cyc in _emit_wait_cycles(n_cyc - 1):
                    steps.append(CompiledStep(asm_l, cyc))
        elif line.startswith("side_set "):
            # side_set oe|val <mask> <value> [N cycles]
            ms = re.match(r"^side_set\s+(oe|val)\s+(\S+)\s+(\S+)(?:\s+(\d+)\s+cycles?)?$", line)
            if not ms:
                raise PdlCompileError("E101", f"Line {lineno}: malformed side_set '{line}'")
            tgt, mask, val = ms.group(1), ms.group(2), ms.group(3)
            cyc = int(ms.group(4)) if ms.group(4) else 1
            if cyc < 1 or cyc > 8:
                raise PdlCompileError("E107", f"Line {lineno}: side_set duration {cyc} exceeds 1..8 (delay max [7])")
            d = cyc - 1
            steps.append(CompiledStep(f"SET {tgt}, {mask}, {val}" + (f" [{d}]" if d else ""), cyc))
        elif line.startswith("shift_out_bits "):
            # shift_out_bits <cnt> [N cycles]
            mo = re.match(r"^shift_out_bits\s+(\d+)(?:\s+(\d+)\s+cycles?)?$", line)
            if not mo:
                raise PdlCompileError("E101", f"Line {lineno}: malformed shift_out_bits '{line}'")
            cnt = int(mo.group(1))
            cyc = int(mo.group(2)) if mo.group(2) else 1
            if cyc < 1 or cyc > 8:
                raise PdlCompileError("E107", f"Line {lineno}: shift_out_bits duration {cyc} exceeds 1..8")
            d = cyc - 1
            steps.append(CompiledStep(f"OUT pin0, {cnt}" + (f" [{d}]" if d else ""), cyc))
        elif line.startswith("shift_in_bits "):
            mi = re.match(r"^shift_in_bits\s+(\d+)(?:\s+(\d+)\s+cycles?)?$", line)
            if not mi:
                raise PdlCompileError("E101", f"Line {lineno}: malformed shift_in_bits '{line}'")
            cnt = int(mi.group(1))
            cyc = int(mi.group(2)) if mi.group(2) else 1
            if cyc < 1 or cyc > 8:
                raise PdlCompileError("E107", f"Line {lineno}: shift_in_bits duration {cyc} exceeds 1..8")
            d = cyc - 1
            steps.append(CompiledStep(f"IN in0, {cnt}" + (f" [{d}]" if d else ""), cyc))
        elif line.startswith("wait_at "):
            delta = int(line.split()[1], 0)
            if not (0 <= delta <= 63):
                raise PdlCompileError("E102", f"Line {lineno}: wait_at delta must be 0..63")
            steps.append(CompiledStep(f"WAIT_AT_ADD {delta}", 1))
            steps.append(CompiledStep("WAIT_AT", max(1, delta)))
        elif line.startswith("wait_unbounded "):
            cond = line[len("wait_unbounded ") :].strip()
            steps.append(CompiledStep(f"WAIT {cond}", 1, is_unbounded=True))
        elif line.startswith("wait_reflex"):
            steps.append(CompiledStep("WAIT_REFLEX", 1, is_unbounded=True))
        elif line.startswith("delay "):
            n_cyc = int(line.split()[1], 0)
            for asm_l, cyc in _emit_wait_cycles(n_cyc):
                steps.append(CompiledStep(asm_l, cyc))
        elif line.startswith("emit "):
            # raw verified instruction with optional explicit [delay]
            raw_inst = line[5:].strip()
            md = re.search(r"\[(\d+)\]\s*$", raw_inst)
            d = int(md.group(1)) if md else 0
            if d > 7:
                raise PdlCompileError("E107", f"Line {lineno}: inline delay [{d}] exceeds 7")
            is_unb = raw_inst.upper().startswith(("WAIT ", "PULL BLK", "PUSH BLK", "IRQ WAIT", "WAIT_REFLEX"))
            steps.append(CompiledStep(raw_inst, d + 1, is_unbounded=is_unb))
        elif line.startswith("repeat_unbounded "):
            steps.append(CompiledStep("JMP 0", 3, is_unbounded=True, is_branch=True))
        else:
            raise PdlCompileError("E101", f"Line {lineno}: unrecognized PDL statement '{line}'")

    if len(steps) > IMEM_DEPTH:
        raise PdlCompileError("E108", f"Program length {len(steps)} exceeds IMEM_DEPTH {IMEM_DEPTH}")

    # Statically check every @budget certificate BEFORE emitting firmware!
    cert_entries: List[dict] = []
    for b in budgets:
        if b.start_point not in points:
            raise PdlCompileError("E103", f"Line {b.lineno}: @budget '{b.name}' undefined start @point '{b.start_point}'")
        if b.end_point not in points:
            raise PdlCompileError("E103", f"Line {b.lineno}: @budget '{b.name}' undefined end @point '{b.end_point}'")
        si, ei = points[b.start_point], points[b.end_point]
        if ei < si:
            raise PdlCompileError("E110", f"Line {b.lineno}: @budget '{b.name}' end '{b.end_point}' precedes start '{b.start_point}'")
        wcet = 0
        for st in steps[si:ei]:
            if st.is_unbounded:
                raise PdlCompileError(
                    "E105",
                    f"Line {b.lineno}: @budget '{b.name}' contains unbounded wait/loop '{st.asm_line}'",
                )
            wcet += st.cycles
        if wcet > b.max_cycles:
            raise PdlCompileError(
                "E106",
                f"Line {b.lineno}: @budget '{b.name}' violated: WCET {wcet} cycles > limit {b.max_cycles} cycles",
            )
        cert_entries.append(
            {
                "name": b.name,
                "start": b.start_point,
                "end": b.end_point,
                "start_pc": si,
                "end_pc": ei,
                "step_cycles": [st.cycles for st in steps[si:ei]],
                "wcet_cycles": wcet,
                "budget_cycles": b.max_cycles,
                "margin_cycles": b.max_cycles - wcet,
                "verdict": "ACCEPTED",
            }
        )

    # Assemble cleanly to confirm 100% hardware compatibility
    asm_lines = [f"; Auto-generated by sw/pdlcc.py from {name} (proof-carrying WCET checked)"]
    if xbar_clause:
        asm_lines.append(f".xbar {xbar_clause}")
    if reflex_clause:
        asm_lines.append(f".reflex {reflex_clause}")
    asm_lines.append(f".lane {lane}")
    asm_lines.append(f"  .div {div_int}, {div_frac}")
    cfg_parts = [f"shift_out={shift_out}", f"shift_in={shift_in}"]
    if crc_mode:
        cfg_parts.append(f"crc={crc_mode}")
    asm_lines.append("  .cfg " + ", ".join(cfg_parts))
    if lct_preset:
        asm_lines.append(f"  .lct {lct_preset}")
    if tx_bytes:
        asm_lines.append(f"  .tx {tx_bytes}")

    inv_points: Dict[int, List[str]] = {}
    for pt_name, idx in points.items():
        inv_points.setdefault(idx, []).append(pt_name)
    for idx, st in enumerate(steps):
        for pt_name in inv_points.get(idx, []):
            asm_lines.append(f"{pt_name}:")
        asm_lines.append(f"  {st.asm_line}")
    asm_text = "\n".join(asm_lines) + "\n"
    assembled = assemble(asm_text)
    cert = {
        "name": name,
        "clk_hz": clk_hz,
        "div_int": div_int,
        "div_frac": div_frac,
        "word_count": len(assembled.lanes[lane].words),
        "lct_preset": lct_preset,
        "budgets": cert_entries,
        "status": "PROVED_WCET_OK",
    }
    return PdlCompileResult(asm_text=asm_text, certificate=cert, word_count=len(assembled.lanes[lane].words))


def emit_lean_certificate(cert: dict) -> str:
    """Emit a machine-checked Lean 4 theorem module for `cert` (zero sorry, zero custom axioms)."""
    mod_base = re.sub(r"[^A-Za-z0-9_]", "_", cert["name"].replace(".pdl", ""))
    lines = [
        f"-- Auto-generated by sw/pdlcc.py for {cert['name']}",
        f"namespace Cert_{mod_base}",
    ]
    for b in cert.get("budgets", []):
        bname = re.sub(r"[^A-Za-z0-9_]", "_", b["name"])
        steps_lit = ", ".join(f"⟨{int(c)}, false⟩" for c in b["step_cycles"])
        lines.append(
            f"theorem {bname}_accepted : DeadlineCert.checkBudget [{steps_lit}] {int(b['budget_cycles'])} = true := rfl"
        )
    lines.append(f"end Cert_{mod_base}")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Compile proof-carrying .pdl protocol spec.")
    parser.add_argument("input", type=Path)
    parser.add_argument("-o", "--out-asm", type=Path, default=None)
    parser.add_argument("--cert", type=Path, default=None)
    parser.add_argument("--emit-lean", type=Path, default=None)
    args = parser.parse_args()
    res = compile_pdl(args.input.read_text(encoding="utf-8"), name=args.input.name)
    if args.out_asm:
        args.out_asm.parent.mkdir(parents=True, exist_ok=True)
        args.out_asm.write_text(res.asm_text, encoding="utf-8")
    if args.cert:
        args.cert.parent.mkdir(parents=True, exist_ok=True)
        args.cert.write_text(json.dumps(res.certificate, indent=2) + "\n", encoding="utf-8")
    if args.emit_lean:
        args.emit_lean.parent.mkdir(parents=True, exist_ok=True)
        args.emit_lean.write_text(
            "import ProtocolProofs.DeadlineCert\n\n" + emit_lean_certificate(res.certificate),
            encoding="utf-8",
        )
    print(json.dumps(res.certificate, indent=2))


if __name__ == "__main__":
    main()
