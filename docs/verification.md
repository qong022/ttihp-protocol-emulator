# Layered Verification Matrix (`v4-crown`, L1–L6)

> **Unfabricated ASIC Notice:** This chip has **not yet been fabricated**. All passing checks below come from Lean 4.16.0 proofs, SymbiYosys formal verification, exhaustive Python FSM traversal, cycle-exact simulation, and frozen `v3-rtl-freeze` (`63c1079`) pre-tapeout EDA signoff — never measured silicon. Brand-new `v4-crown` CI jobs are explicitly labeled `PENDING_CI_RUN` until their remote logs return green.

## Summary Table (L1–L6)

| Layer | Check / Tool | Scope | Status / Result | Evidence / Workflow |
| --- | --- | --- | --- | --- |
| **L1 (Python)** | `python -m pytest -v` | Contracts (`7`), `100`-protocol suite, legacy protocols, `lct`/`margin`/`pdlcc`, `Tape-Teach`, `Wave2Lane`, toolchain, v3 features | **`203 passed`** (`11.89s` CI / `19.43s` local; `0` failed, `0` skipped) | CI `test` `52980005433` |
| **L1 (Fuzz)** | `sw/fuzz_lockstep.py --cycles 100000 --seed 2026` | Constrained-random dual-lane run (`34,699`/`39,421` insts, `4,475` `uio` toggles) | **`PASS`** (`sw/sim.py`) | [evidence/fuzz_100k.json](../evidence/fuzz_100k.json) |
| **L1 (Golden Mutants)** | `sw/mutation_test.py` (`G01`–`G40`) | 40 diverse mutations in isolated temp copies of `sw/sim.py` | **`40/40 (100.0%) KILLED`** | [evidence/golden_mutants.json](../evidence/golden_mutants.json) |
| **L1 (RTL & GLS)** | `cocotb` + Icarus (`test/test.py`) + `test/rtl_mutation_test.py` | `v4`: `20` pin-only SPI tests (incl. live 0-jitter hot-swap, CRC-32 FCS neg, IEEE 1149.1 JTAG/PWM) + `12` real-Verilog RTL mutants | **`20/20` RTL PASS**, **`20/20` `gl_test` PASS**, **`12/12 (100.0%)` RTL mutants** | [rtl_mutants.json](../evidence/rtl_mutants.json) / CI `52980005433` & `52980005463` |
| **L1 (Independent Decode)** | `sw/sigrok_decode.py` (`sigrok-cli 0.7.2`) | 4 protocols (`uart`, `spi`, `i2c`, `onewire_link`) exact-rate CSV | **`4/4 PASS`** (`uart`: `54, 54`; `spi`: `A5, 3C`; `i2c`: `Start/Write/0x50`; `onewire_link`: `Reset/0,0,1,1...`, `Presence: false`) | CI `test` `52980005433` |
| **L2 (Compiler & Provers)** | `sw/lct.py`, `sw/margin.py`, `sw/pdlcc.py` | `8/8` `LCT` proofs; `775`-pt shmoo; `6/6` `.pdl` + `10/10` rejections `E101`–`E110` + `--emit-lean` | **`PASS`** | [lct_proofs.json](../evidence/lct_proofs.json), [margin_shmoo.json](../evidence/margin_shmoo.json) |
| **L2 (`Tape-Teach` / `Wave2Lane`)** | `sw/tape_teach.py`, `sw/wave2lane.py` | 5 random 64-bit blind captures + 0-jitter hot-swap; 3 WaveDrom examples round-trip verified | **`9/9 PASS`** | [tape_teach_demo.json](../evidence/tape_teach_demo.json), `sw/test_v4_tools.py` |
| **L2 (Host SW Interop)** | `sw/interop/{openocd_bitbang,eth_arp_responder}.py` | Digital-logic only (no analog PHYs) | JTAG **`0x10005093`**; ARP CRC-32 **`0xBCE8D66C` == zlib** | `sw/interop/` |
| **L3 (SymbiYosys Formal)** | `formal/Makefile` (`15` `.sby` suites) | All 10 `v3` suites + `pwm_deadtime`, `tape_sram`, `pdl_bounds`, `reset_glitch`, `owner_atomic` | **`15/15 PASS`** | CI `formal` `52980005490` |
| **L3 (Formal/CDC Mutants)** | `formal/formal_mutants.py` (`30` mutants) | `M01`–`M30` injected directly into `src/*.v` | **`30/30 (100.0%) KILLED`** | [formal_mutants.json](../evidence/formal_mutants.json) / CI `52980005490` |
| **L4 (Lean 4.16.0 Proofs)** | `LEAN_NUM_THREADS=1 lake build` (`lean/ProtocolProofs/`) | `ResetSafety`, `DeadlineCert`, `CrcAlgebra` (pure `decide`!), `LctBijection`, `IsaTiming` (all 65,536 words + 10BASE-T + PWM), `GeneratedCerts` | **Exit `0`, zero `sorry`, ZERO custom axioms** | [evidence/lean_build.log](../evidence/lean_build.log) / CI `52980005578` |
| **L5 (DRC / LVS / GDS Probe)** | TT `precheck` + Netgen + `sw/audit_gds.py` | `63c1079` identical DEF (`889e574fad0596a2...`): `0` Route DRC, `0/0/0/0/0/0/0` LVS, `0` KLayout DRC, **`10/10` precheck**, **`PASS` (`28/28/28` stripes, `3/3` neg controls)** | **`PASS` (`63c1079`, RTL frozen!)** | CI `gds` `52909192744` |
| **L6 (OpenSTA / 3-PVT `IOPATH`-SDF)** | LibreLane 3.1.0 + `signoff_sdf.yaml` (`sw/prep_icarus_sdf.py`) | 3-corner OpenSTA **`0` setup/`0` hold @ `60 MHz`**, `13.255 mW` typ; `56,575` `IOPATH` arcs (`27,797` cells, `0` SDF errs): `slow 1260 ps`, `typ 790–800 ps`, `fast 510 ps`, `100 MHz` neg **`FAIL` (`0xA4`, `CFG_ERR=0x01`)**, **`0/256` OD glitches**, `crc_unit` Yosys synth-equiv `rc=0` | **`PASS` *(disclosed: Icarus 12 skips wire/check clauses)*** | [sdf_signoff.json](../evidence/sdf_signoff.json) / CI `52980005467` |
| **Web Lab & Studio** | `sw/package_web.py` + `web/lab/check.py` | Dark-mode Signal Lab + zero-CDN Offline Studio (`Wave2Lane`, `Tape-Teach`, `@budget` checker, `16,675 B` ZIP, `SHA256SUMS` valid) | **`PASS`** (`errors: []`, `0` external URLs in `studio.html`) | `.github/workflows/pages.yaml` |

