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

## Previous `v3-peak` Commit `cbaf86f` / `a01e687` CI Results (Superseded by Next Push)

- `test` (`52758985443`): **`completed/success`** (`pytest` + `cocotb` w/ `512x16`+`256x16` SRAM + `5,120`-clk fuzz + **`12/12` real-Verilog RTL mutants** + `sigrok-cli` + OpenOCD/ARP)
- `lean` (`52758985473`), `docs` (`52758985474`), `pages` (`52758985519`): **`completed/success`**
- `formal` (`52758985589`): **`10/10` SBY suites PASS**; Step 6 killed **`13/22 (59.1%)`** formal mutants (`M01`, `M04`, `M05`, `M10`, `M12`, `M13`, `M14`, `M15`, `M16` survived → fixed in `formal/*`)
- `gds` (`52758305363` / `52758985454`): `completed/failure` at **`GRT-0116`** (`23,157` Yosys cells / `2,632` FFs / `331,266.27 µm²`; `RSZ-0098 No setup violations` @ 60 MHz; `+1,942` fanout + `+415` CTS + **`+2,785` hold buffers** → `28,359` cells / `43.2%` util; `Metal3` `67.31%` w/ `4,384` H overflow, `Metal4` `6.14%`; `ExtendPowerStripes` spotless: `40` VPWR / `39` VGND stripes, `7/7` aligned on all 3 macros)

## Verified CI Evidence on `701a867` (`v3-peak`)

- **`formal` (`52769962882`):** `completed/success` — **`10/10` SBY suites PASS** (`top_wrapper`, `chip_isolation` incl. async-reset-skew SAT proof, `chip_mmio`, `core_isa`, `core`, `lct_line`, `reflex_ts`, `fifos`, `hostport`, `crc_equiv`); **`Formal mutant score: 22/22 (100.0%)`**.
- **`test` (`52769962816`):** `completed/success` (`pytest` + `cocotb` w/ `512x16`+`256x16` SRAM + fuzz + `12/12` real-Verilog RTL mutants + `sigrok-cli` + OpenOCD/ARP).
- **`lean` (`52769963000`), `docs` (`52769962870`), `pages` (`52769962839`):** `completed/success`.
- **`gds` (`52769470253` on `856b3b0`):** `completed/failure` at `GRT-0116` (`GPL` ovf `3.0530` / `0.36%` tiles; `HPWL 1.466 m`; `2,129` hold buffers; `2,361,650 µm` wirelength; `206,689` vias; `Metal2` `41.73%`/`662` ovf, `Metal3` `47.01%`/`3,069` ovf / `Max H=8`, `Metal4` `3.41%`/`129` ovf, total `32.10%` — proved localized cluster congestion, fixed via `GPL_CELL_PADDING=2`, `DPL_CELL_PADDING=2`, `MAX_FANOUT_CONSTRAINT=16`, `GRT_ADJUSTMENT=0.06`, `GRT_OVERFLOW_ITERS=100`).

## Verified CI Evidence on `00a0e96` (`v3-peak` — Zero RTL Changes From Here to Freeze)

