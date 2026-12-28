# PROGRESS.md — `ttihp-protocol-emulator` (`v3-peak`)

Last updated: `2026-12-28T14:17:00+05:30`
Active branch: `v3-peak` (branched from protected baseline tag `v2-submitted` -> `6fcb0f452c3274022eacfa22d992840f3dc50cea`; `main` untouched)
Deadline target: `2027-01-18 23:59 AoE`

## Stage Checklist (Autonomous `v3-peak` Run)

| Stage | Scope | Status | Notes / Next Gate |
| --- | --- | --- | --- |
| Phase 0 | Read-only baseline audit, SRAM & toolchain probe, ledger init | `VERIFIED` | `v2-submitted` (`6fcb0f4`) tagged; baseline CI `52224965094` metadata logged |
| Stage 1 | `v3-peak` 60 MHz RTL (`src/` 9 modules + `sram_bb.v`), 4 KB SRAM, `Project.ExtendPowerStripes` PDN plugin, `rd_reload_pipe[3]` fix, CRC-32/CRC-5 fixes | `VERIFIED` (local); `PENDING_CI_RUN` (push) | `71bf910` `gds` failed early (`52256561719`); replaced w/ official `ttihp-cmos5l-sram-example` `ExtendPowerStripes` + `x=273.12/1352.16` |
| Stage 2 | `sw/lct.py` (8/8 `PROVED`), `sw/margin.py` (775 pts), `sw/pdlcc.py` (6 `.pdl` + `E101`–`E110`) | `VERIFIED` | Receipts written to `evidence/{lct_proofs,margin_shmoo}.json`, `docs/margin.md` |
| Stage 3 | Lean 4.16.0 proofs (zero `sorry`), 10 SBY suites + 22 formal mutants, 100k fuzz, 40 golden mutants, `audit_gds.py` | `VERIFIED` (local); `PENDING_CI_RUN` (SBY + real GDS) | `lake build` exit `0`; `fuzz_100k` OK; golden mutants **`40/40 (100.0%)`**; `audit_gds --self-test` PASS |
| Stage 4 | 54 `.asm` + 6 `.pdl` protocols, 4 pre-committed blind random, `sigrok_decode.py`, OpenOCD + ARP digital interop | `VERIFIED` (local); `PENDING_CI_RUN` (`sigrok-cli`) | `142 passed in 21.03s`; OpenOCD `0x10005093`; ARP `0xBCE8D66C` |
| Stage 5 | Dark-mode Web Lab + Offline Studio (`web/`), `judge_demo.py`, `rp2350_bringup.py`, full `docs/` + flagship `README.md` | `VERIFIED` | `web/lab/check.py` `PASS` (`11,968 B` ZIP); `judge_demo` `0.01s`; CRC placeholder `0x6D4A1F91` caught & fixed to `0x66074786` |
| Stage 6 | Commit & push `origin v3-peak`, poll CI (`test`, `formal`, `lean`, `docs`, `pages`, `gds`), self-heal | `IN_PROGRESS` | Pushing next |
| Stage 7 | Final audit report & Jane Street submission pack (`<=100` words/answer) | `PENDING` | Runs right after Stage 6 polling |
