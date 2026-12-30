# PROGRESS.md — `ttihp-protocol-emulator` (`v3-peak`)

Last updated: `2026-12-30T19:54:00+05:30`
Active branch: `v3-peak` (branched from protected baseline tag `v2-submitted` -> `6fcb0f452c3274022eacfa22d992840f3dc50cea`; `main` untouched)
Deadline target: `2027-01-18 23:59 AoE`

## Stage Checklist (Autonomous `v3-peak` Run)

| Stage | Scope | Status | Notes / Next Gate |
| --- | --- | --- | --- |
| Phase 0 | Read-only baseline audit, SRAM & toolchain probe, ledger init | `VERIFIED` | `v2-submitted` (`6fcb0f4`) tagged; baseline CI `52224965094` metadata logged |
| Stage 1 | `v3-peak` 60 MHz RTL (`src/` 9 modules + `sram_bb.v`), SRAM macros, `Project.ExtendPowerStripes` PDN plugin, `rd_reload_pipe[3]` fix, CRC-32/CRC-5 fixes | `VERIFIED` (`cbaf86f` `test` green); `gds` `GRT-0116` fix queued | `a01e687`/`cbaf86f` fast-failed at `GRT-0116` (`Metal3` `4,384` H overflow from `2,785` pre-GRT hold buffers + `GRT_ADJUSTMENT=0.25`); tuned `src/config.json` (`DENSITY=50`, `PL_HOLD=0.0`, `GRT_HOLD=0.05`, `GRT_ADJ=0.12`, halos `12/16`) |
| Stage 2 | `sw/lct.py` (8/8 `PROVED`), `sw/margin.py` (775 pts), `sw/pdlcc.py` (6 `.pdl` + `E101`–`E110`) | `VERIFIED` | Receipts written to `evidence/{lct_proofs,margin_shmoo}.json`, `docs/margin.md` |
| Stage 3 | Lean 4.16.0 proofs (zero `sorry`), 10 SBY suites + 22 formal mutants, 12 real-Verilog RTL mutants, 100k fuzz, 40 golden mutants, `audit_gds.py` | `VERIFIED` (`test` `12/12`, `lean`, `10/10` SBY); `22/22` formal mutant fix queued | `cbaf86f` passed `10/10` SBY suites, killed `13/22` formal mutants; fixed all 9 survivors (`M01`, `M04`, `M05`, `M10`, `M12`, `M13`, `M14`–`M16`) |
| Stage 4 | 54 `.asm` + 6 `.pdl` protocols, 4 pre-committed blind random, `sigrok_decode.py`, OpenOCD + ARP digital interop | `VERIFIED` | `test` `52758985443` green on `cbaf86f` |
| Stage 5 | Dark-mode Web Lab + Offline Studio (`web/`), `judge_demo.py`, `rp2350_bringup.py`, full `docs/` + flagship `README.md` | `VERIFIED` | `docs` `52758985474` & `pages` `52758985519` green on `cbaf86f` |
| Stage 6 | Verify locally, commit & push `v3-peak`, poll CI (`test`, `formal`, `lean`, `docs`, `pages`, `gds`) | `IN_PROGRESS` | Running local checks before push |
| Stage 7 | Final audit report & `v3-rtl-freeze` gate | `PENDING` | Tag once `test` + `formal` + `gds` + `gl_test` + `precheck` all pass |
