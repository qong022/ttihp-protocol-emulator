# PROGRESS.md — `ttihp-protocol-emulator` (`v3-peak`)

Last updated: `2026-12-28T12:55:12+05:30`
Active branch: `v3-peak` (branched from protected baseline tag `v2-submitted` -> `6fcb0f452c3274022eacfa22d992840f3dc50cea`)
Deadline target: `2027-01-18 23:59 AoE`

## Phase Checklist

| Phase | Scope | Status | Gate / Blocker |
| --- | --- | --- | --- |
| Phase 0 | Read-only baseline audit, SRAM & toolchain probe, ledger init | `VERIFIED` (with CI log download `BLOCKED` unauthenticated) | Awaiting user approval before Phase 1 RTL edits |
| Phase 1 | `v3-peak` RTL (SRAM macros, `LCT`, CDR, CRC, `TS`/`WAIT_AT`, Reflex Crossbar, `FJOIN`, hardened pads/SPI/Chip ID) | `NOT_STARTED` | Requires Phase 0 approval |
| Phase 2 | `sw/lct.py` prover, `sw/margin.py` shmoo, `sw/pdlcc.py` deadline compiler | `NOT_STARTED` | Depends on Phase 1 |
| Phase 3 | L1–L6 verification (100k fuzz, 35–50+ RTL mutants, SBY formal + mutants, optional Lean 4, DRC/LVS/GDS probe, 3-corner OpenSTA, 3-PVT SDF) | `NOT_STARTED` | Depends on Phase 2 |
| Phase 4 | `v3-rtl-freeze` tag + `src/` SHA-256 lock | `NOT_STARTED` | Depends on Phase 3 |
| Phase 5 | Post-freeze protocol blitz (35–50+ protocols), blind public-random test, `sigrok-cli`, host SW interop | `NOT_STARTED` | Depends on Phase 4 |
| Phase 6 | `docs/physical-limits.md`, `docs/ai-attribution.md`, RP2350 BIST, `make judge-demo`, Web Signal Lab / Offline Studio, flagship `README.md` | `NOT_STARTED` | Depends on Phase 5 |
| Phase 7 | Final CI sign-off & Jane Street submission pack | `NOT_STARTED` | Depends on Phase 6 |

## Phase 0 Commands Run & Status

| Item | Status | Exact Command / Probe | Timestamp / Notes |
| --- | --- | --- | --- |
| 1. Baseline tag & branch | `VERIFIED` | `git status --short --branch; git rev-parse HEAD; git tag -l -n1` | `v2-submitted` -> `6fcb0f452c3274022eacfa22d992840f3dc50cea`; on clean `v3-peak`; `runs/` and `tt_submission/` absent (`False`) |
| 2. File & line inventory | `VERIFIED` | Python byte/newline counter over `src/`, `test/`, `sw/`, `programs/`, `docs/`, `.github/workflows/`, root | Complete exact counts recorded in Phase 0 report and `EVIDENCE_LEDGER.md` |
| 3. Architectural dump | `VERIFIED` | Verbatim reads of `info.yaml`, `src/config.json`, `test/Makefile`, `.github/workflows/gds.yaml`, all 6 `src/*.v` files | Complete port/register/reset/datapath audit recorded below |
| 4. CI run `52224965094` metadata | `VERIFIED` | `GET https://api.github.com/repos/qong022/ttihp-protocol-emulator/actions/runs/52224965094` (+ `/jobs`, `/artifacts`) | Run + all 4 jobs `completed/success`; 6 non-expired artifacts listed |
| 4b. CI run `52224965094` inner metrics | `BLOCKED` | `GET .../artifacts/18028356892/zip` & `GET .../runs/52224965094/logs` | `HTTP Error 401: Unauthorized` (artifacts), `HTTP Error 403: Forbidden` (logs); `gh` CLI missing locally |
| 5. Pinned PDK & SRAM probe | `VERIFIED` | GitHub API/raw reads of `TinyTapeout/tt-gds-action@ttihp27a`, `TinyTapeout/tt-support-tools@18d8371`, `librelane/librelane@3.1.0`, `IHP-GmbH/IHP-Open-PDK@e73adb4` | Exact commit SHAs, `sg13cmos5l_sram` symlink, LEF sizes/pins/layers, LibreLane 3.1.0 keys, and `256x16` `.lib` delays extracted |
| 6. Local toolchain probe | `VERIFIED` | Python `shutil.which` + `--version` + Win32 `GlobalMemoryStatusEx` + `shutil.disk_usage` | `git`, `python` 3.14.6, `pytest` 8.4.2, `cocotb` 2.1.0, `lean` 4.16.0, `lake` 5.0.0 present; `iverilog`/`verilator`/`yosys`/`sby`/`gh`/etc. missing; 7.80 GiB RAM (0.98 GiB free at probe time) |
| 7. Ledger initialization | `VERIFIED` | Created `PROGRESS.md`, `DECISIONS.md`, `EVIDENCE_LEDGER.md`, `AI_LOG.md` | Phase 0 facts only; no RTL/test/sw/doc edits |
| 8. Stop gate | `IN_PROGRESS` | Output Phase 0 report and wait for user approval | Do NOT edit `src/`, `sw/`, `programs/`, `test/`, or `docs/` yet |
