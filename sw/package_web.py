"""Package self-contained zero-network Offline Studio ZIP with SHA256SUMS."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path


def main() -> None:
    repo = Path(__file__).resolve().parent.parent
    dist = repo / "dist"
    dist.mkdir(exist_ok=True)
    zip_path = dist / "v4_offline_studio.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(repo / "web" / "studio.html", "studio.html")
        zf.write(repo / "web" / "index.html", "index.html")
        zf.write(repo / "docs" / "isa.md", "isa.md")
        zf.write(repo / "docs" / "datasheet.md", "datasheet.md")
    h = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    (dist / "SHA256SUMS").write_text(f"{h}  {zip_path.name}\n", encoding="utf-8")
    print(f"Packaged {zip_path} ({zip_path.stat().st_size} B) sha256={h}")


if __name__ == "__main__":
    main()
