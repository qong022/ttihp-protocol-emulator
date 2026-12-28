"""Mutation testing harness for the Protocol Engine verification suite.

Plants 8 realistic bugs into isolated temporary copies of `sw/sim.py` (never
touching the repository files) and runs the full `pytest` suite against each
mutant via `PYTHONPATH`. A mutant is KILLED if at least one test fails.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Mutant:
    id: str
    description: str
    target_rel: str
    old: str
    new: str


MUTANTS: List[Mutant] = [
    Mutant(
        id="M1",
        description="Corrupted CRC-15/CAN polynomial (0x4599 -> 0x4598)",
        target_rel="sw/sim.py",
        old="return (nxt ^ 0x4599) if fb else nxt",
        new="return (nxt ^ 0x4598) if fb else nxt",
    ),
    Mutant(
        id="M2",
        description="Off-by-one inline delay counter (delay_cnt > 0 -> delay_cnt > 1)",
        target_rel="sw/sim.py",
        old="if lane.delay_cnt > 0:\n            lane.delay_cnt -= 1",
        new="if lane.delay_cnt > 1:\n            lane.delay_cnt -= 1",
    ),
    Mutant(
        id="M3",
        description="Broken hardware open-drain (drives push-pull high instead of Hi-Z)",
        target_rel="sw/sim.py",
        old="final_oe = 1 if (oe and not val) else 0\n                final_val = 0",
        new="final_oe = oe\n                final_val = val",
    ),
    Mutant(
        id="M4",
        description="Wrong JMP X-- condition (tests after decrement instead of before)",
        target_rel="sw/sim.py",
        old="elif cond == 2:\n                    take = lane.x != 0\n                    lane.x = (lane.x - 1) & 0xFF",
        new="elif cond == 2:\n                    lane.x = (lane.x - 1) & 0xFF\n                    take = lane.x != 0",
    ),
    Mutant(
        id="M5",
        description="Off-by-one FIFO depth limit (FIFO_DEPTH = 7 instead of 8)",
        target_rel="sw/sim.py",
        old="FIFO_DEPTH = 8",
        new="FIFO_DEPTH = 7",
    ),
    Mutant(
        id="M6",
        description="Wrong USB bit-stuffing run length (stuff after 5 ones instead of 6)",
        target_rel="sw/sim.py",
        old="if ((op >> 5) & 1) and lane.stuff_cnt == 6:\n                        lc_out = lane.nrzi_state ^ 1",
        new="if ((op >> 5) & 1) and lane.stuff_cnt == 5:\n                        lc_out = lane.nrzi_state ^ 1",
    ),
    Mutant(
        id="M7",
        description="Inverted TS DELTA arithmetic (adds instead of subtracts)",
        target_rel="sw/sim.py",
        old="delta = (self.sys_timer - lane.ts_cap) & 0xFFFF",
        new="delta = (self.sys_timer + lane.ts_cap) & 0xFFFF",
    ),
    Mutant(
        id="M8",
        description="Inverted NRZI TX polarity (toggles on 1 instead of 0)",
        target_rel="sw/sim.py",
        old="lc_out = lane.nrzi_state if lc_bit else (lane.nrzi_state ^ 1)",
        new="lc_out = (lane.nrzi_state ^ 1) if lc_bit else lane.nrzi_state",
    ),
]


def run_mutations() -> int:
    killed = 0
    print(f"Running {len(MUTANTS)} isolated mutants against pytest suite...\n")
    for m in MUTANTS:
        with tempfile.TemporaryDirectory(prefix=f"tt_mut_{m.id}_") as tmp:
            tmp_path = Path(tmp)
            shutil.copytree(REPO_ROOT / "sw", tmp_path / "sw", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(REPO_ROOT / "programs", tmp_path / "programs")
            target = tmp_path / m.target_rel
            src = target.read_text(encoding="utf-8")
            count = src.count(m.old)
            if count != 1:
                print(f"[{m.id}] ERROR: target snippet matched {count} times!")
                return 2
            target.write_text(src.replace(m.old, m.new, 1), encoding="utf-8")

            env = dict(os.environ)
            env["PYTHONPATH"] = str(tmp_path)
            res = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "--tb=no", "sw/test_toolchain.py", "sw/test_protocols.py"],
                cwd=tmp_path,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            status = "KILLED" if res.returncode != 0 else "SURVIVED"
            if status == "KILLED":
                killed += 1
            summary_line = (res.stdout.strip().splitlines() or [""])[-1]
            print(f"[{m.id}] {status:8s} | {m.description} | {summary_line}")

    rate = (killed / len(MUTANTS)) * 100.0
    print(f"\nMutation Score: {killed} / {len(MUTANTS)} ({rate:.1f}%) killed")
    return 0 if killed == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(run_mutations())
