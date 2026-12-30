# Layered Verification Matrix (`v3-peak`, L1–L6)

> **Unfabricated ASIC Notice:** This chip has **not yet been fabricated**. All passing checks below come from Lean 4.16.0 proofs, exhaustive Python FSM traversal, cycle-exact simulation, and scripted audits — never measured silicon. Items requiring Linux EDA (`iverilog`, `verilator`, `sby`, `klayout`, `netgen`, `sigrok-cli`, LibreLane/OpenSTA) run in GitHub Actions and are explicitly marked `PENDING_CI_RUN` until those jobs return green on this commit.

## Summary Table (L1–L6)

| Layer | Check / Tool | Scope | Status / Result | Evidence / Workflow |
| --- | --- | --- | --- | --- |
| **L1 (Python)** | `python -m pytest -v` | Contracts (`7`), 54-protocol suite (`57`), legacy protocols (`15`), Stage 2 `lct`/`margin`/`pdlcc` (`19`), toolchain (`33`), v3 features (`11`) | **`142 passed in 21.03s`** (`0` failed, `0` skipped) | Local Windows `pytest 8.4.2` / Python `3.14.6` |
| **L1 (Fuzz)** | `sw/fuzz_lockstep.py --cycles 100000 --seed 2026` | Constrained-random dual-lane run (`58`/`58` words, `34,699` / `39,421` insts, `4,475` `uio` bit toggles, `CRC 0x0044 / 0x1021`) | **`PASS`** (`sw/sim.py`); RTL/GL `cocotb` lockstep runs in CI | [evidence/fuzz_100k.json](../evidence/fuzz_100k.json) |
| **L1 (Golden Mutants)** | `sw/mutation_test.py` (`G01`–`G40`) | 40 diverse mutations in isolated temp copies of `sw/sim.py` (CRC-8/16/15/5/32, OD/reset clamp, `PIN_OWNER`, `FJOIN`, `LCT`, `WAIT_AT`, `REFLEX`, `TAPE`, ALU, delay, `JMP9`) | **`40/40 (100.0%) KILLED`** *(prior run `37/40` exposed `G12`, `G16`, `G20` — fixed honestly)* | [evidence/golden_mutants.json](../evidence/golden_mutants.json) |
| **L1 (RTL & GLS)** | `cocotb` + Icarus (`test/test.py`) + `test/rtl_mutation_test.py` | Pin-only SPI tests against pinned IHP behavioral SRAM Verilog (`512x16`, `256x16`), `5,120`-cycle fuzz, 12 real-Verilog RTL mutants | `PENDING_CI_RUN` (`f8575d2` `test` passed prior to `256x16` + RTL mutants) | `.github/workflows/test.yaml`, `gds.yaml` (`gl_test`) |
| **L1 (Independent Decode)** | `sw/sigrok_decode.py` (`sigrok-cli`) | VCD export + protocol decode check | Local `SKIP_NO_SIGROK`; CI Ubuntu runs `sigrok-cli` | `.github/workflows/test.yaml` |
| **L2 (Compiler & Provers)** | `sw/lct.py` | Coupled TX+RX FSM exhaustive traversal (8 encodings) | **`8/8 PROVED`** (`nrz`, `usb_ls_nrzi_stuff`, `can_stuff`, `can_alt_stuff`, `hdlc`, `manchester`, `diff_manchester`, `biphase_mark`) | [evidence/lct_proofs.json](../evidence/lct_proofs.json) |
| **L2 (Shmoo Predictor)** | `sw/margin.py` | Analytical boundary vs digital sweep (`775` pts) | **`uart` 276/300 (92.00%)**, **`spi` 144/144 (100.0%)**, **`i2c` 100/100 (100.0%)**, **`manchester` 231/231 (100.0%)** | [evidence/margin_shmoo.json](../evidence/margin_shmoo.json), [margin.md](margin.md) |
| **L2 (Deadline Compiler)** | `sw/pdlcc.py` | Static WCET `@budget` compiler + numbered rejections | **`6/6` `.pdl` compiled**, **`10/10` rejections `E101`–`E110` verified** | `sw/test_stage2.py` |
| **L2 (Host SW Interop)** | `sw/interop/{openocd_bitbang,eth_arp_responder}.py` | Digital-logic only (no analog PHYs) | JTAG IDCODE **`0x10005093`** match; 46-byte ARP CRC-32 **`0xBCE8D66C` == zlib**, 1-bit corrupt rejected | `sw/interop/` |
| **L3 (SymbiYosys Formal)** | `formal/Makefile` (10 `.sby` suites) | `prove`/`bmc` + reachable `cover` (`top_wrapper`, `chip_isolation`, `chip_mmio`, `core_isa`, `core`, `lct_line`, `reflex_ts`, `fifos`, `hostport`, `crc_equiv`) | `PENDING_CI_RUN` (`verilator -Wall` + OSS CAD Suite) | `.github/workflows/formal.yaml` |
| **L3 (Formal/CDC Mutants)** | `formal/formal_mutants.py` | 22 targeted RTL/CDC mutants (patterns verified 22/22 against `src/*.v`) | `PENDING_CI_RUN` (executed inside `formal.yaml`) | `.github/workflows/formal.yaml` |
| **L4 (Lean 4.16.0 Proofs)** | `lake build` (`lean/ProtocolProofs/`) | `ResetSafety`, `DeadlineCert`, `CrcAlgebra`, `LctBijection` | **`Build completed successfully` (exit `0`, zero `sorry`)** | [evidence/lean_build.log](../evidence/lean_build.log), `.github/workflows/lean.yaml` |
| **L5 (DRC / LVS / GDS Probe)** | Tiny Tapeout `precheck` + `sw/audit_gds.py` | KLayout DRC, Netgen LVS, antenna, drawn-GDS metal/via probe | Self-test **`PASS`** (`swap_sram_pin`, `synthetic_short`, `synthetic_open` all caught); real GDS **`PENDING_CI_RUN`** | [evidence/gds_probe_audit.json](../evidence/gds_probe_audit.json), `.github/workflows/gds.yaml` |
| **L6 (OpenSTA / 3-PVT SDF)** | LibreLane 3.1.0 + `sw/extract_signoff.py` | 3-corner timing (`slow`/`typ`/`fast`), stdcell/FF count, util %, wirelength, vias, slew/fanout | **`PENDING_CI_RUN`** | `.github/workflows/gds.yaml` |
| **Web Lab & Studio** | `sw/package_web.py` + `web/lab/check.py` | Dark-mode Signal Lab + zero-CDN Offline Studio ZIP (`11,968 B`, `SHA256SUMS`) | **`PASS`** (`errors: []`, 0 external URLs in `studio.html`) | `.github/workflows/pages.yaml` |

