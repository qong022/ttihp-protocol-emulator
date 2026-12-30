# PROGRESS.md — `ttihp-protocol-emulator` (`v3-peak`)

Last updated: `2026-12-30T18:47:00+05:30`
Active branch: `v3-peak` (branched from protected baseline tag `v2-submitted` -> `6fcb0f452c3274022eacfa22d992840f3dc50cea`; `main` untouched)
Deadline target: `2027-01-18 23:59 AoE`

## Stage Checklist (Autonomous `v3-peak` Run)

| Stage | Scope | Status | Notes / Next Gate |
| --- | --- | --- | --- |
| Phase 0 | Read-only baseline audit, SRAM & toolchain probe, ledger init | `VERIFIED` | `v2-submitted` (`6fcb0f4`) tagged; baseline CI `52224965094` metadata logged |
| Stage 1 | `v3-peak` 60 MHz RTL (`src/` 9 modules + `sram_bb.v`), SRAM macros, `Project.ExtendPowerStripes` PDN plugin, `rd_reload_pipe[3]` fix, CRC-32/CRC-5 fixes | `VERIFIED` (`f8575d2` `test` green); surgical fix queued | `52259800469` & `52261002169` timed out in DRT (8,703 violations) → refactored to single-column right-edge `2.5 KB` SRAM (`x=1352.16`) + `PL_TARGET_DENSITY_PCT=42` + shared `LCT` mux |
| Stage 2 | `sw/lct.py` (8/8 `PROVED`), `sw/margin.py` (775 pts), `sw/pdlcc.py` (6 `.pdl` + `E101`–`E110`) | `VERIFIED` | Receipts written to `evidence/{lct_proofs,margin_shmoo}.json`, `docs/margin.md` |
| Stage 3 | Lean 4.16.0 proofs (zero `sorry`), 10 SBY suites + 22 formal mutants, 12 real-Verilog RTL mutants, 100k fuzz, 40 golden mutants, `audit_gds.py` | `VERIFIED` (local); `PENDING_CI_RUN` (SBY + RTL mutants + real GDS) | Fixed `chip_mmio.sby` (`cover: depth 18`), `hostport.sby` (`cover: depth 55`), `fifos.sby` (`depth 24`), `core.sby` (`cover: depth 16`), added `formal/Makefile` TSV summary + `test/rtl_mutation_test.py` |
| Stage 4 | 54 `.asm` + 6 `.pdl` protocols, 4 pre-committed blind random, `sigrok_decode.py`, OpenOCD + ARP digital interop | `VERIFIED` | `test` `52261002252` green on `f8575d2` |
| Stage 5 | Dark-mode Web Lab + Offline Studio (`web/`), `judge_demo.py`, `rp2350_bringup.py`, full `docs/` + flagship `README.md` | `VERIFIED` | Updated for `2.5 KB` single-column floorplan (`x=1352.16`) |
| Stage 6 | Commit & push surgical CI fix to `origin v3-peak`, poll CI (`test`, `formal`, `lean`, `docs`, `pages`, `gds`) | `IN_PROGRESS` | Pushing next |
| Stage 7 | Final audit report & `v3-rtl-freeze` gate | `PENDING` | Tag once `test` + `formal` + `gds` + `gl_test` + `precheck` all pass |
