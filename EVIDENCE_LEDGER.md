# EVIDENCE_LEDGER.md — Single Source of Truth (`v3-peak`)

Last updated: `2026-12-28T14:17:00+05:30`
Epistemic notice: This ASIC is **unfabricated**. Every number below is copied verbatim from local command outputs, JSON artifacts, or GitHub API metadata — never estimated or rounded up.

## Protected Baseline (`v2-submitted` / `6fcb0f4`)

| Claim | Exact Value | Source |
| --- | --- | --- |
| Baseline commit / tag | `v2-submitted` -> `6fcb0f452c3274022eacfa22d992840f3dc50cea` (`main` untouched) | `git tag -l -n1`, `git branch -vv` |
| Baseline `test` / `docs` / `gds` CI | `52224965162` / `52224965236` / `52224965094` (all `completed/success`; `gds`, `gl_test`, `viewer`, `precheck` green) | GitHub REST API |
| Baseline inner GDS logs/metrics | `BLOCKED (HTTP 401/403)` unauthenticated | GitHub REST API |

## `v3-peak` Verified Local Evidence

| Claim | Exact Value | Source / Artifact |
| --- | --- | --- |
| Full Python `pytest` suite | **`142 passed in 21.03s`** (`contracts`: 7, `protocol_suite`: 57, `protocols`: 15, `stage2`: 19, `toolchain`: 33, `v3_features`: 11) | `python -m pytest -v` |
| Constrained-random lockstep fuzz | `seed=2026, cycles=100000, l0_words=58, l1_words=58, l0_inst=34699, l1_inst=39421, uio_bit_toggles=4475, l0_crc=0x0044, l1_crc=0x1021, l0_pc=19, l1_pc=37` | `evidence/fuzz_100k.json` |
| Golden-model mutation testing | **`40/40 (100.0%) KILLED`** (`sw/sim.py`; initial run `37/40` fixed honestly) | `evidence/golden_mutants.json` |
| Exhaustive `LCT` FSM proofs | **`8/8 PROVED`** (`nrz`, `usb_ls_nrzi_stuff` R_max=7 ±7.14%, `can_stuff` R_max=5 ±10.0%, `can_alt_stuff` R_max=5 ±10.0%, `hdlc` R_max=6 ±8.33%, `manchester` R_max=2 ±25.0%, `diff_manchester` R_max=2 ±25.0%, `biphase_mark` R_max=2 ±25.0%) | `evidence/lct_proofs.json` |
| Analytical shmoo sweep | **`775` pts**: `uart` 276/300 (`92.0%`), `spi` 144/144 (`100.0%`), `i2c` 100/100 (`100.0%`), `manchester` 231/231 (`100.0%`) | `evidence/margin_shmoo.json` |
| `sw/pdlcc.py` deadline compiler | `6/6` `.pdl` compiled; `10/10` rejections `E101`–`E110` verified | `sw/test_stage2.py` |
| Lean 4.16.0 proofs | **`Build completed successfully`** (exit `0`, zero `sorry`; axioms audited verbatim) | `evidence/lean_build.log` |
| Pre-committed blind draw | `candidates_sha256`: `064213facebf3f774e56a91e568ba726291ec04de5fe2c29b3c5d9961d102096`; `seed_hash`: `c11892e4268bcec7f39cd292e7855ec42e10cf3268fc04ed83df67e40a2a6805`; drawn: `["nmea_0183", "j1850_vpw", "mbus_en13757", "spacewire_ds"]` | `evidence/blind_draw.json` |
| Protocol library counts | `54` `.asm` files + `6` `.pdl` files in `programs/` | `Get-ChildItem programs` / `sw/test_protocol_suite.py` |
| OpenOCD `remote_bitbang` (digital-only) | `tck_edges=41, bits_read=32, idcode_hex="0x10005093", matches_expected=true` | `python sw/interop/openocd_bitbang.py` |
| Ethernet ARP CRC-32 (digital-only) | `frame_len_bytes=46, hw_fcs_hex="0xBCE8D66C", zlib_fcs_hex="0xBCE8D66C", valid_frame_accepted=true, corrupt_1bit_rejected=true` | `python sw/interop/eth_arp_responder.py` |
| Drawn-GDS probe self-test | `PASS` (caught `swap_sram_pin`, `synthetic_short`, `synthetic_open`) | `evidence/gds_probe_audit.json` |
| Offline Studio packaging & web check | `dist/v3_offline_studio.zip` (`11,968 B`, `sha256=b485db6ea233160bcfc30f3c7bf91c7fb025359c08700daed0e8aa700eec83a3`); `web/lab/check.py` `{"status": "PASS", "errors": []}` | `sw/package_web.py`, `web/lab/check.py` |
| Judge one-command replay | `Done in 0.01s` (`PROVED_WCET_OK`, `LCT PROVED`, ARP `0xBCE8D66C`, OpenOCD `0x10005093`) | `python sw/judge_demo.py` |
| Formal mutant patterns defined | `22` mutants (`formal/formal_mutants.py`) | Python `Mutant(` count |
| `tt_block_8x4_pgvdd.def` TT pin X span | `min=29.76 max=191.04 (count=43)` | Raw DEF read from `tt-support-tools@18d8371` |
| SRAM PG column pitch (`256/512/1024x16`) | Width `236.8 µm`, `11.24 µm` pitch, `VSS!` `+5.62 µm`, `VDD!` & `VDDARRAY!` aligned, `A_CLK` bottom edge (`y=0..0.26`) | Raw LEFs from `IHP-Open-PDK@e73adb4` |