## Lean 4.16.0 Axiom Audit (Verbatim from `evidence/lean_build.log`)

- `ResetSafety.od_never_drives_high`: **does not depend on any axioms**
- `ResetSafety.combined_pad_safety`: `[propext, Quot.sound]`
- `DeadlineCert.checkBudget_sound`: `[propext]`
- `DeadlineCert.unbounded_step_rejected`: `[propext]`
- `CrcAlgebra.crc32_ieee_residual`: `[propext, Lean.ofReduceBool, Quot.sound]` *(uses `native_decide` — explicitly disclosed)*
- `LctBijection.usb_ls_nrzi_stuff_roundtrip`: `[propext]` *(all 8 round-trip theorems proved by pure `decide`)*

## Mutation Testing Honesty Note

We strictly separate:
- **Golden-model mutants (`40/40 KILLED`):** inject faults into temporary copies of `sw/sim.py` (`sw/mutation_test.py`). During this run, initial score was **`37/40 (92.5%)`**:
  - `G12_crc5_usb_init` survived because residual checks are seed-invariant → fixed by pinning exact USB 1.1 CRC-5 token vectors (`0x000→0x02`, `0x001→0x1D`, `0x105→0x1F`, `0x547→0x17`, `0x7FF→0x08`) in `sw/test_toolchain.py`.
  - `G16_reset_sync_drop` survived because `pad_oe` was already `0` on reset release → fixed by asserting `uio_oe == 0x00` with non-zero `pad_oe = 0x0F` while `rst_n == 1` and `rst_sync2 == 0` in `sw/test_v3_features.py`.
  - `G20_delay_skip` missed its search string due to indentation (`16` spaces vs `12`) → fixed pattern in `sw/mutation_test.py`.
- **Formal RTL/CDC mutants (`22` defined, `PENDING_CI_RUN`):** inject faults directly into `src/*.v` and run SymbiYosys inside `.github/workflows/formal.yaml`.

## Real Bugs Caught Before Tapeout

1. **CRC-32 raw residual (`src/protocol_lane.v`):** `32'h2144DF1C` → **`32'hDEBB20E3`** (caught by `sw/test_v3_features.py` & Lean 4 `CrcAlgebra.crc32_ieee_residual`).
2. **CRC-5/USB raw residual (`src/protocol_lane.v`):** `5'h0C` → **`5'h06`** (caught by Lean 4 `CrcAlgebra.crc5_usb_residual`).
3. **Tape SRAM burst readback (`src/spi_loader.v`):** `rd_reload_pipe[1]` → **`rd_reload_pipe[3]`** (caught by CI `test` run `52256561699` on `71bf910`).
4. **Tight-loop fetch bubble (`src/protocol_lane.v`):** fixed via 3-entry `pbuf` + 4-entry loop history buffer for exact `3H+3L = 6 clk/bit` 10BASE-T.
5. **SG13CMOS5L SRAM `Metal4` PDN (`src/config.json`):** `gds` run `52256561719` failed early; replaced naive `pdngen` config with official `TinyTapeout/ttihp-cmos5l-sram-example` `Project.ExtendPowerStripes` + `src/pdn_cfg.tcl` + `src/sram_bb.v` + pin-clearing macro placement (`x = 273.12 / 1352.16 µm`).