## Lean 4.16.0 Zero-Custom-Axiom Audit (`evidence/lean_build.log`)

- **ZERO `sorry`**, **ZERO `Lean.ofReduceBool` (`native_decide` completely eliminated!)**, **ZERO `Lean.trustCompiler`**!
- `ResetSafety.od_never_drives_high`: **does not depend on any axioms**
- Remaining theorems (`CrcAlgebra`, `LctBijection`, `DeadlineCert`, `IsaTiming`, `GeneratedCerts`): standard Lean kernel axioms `[propext]` / `[propext, Quot.sound]` only.

## Real Bugs Caught Before Tapeout (Cumulative `v3` + `v4`)

1. **CRC-32 raw residual (`src/protocol_lane.v`):** `32'h2144DF1C` → **`32'hDEBB20E3`** (caught by `pytest` & Lean 4).
2. **CRC-5/USB raw residual (`src/protocol_lane.v`):** `5'h0C` → **`5'h06`** (caught by Lean 4 `CrcAlgebra.crc5_usb_residual`).
3. **Tape SRAM burst readback (`src/spi_loader.v`):** `rd_reload_pipe[1]` → **`rd_reload_pipe[3]`** (caught by CI `test` `52256561699`).
4. **Loop-buffer bubble (`src/protocol_lane.v`):** 3-entry `pbuf` + 4-entry loop buffer fixed `3H+3L = 6 clk/bit` 10BASE-T.
5. **Uninit `u_sram_l0[0]` test preload (`test/test.py`):** fixed `16/17` → **`17/17` `gl_test` PASS** on `63c1079`.
6. **JTAG Capture-DR → Shift-DR omission (`programs/jtag_idcode.asm`, caught in `v4-crown`):** firmware was missing 1 `TMS=0` clock before Shift-DR; fixing that 1 firmware clock (zero RTL edits!) aligns `jtag_idcode.asm` with a real IEEE 1149.1 TAP FSM returning exact `0x1BEEF123`.
7. **SG13CMOS5L SRAM `Metal4` PDN & floorplan (`src/config.json`):** `Project.ExtendPowerStripes` + flush-right `x=1474.56 µm` + `PL_RESIZER_HOLD_SLACK_MARGIN: 0.03` + `OpenROAD.IRDropReport: null` (`D019`) closed `0` Route DRC, `0` LVS, `0` setup/hold across all 3 corners, and `10/10` precheck.