## Previous `v3-peak` Commit `71bf910` CI Results (Superseded by Next Push)

- `docs` run `52256561667`: `completed/success`
- `test` run `52256561699`: `completed/failure` (single Tape SRAM burst readback mismatch → fixed locally via `rd_reload_pipe[3]`)
- `gds` run `52256561719`: `completed/failure` (failed in `Build GDS`, 151 s → fixed locally via official `Project.ExtendPowerStripes` + `src/pdn_cfg.tcl` + `src/sram_bb.v` + `x=273.12/1352.16`)

## Previous `v3-peak` Commit `f8575d2` CI Results (Superseded by Surgical Fix Push)

- `test` (`52261002252`), `docs` (`52261002272`), `lean` (`52261002174`), `pages` (`52261002265`): **`completed/success`**
- `formal` (`52261002294`): `completed/failure` at `chip_mmio_cover` (`formal_chip_mmio.sv:41` unreached at `depth 12`) → fixed depths across `chip_mmio`/`hostport`/`fifos`/`core`
- `gds` (`52259800469` & `52261002169`): 6 h timeout at `DRT` iter 44 (`8,703` violations) → single-column right-edge `2.5 KB` SRAM (`x=1352.16`, `9.83%` raw / `13.72%` haloed) + `PL_TARGET_DENSITY_PCT=42` + `GRT_ALLOW_CONGESTION=0` + `DRT_OPT_ITERS=32` + shared `LCT` read mux

## Pending CI Items (`PENDING_CI_RUN` — Re-Check After Next Push)

- `test.yaml`: `cocotb` RTL (`512x16` + `256x16`) + `5,120`-cycle fuzz + `sigrok-cli` + `12` real-Verilog RTL mutants (`test/rtl_mutation_test.py`)
- `formal.yaml`: Verilator `-Wall` + 10 SymbiYosys suites (per-suite TSV table) + 22 RTL/CDC formal mutants
- `lean.yaml`: Linux CI mirror of `lake build`
- `pages.yaml`: GitHub Pages deployment of `web/`
- `gds.yaml`: LibreLane 3.1.0 GDS (`60 MHz`, single-column `2.5 KB` SRAM), compact DRT/GRT/STA summary, `sw/audit_gds.py` on real GDS, `gl_test`, `precheck`, `viewer`
