# AI_LOG.md — Honest AI Assistance & Independent Verification Log

Last updated: `2026-12-28T12:55:12+05:30`
Feeds future `docs/ai-attribution.md` (required for transparent Jane Street × Tiny Tapeout disclosure).

## Phase 0 (`v3-peak` Read-Only Baseline Audit)

| Work Item | AI Role | Independent Verification / Tool Check | Status |
| --- | --- | --- | --- |
| Git baseline tag `v2-submitted` & branch `v3-peak` | Executed git commands | `git rev-parse HEAD`, `git status --short --branch`, `git tag -l -n1` | Verified |
| Repository file/line/byte inventory | Wrote short Python counter | Executed locally on `v3-peak` working tree | Verified |
| Architectural dump of `info.yaml`, `src/config.json`, `test/Makefile`, `.github/workflows/gds.yaml`, and all 6 `src/*.v` files | Read files verbatim and summarized ports/regs/reset/issues | Direct `read_file` outputs | Verified (manual inspection; no lint/sim run in Phase 0) |
| GitHub Actions run `52224965094` / `52224965162` / `52224965236` metadata | Queried GitHub REST API via Python | Raw API JSON responses; inner artifact/log numbers explicitly marked `BLOCKED (HTTP 401/403)` | Metadata verified; inner reports pending |
| PDK pin & SRAM macro catalog probe (`tt-gds-action`, `tt-support-tools`, `librelane`, `IHP-Open-PDK`) | Queried GitHub API / raw files via Python | Verbatim LEF, `.lib`, `.v`, `def`, `action.yml`, `flow.py`, `pdk_hashes.yaml` outputs | Verified |
| Local toolchain & host resource probe | Executed Python probe script | `shutil.which`, `--version`, Win32 `GlobalMemoryStatusEx`, `shutil.disk_usage` | Verified |
| Ledger files (`PROGRESS.md`, `DECISIONS.md`, `EVIDENCE_LEDGER.md`, `AI_LOG.md`) | Authored from Phase 0 raw tool outputs | Cross-checked against tool outputs; unverified items labeled `PENDING`/`BLOCKED`/`NOT RUN` | Verified |

## Inherited Baseline (`v2-submitted` / `6fcb0f4`)
- Baseline `src/*.v`, `sw/*.py`, `programs/*.asm`, `test/*`, and `docs/*` were developed with AI assistance in prior sessions and passed GitHub Actions `test` (`52224965162`), `docs` (`52224965236`), and `gds` (`52224965094`: `gds`, `gl_test`, `viewer`, `precheck`) as confirmed via GitHub API in Phase 0. Detailed per-module attribution and v3 independent verification (`verilator`, `cocotb`, `sby`, `netgen`, `klayout`, `lean`, mutation tests) will be logged per phase as executed.
