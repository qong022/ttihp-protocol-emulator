# PROGRESS.md — `ttihp-protocol-emulator` (`v3-peak`)

Last updated: `2026-12-30T19:54:00+05:30`
Active branch: `v3-peak` (branched from protected baseline tag `v2-submitted` -> `6fcb0f452c3274022eacfa22d992840f3dc50cea`; `main` untouched)
Deadline target: `2027-01-18 23:59 AoE`

## Stage Checklist (Autonomous `v3-peak` Run)

| Stage | Scope | Status | Notes / Next Gate |
| --- | --- | --- | --- |
| Phase 0 | Read-only baseline audit, SRAM & toolchain probe, ledger init | `VERIFIED` | `v2-submitted` (`6fcb0f4`) tagged; baseline CI `52224965094` metadata logged |
| Stage 1 | `v3-peak` 60 MHz RTL (`src/` 9 modules + `sram_bb.v`), SRAM macros, `Project.ExtendPowerStripes` PDN plugin, `rd_reload_pipe[3]` fix, CRC-32/CRC-5 fixes | `VERIFIED` | **`00a0e96` (`52899547350`):** `0/0/0` GRT, `0` Route DRC, `0/0/0/0/0/0/0` Netgen LVS, `10/10` `precheck` ✅, `0` setup/`0` hold vios across all 3 corners @ 60 MHz |
| Stage 2 | `sw/lct.py` (8/8 `PROVED`), `sw/margin.py` (775 pts), `sw/pdlcc.py` (6 `.pdl` + `E101`–`E110`) | `VERIFIED` | Receipts written to `evidence/{lct_proofs,margin_shmoo}.json`, `docs/margin.md` |
| Stage 3 | Lean 4.16.0 proofs (zero `sorry`), 10 SBY suites + 22 formal mutants, 12 real-Verilog RTL mutants, 100k fuzz, 40 golden mutants, `audit_gds.py` | `VERIFIED` | `00a0e96`: `formal` `10/10` + **`22/22`**, `test` `142/142` + `cocotb 17/17` + **`12/12`**, `lean` ✅, `golden 40/40`; `audit_gds.py` parser fix queued |
| Stage 4 | 54 `.asm` + 6 `.pdl` protocols, 4 pre-committed blind random, `sigrok_decode.py`, OpenOCD + ARP digital interop | `VERIFIED` (`sigrok` CSV fix queued) | `test` `52899547393` green; `sigrok_decode.py` upgraded to exact `6 MHz` CSV |
| Stage 5 | Dark-mode Web Lab + Offline Studio (`web/`), `judge_demo.py`, `rp2350_bringup.py`, full `docs/` + flagship `README.md` | `VERIFIED` | Updated to `x=1474.56`, `256x16`, and verified `00a0e96` raw GDS/OpenSTA/LVS/DRC numbers |
| Stage 6 | Final non-RTL CI re-verify (`gl_test 17/17`, `sigrok 0x54x2`, `audit_gds PASS`) | `IN_PROGRESS` | Pushing non-RTL fix + docs sync (`src/` untouched!) |
| Stage 7 | Final audit report & `v3-rtl-freeze` gate | `PENDING` | Tag once `test` + `formal` + `lean` + `gds` + `gl_test` + `precheck` + `viewer` all pass |