- **`formal` (`52899547425`):** `completed/success` — **`10/10` SBY suites PASS**; **`Formal mutant score: 22/22 (100.0%)`**.
- **`test` (`52899547393`):** `completed/success` — **`142 passed in 8.30s`**, **`cocotb` RTL `17/17 PASS`** (incl. `5,120`-cycle lockstep fuzz), **`RTL mutant score: 12/12 (100.0%)`** (`R01`–`R12`). *(Note: `sigrok-cli 0.7.2` `uart_tx.vcd` returned `uart-1: 15` / `CHECK_OUTPUT`; switched to exact `6.000 MHz` CSV in `sw/sigrok_decode.py`.)*
- **`lean` (`52899547346`), `docs` (`52899547353`), `pages` (`52899547388`):** `completed/success`.
- **`gds` (`52899547350`):** `job=gds` **`completed/success`**, `job=viewer` **`completed/success`**, `job=precheck` **`completed/success` (`10/10` ✅)**, `job=gl_test` **`16/17 PASS`** (only `test_spi_loader_chip_id_and_regs` crashed on `int(dut.uo_out.value)` after starting Lane 0 on uninitialized `u_sram_l0[0]`; fixed test to preload `JMP 0 = 0x7000`).
  - **Die / Core / Util:** `1,225,260` / `1,208,170 µm²`, `28,177` stdcells, `3` macros (`2×512×16 + 1×256×16` @ `x=1474.56`), util `42.801%` (stdcell `36.5664%`).
  - **Routing / LVS / DRC:** `1,847,473 µm` WL, `208,829` vias, **`0` Route DRC**, **`0/0/0/0/0/0/0` Netgen LVS**, **`0` critical disconnected pins**, **`0` KLayout SG13CMOS5L DRC items (`332` rules)**, `0` pin-label items (`21` rules), `0` zero-area items; `4` OpenROAD `ANT-0001` ratio>200 warnings (`178` diodes inserted / `191` antenna cells), `36` Magic LEF-`OBS` overlaps.
  - **3-Corner Post-PnR OpenSTA (`16.67 ns` / `60 MHz`):**
    - `nom_slow_1p08V_125C`: Setup WS **`+0.1796 ns`** (`TNS=0`, `0` vios), Hold WS **`+0.3225 ns`** (`TNS=0`, `0` vios), reg-reg Fmax **`68.2587 MHz`** (`all-path 60.64 MHz`).
    - `nom_typ_1p20V_25C`: Setup WS **`+5.0970 ns`** (`TNS=0`, `0` vios), Hold WS **`+0.1378 ns`** (`TNS=0`, `0` vios), reg-reg Fmax **`109.5246 MHz`** (`all-path 86.41 MHz`), typ power **`13.255 mW`** (`10.904 mW` int, `2.310 mW` sw, `41.1 µW` leak).
    - `nom_fast_1p32V_m40C`: Setup WS **`+8.0339 ns`** (`TNS=0`, `0` vios), Hold WS **`+0.0177 ns`** (`TNS=0`, `0` vios), reg-reg Fmax **`165.3712 MHz`** (`all-path 115.79 MHz`).
  - **Artifacts:** `evidence/v3-signoff-summary.json`, `evidence/v3-metrics.json`, `evidence/v3-layout.sha256` (`10` layout/netlist/SPEF/SDF SHA-256 hashes; GDS sha256 `817aca37a42880d9dc596ae7979aeb5e8bea48abcb6261a1ce10ae3420336252`).

## Pending CI Re-Check Items (`PENDING_CI_RUN` — Non-RTL Fixes Pushed Next)

- `gl_test`: **`17/17 PASS`** (after `JMP 0` preload in `test_spi_loader_chip_id_and_regs`)
- `sigrok-cli 0.7.2`: `uart_tx.csv` exact `6.000 MHz` decode (`0x54, 0x54`)
- `sw/audit_gds.py`: real-GDS `PASS` (after `x=1474.56`, escaped DEF `\!` / wildcard `*`, `.pnl.v`, and `Metal4` stripe overlap checks)

