"""Automated verification check for `web/` Signal Lab and Offline Studio."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent.parent


def check_web() -> dict:
    errors = []
    idx = WEB_DIR / "index.html"
    studio = WEB_DIR / "studio.html"
    for f in (idx, studio):
        if not f.is_file():
            errors.append(f"Missing {f.name}")
            continue
        txt = f.read_text(encoding="utf-8")
        if "Unfabricated ASIC" not in txt:
            errors.append(f"{f.name} missing Unfabricated ASIC disclosure")
    if studio.is_file():
        st_txt = studio.read_text(encoding="utf-8")
        ext_urls = re.findall(r"https?://[^\s\"']+", st_txt)
        if ext_urls:
            errors.append(f"studio.html contains external URLs (violates zero-network): {ext_urls}")
    sha_file = WEB_DIR.parent / "dist" / "SHA256SUMS"
    if sha_file.is_file():
        for line in sha_file.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            expected_h, rel = line.split("  ", 1)
            target = sha_file.parent / rel
            if not target.is_file():
                errors.append(f"SHA256SUMS missing file {rel}")
            else:
                actual = hashlib.sha256(target.read_bytes()).hexdigest()
                if actual != expected_h:
                    errors.append(f"SHA256 mismatch on {rel}")
    return {"status": "PASS" if not errors else "FAIL", "errors": errors}


if __name__ == "__main__":
    res = check_web()
    print(json.dumps(res, indent=2))
    sys.exit(0 if res["status"] == "PASS" else 1)
