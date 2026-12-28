"""Deterministic public-seed draw for the 4 blind protocol challenges.

Uses SHA-256 of `<date>:<candidates_file_sha256>` to draw 4 unique protocols
from `docs/blind_candidates.json` without cherry-picking.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def draw(candidates_path: Path = Path("docs/blind_candidates.json")) -> dict:
    raw = candidates_path.read_bytes()
    doc = json.loads(raw.decode("utf-8"))
    file_sha = hashlib.sha256(raw).hexdigest()
    seed_str = f"{doc['committed_date']}:{file_sha}"
    seed_hash = hashlib.sha256(seed_str.encode("utf-8")).hexdigest()
    pool = list(doc["candidates"])
    picked = []
    counter = 0
    while len(picked) < doc["draw_count"]:
        h = hashlib.sha256(f"{seed_hash}:{counter}".encode("utf-8")).digest()
        idx = int.from_bytes(h[:4], "big") % len(pool)
        cand = pool.pop(idx)
        picked.append(cand)
        counter += 1
    return {
        "committed_date": doc["committed_date"],
        "candidates_sha256": file_sha,
        "seed_string": seed_str,
        "seed_hash": seed_hash,
        "drawn": picked,
    }


if __name__ == "__main__":
    print(json.dumps(draw(), indent=2))