## Verified CI Evidence on `v3-rtl-freeze` (`63c1079`) — All 6 Workflows / 9 Jobs GREEN
- `gds` (`52909192744`): `job=gds` `success`, `job=gl_test` **`17/17 PASS`**, `job=viewer` `success`, `job=precheck` **`10/10` ✅**; `v3_signoff_evidence` (`18311921265`): `audit_gds.py` **`PASS`** (`28/28/28` `Metal4` stripes, `3/3` neg controls caught).
- `test` (`52909192594`): `142 passed`, `cocotb 17/17`, `12/12` RTL mutants, `sigrok-cli 0.7.2` `"uart-1: 54\nuart-1: 54"`.
- `formal` (`52909192808`): `10/10` SBY, `22/22` mutants; `lean` (`52909192716`), `docs` (`52909192831`), `pages` (`52909192771`): all `success`.
- Determinism vs `00a0e96`: `final/def` (`889e574fad0596a2...`), `final/nl` (`8f9623e87963f85e...`), `final/pnl` (`f24749256edcbbaa...`) byte-identical; `63c1079` `final/gds` SHA-256 `4bb2473fe5ff28fcfb269a80e049c7280d5322580c07c5db7d5cd47da52e6b70`.

## Verified CI Evidence on `v4-crown` (`351fafb` — Zero RTL Edits From `63c1079`)
- **`test` (`52980005433`):** `completed/success` — **`203 passed in 11.89s`**, **`cocotb 20/20 PASS`**, **`12/12 (100.0%)` RTL mutants** (`evidence/rtl_mutants.json`), **`sigrok-cli 4/4 PASS`** (`uart`: `54, 54`; `spi`: `A5, 3C`; `i2c`: `Start/Write/Address write: 50`; `onewire_link`: `Reset/0,0,1,1...`, `Presence: false`).
- **`formal` (`52980005490`):** `completed/success` — **`15/15` SBY suites PASS**, **`30/30 (100.0%)` formal/CDC mutants killed** (`evidence/formal_mutants.json`).
- **`lean` (`52980005578`):** `completed/success` — zero `sorry`, **zero custom axioms** (`Lean.ofReduceBool`/`Lean.trustCompiler` absent; `evidence/lean_build.log`).
- **`signoff_sdf` (`52980005467`):** `completed/success` — **`56,575` unique stdcell `IOPATH` arcs / `27,797` cells**, **`0` SDF ERRORs** (`evidence/sdf_signoff.json`; Icarus 12 wire/check skips counted verbatim):
  - `nom_slow_60mhz` (`16,666 ps`): **`PASS`**, `CHIP_ID=0xA6`, `MAGIC=50453300`, `RX_BYTE=0x5A`, `CFG_ERR=0x00`, `EDGE=1260/1260 ps`
  - `nom_typ_60mhz` (`16,666 ps`): **`PASS`**, `EDGE=790/800 ps`
  - `nom_fast_60mhz` (`16,666 ps`): **`PASS`**, `EDGE=510/510 ps`
  - `nom_slow_100mhz` (`10,000 ps`, overspeed neg): **`FAIL` caught** (`CHIP_ID=0xA4`, `CFG_ERR=0x01`)
  - `glitch_sweep_256` (`16,666 ps`, `typ` SDF): **`PASS`**, **`0/256` OD glitches**
  - `crc_unit_yosys_synth_equiv_rc`: `0`; `nl_macro_instances`: `2× 512x16 + 1× 256x16`.
- **`docs` (`52980005479`), `pages` (`52980005410`):** `completed/success`.
- **`gds` (`52980005463`):** `completed/success` — `job=gds` `success`, `job=precheck` `success`, `job=viewer` `success`, `job=gl_test` **`TESTS=20 PASS=20 FAIL=0 SKIP=0`**; `audit_gds.py`: **`PASS`**, `clean_errors: []`, `stripes: {l0: 28, l1: 28, tape: 28}`; `stdcells=28177`, `route_drc=0`, `lvs=0`. **3-run determinism (`00a0e96` == `63c1079` == `351fafb`):** `final/def` `889e574fad0596a2...`, `final/nl` `8f9623e87963f85e...`, `final/pnl` `f24749256edcbbaa...` byte-identical (`final/gds` `7a5676e100d91ceec74b593f9056087c1938af9b6bec5526a63a6477a966ac26`).
- **Annotated freeze tag:** `v4-crown-freeze` → `351fafb8e178eb1e6ab74be09b969159ede5c833`.
