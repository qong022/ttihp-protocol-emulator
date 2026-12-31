# Protocol Synthesis Engine (`v4-crown`) — `tt_um_sajitgazula_protocol_emu`

![IHP SG13CMOS5L 8x4 Die Render (28,177 stdcells, 3 right-edge foundry SRAM macros, 0 Route DRC, 0 LVS, 10/10 precheck)](docs/assets/gds_die_preview.jpg)

> **Unfabricated ASIC Notice:** This design has **not yet been fabricated**. Every physical, timing, power, proof, and simulation metric below comes from frozen `v3-rtl-freeze` (`63c1079`) OpenROAD/OpenSTA/KLayout/Netgen signoff, Lean 4.16.0 proofs, SymbiYosys formal verification, and RTL/gate-level simulation — **not** measured silicon. Digital host-software interop (OpenOCD JTAG / Ethernet ARP) validates protocol logic only, not analog electrical PHYs.

**Tiny Tapeout IHP SG13CMOS5L · `8×4` tiles (`1724.16 × 710.64 µm`) · `60 MHz` 3-Corner Closed · `2.5 KB` Foundry SRAM · `100` `.asm` + `6` `.pdl` Protocols · Zero-Custom-Axiom Lean 4.16.0 Proofs · `Tape-Teach` + `Wave2Lane`**

- **Immutable release history:** `main` / `v2-submitted` (`6fcb0f4`) · `v3-peak` / `v3-rtl-freeze` (`63c1079`, **all 6 CI workflows / 9 jobs GREEN**) · **`v4-crown-freeze` (`351fafb`: ALL 7 CI workflows / 10 jobs GREEN; zero RTL edits from `63c1079`!)**
- **Interactive Signal Lab & Zero-Network Offline Studio:** [`web/index.html`](web/index.html) · [`web/studio.html`](web/studio.html) (`Wave2Lane`, `Tape-Teach` trace, `@budget` checker, clickable SRAM die map)
- **One-command judge replay (`<1s`):** `make judge-demo` (or `python sw/judge_demo.py`)

---

## Why `v4-crown` Stands Out (Verified Public Comparison, `2026-12-31`)

| Capability | `v4-crown` (Ours) | `wirelingo` | `prism` | `Nuntius` | `2AMLogic` |
| --- | --- | --- | --- | --- | --- |
| Process / Clock / Slow Corner | `8×4`, **`60 MHz`** (**`+0.18 ns`**, `0` vios) | `8×4`, `48 MHz` | `8×4`, `60 MHz` *(slow neg local)* | `8×4`, `60 MHz` | `8×4`, `50 MHz` |
| Foundry SRAM Macros | **`2.5 KB`** (`2×512×16 + 1×256×16`) | `3 KB` (`3×256×32`) | `4 KB` (`2×512×32`) | SRAM | — |
| Protocols / Firmwares | **`100` `.asm` + `6` `.pdl`** ([protocols.md](docs/protocols.md)) | `96` | SoC + FSM | Core suite | Multi-core |
| Lean 4 Proofs & Axioms | **Zero `sorry`, ZERO custom axioms** (no `native_decide`!) | `288` theorems | — | — | `167` (zero custom) |
| Formal Proofs (SBY) | **`15/15 PASS` + `30/30 (100.0%)` mutants killed** | `35` tasks | — | SBY | `50` SMT + `27` PDR |
| Blind Capture→Synthesize | **`Tape-Teach`** (RLE SRAM → `.pdl` → `0`-jitter hot-swap) | Pulse-Teach | — | — | — |
| WaveDrom → Firmware | **`Wave2Lane`** (CLI + browser IDE, round-trip verified) | — | Verilog FSM | — | — |
| Real Silicon Signoff | **`0` Route DRC, `0` LVS, `0` KLayout DRC, `10/10` precheck, `3-PVT IOPATH-SDF` + `100 MHz` neg + `0/256` glitches** | 3-PVT SDF | Local build | FPGA/SBY | SDF + equiv |

*(Public competitor figures cite only publicly observed repo facts as of `2026-12-31` and are not modified here.)*

---

## Headline Evidence Banner (Verbatim Verified Status)

| Metric | Value | Source |
| --- | --- | --- |
| Frozen RTL (`src/`) | **Identical byte-for-byte to `v3-rtl-freeze` (`63c1079`)** | `git diff v3-rtl-freeze -- src/` |
| Local / CI `pytest` suite | **`203 passed`** (`11.89s` CI / `19.43s` local; `0` failed, `0` skipped) | CI `test` `52980005433` |
| `cocotb` RTL + `gl_test` | **`20/20` RTL & `20/20` `gl_test` PASS** (`0` fail, `0` skip, live 0-jitter hot-swap + CRC-32 FCS neg + IEEE 1149.1 JTAG/PWM) | CI `test` `52980005433` / `gds` `52980005463` |
| `sigrok-cli 0.7.2` decoder | **`4/4 PASS`** (`uart`: `54, 54`; `spi`: `A5, 3C`; `i2c`: `Start/Write/0x50`; `onewire_link`: `Reset/0,0,1,1...` — note `Presence: false`) | [sw/sigrok_decode.py](sw/sigrok_decode.py) / CI `52980005433` |
| **Lean 4.16.0 proofs** | **Exit `0`, zero `sorry`, ZERO `Lean.ofReduceBool` / `Lean.trustCompiler`** (`ResetSafety`, `DeadlineCert`, `CrcAlgebra`, `LctBijection`, `IsaTiming` all 65,536 words, `GeneratedCerts` 7 certs) | [evidence/lean_build.log](evidence/lean_build.log) / CI `52980005578` |
| **SymbiYosys Formal** | **`15/15 PASS`, `30/30 (100.0%) KILLED`** | [evidence/formal_mutants.json](evidence/formal_mutants.json) / CI `52980005490` |
| **Real-Verilog RTL Mutants** | **`12/12 (100.0%) KILLED`** (`R01`–`R12` vs `cocotb`) | [evidence/rtl_mutants.json](evidence/rtl_mutants.json) / CI `52980005433` |
| **Golden-Model Mutants** | **`40/40 (100.0%) KILLED`** (`sw/sim.py` — **`82/82` total mutants killed!**) | [evidence/golden_mutants.json](evidence/golden_mutants.json) |
| **100k-Cycle Lockstep Fuzz** | **`100,000` cycles OK** (`34,699`/`39,421` insts, `4,475` `uio` toggles) | [evidence/fuzz_100k.json](evidence/fuzz_100k.json) |
| **`Tape-Teach` Blind Synthesis** | Seed `879826646236892377`: `47` RLE words → `PROVED_WCET_OK` → ACK `18==18` cyc, corrupt silent, **`l0_max_jitter = 0` cyc** | [evidence/tape_teach_demo.json](evidence/tape_teach_demo.json) |
| **Exhaustive `LCT` Proofs** | **`8/8 PROVED`** (`nrz`, `usb_ls_nrzi_stuff`, `can_stuff`, `can_alt_stuff`, `hdlc`, `manchester`, `diff_manchester`, `biphase_mark`) | [evidence/lct_proofs.json](evidence/lct_proofs.json) |
| **Analytical Shmoo Sweep** | **`775` pts** (`uart` 92.0%, `spi`/`i2c`/`manchester` 100.0%) | [evidence/margin_shmoo.json](evidence/margin_shmoo.json) |
| **`sw/pdlcc.py` Compiler** | **`6/6` `.pdl` compiled, `10/10` rejections `E101`–`E110`, `--emit-lean` certificates** | `sw/test_stage2.py` |
| **LibreLane 3.1.0 GDS/DRC/LVS** | **`28,177` stdcells, `3` macros, `42.80%` util, `1,847,473 µm` WL, `208,829` vias, `0` Route DRC, `0` Netgen LVS, `0` KLayout DRC, `10/10` `precheck` ✅** | CI `gds` `52909192744` (`63c1079`) |
| **Drawn-GDS Probe Audit** | **`PASS`**, `clean_errors: []`, `28/28/28` `Metal4` stripes/macro, **`3/3` negative controls caught**; **3-run determinism (`00a0e96`==`63c1079`==`351fafb`)** on `def`/`nl`/`pnl` | CI `gds` `52980005463` (`351fafb`) |
| **3-PVT `IOPATH`-SDF & 256-Phase Sweep** | **`0` SDF errs, `56,575` `IOPATH` arcs / `27,797` cells: `slow 1260 ps PASS`, `typ 790–800 ps PASS`, `fast 510 ps PASS`, `100 MHz` neg `FAIL` (`0xA4`, `CFG_ERR=0x01`), `0/256` OD glitches** *(disclosed: Icarus 12 strips wire/check clauses)* | [evidence/sdf_signoff.json](evidence/sdf_signoff.json) / CI `52980005467` |

---

## 3-Corner Post-PnR OpenSTA Timing (`v3-rtl-freeze` `63c1079`, `CLOCK_PERIOD = 16.67 ns`)

| Corner | Setup WS / Vios | Hold WS / Vios | Est. Fmax *(reg-reg on identical `00a0e96` DEF)* | Power (`typ`) |
| --- | --- | --- | --- | --- |
| `nom_slow_1p08V_125C` | **`+0.1796 ns` / `0`** | **`+0.3225 ns` / `0`** | **`60.64 MHz`** *(`68.2587 MHz`)* | — |
| `nom_typ_1p20V_25C` | **`+5.0970 ns` / `0`** | **`+0.1378 ns` / `0`** | **`86.41 MHz`** *(`109.5246 MHz`)* | **`13.255 mW`** |
| `nom_fast_1p32V_m40C` | **`+8.0339 ns` / `0`** | **`+0.0177 ns` / `0`** | **`115.79 MHz`** *(`165.3712 MHz`)* | — |

*(Determinism: `final/def` `889e574fad0596a2...`, `final/nl` `8f9623e87963f85e...`, and `final/pnl` `f24749256edcbbaa...` are byte-identical between `00a0e96` and `63c1079`. Disclosed warnings: `4` OpenROAD `ANT-0001` ratio>200 warnings and `36` Magic LEF `OBS` overlaps; KLayout SG13CMOS5L DRC = **`0`** across 332 rules.)*

---

## Architecture Highlights (7 Proven Silicon Patterns, One Clean Die)

- **RP2350 PIO + TI PRU-ICSS:** Dual deterministic lanes (`512×16` SRAM IMEM/lane), 1.0 CPI sequential w/ 3-entry prefetch + 4-entry loop buffer, 16.8 fractional divider, zero jitter.
- **PSoC Smart I/O `LCT` + CDR:** Host-loadable 16-state × 2-symbol TX/RX line-coding lookup table (`8/8` exhaustively proved) + bounded digital phase-tracking CDR.
- **Microchip CLC / Silabs PRS Reflex Crossbar:** 0-cycle autonomous cross-lane triggers (e.g., CAN CRC-15 match → peer ACK / Tape capture).
- **XMOS xCORE `TS` + `WAIT_AT`:** 16-bit 60 MHz edge timestamping & modular-wraparound scheduled pin wait (proved across all 65,536 timer phases in SBY `pdl_bounds`).
- **NXP FlexIO + Safety:** Joinable FIFOs (`FJOIN_TX`/`FJOIN_RX`), 7-mode 1-cycle CRC (incl. IEEE 802.3 CRC-32), atomic `PIN_OWNER`, same-cycle registered `pad_out`/`pad_oe`, raw+2-FF open-drain reset clamp.
- **FTDI MPSSE + `fx2la` Tape SRAM:** Hardened SPI slave loader (`CHIP_ID = 0xA6`, `"PE3\0"`, `host_ready`, `CMD_STROBE` decoupled from `GLOBAL_EN`) + shared `256×16` RLE Capture/Replay SRAM (`u_sram_tape`).

## New in `v4-crown` (Zero RTL Edits!)

1. **`Tape-Teach` (`sw/tape_teach.py`):** Captures unknown pulse-width frame into `u_sram_tape` RLE SRAM → blindly infers timing & bits → synthesizes `.pdl` responder → live single-lane hot-swaps Lane 1 while Lane 0 runs with **`0` cycles jitter**.
2. **`Wave2Lane` (`sw/wave2lane.py`):** WaveDrom JSON → glitch-free `v3-peak` `.asm` with exact slot-by-slot round-trip verification (+ live browser compiler in `web/studio.html`).
3. **`54 → 100` Protocols ([docs/protocols.md](docs/protocols.md)):** Honestly tiered across full loopback/CRC (`Tier A`), Reflex bridges (`Tier B`), public-random blind draw (`4`), and 60 MHz framing/timing profiles (`Tier C`).
4. **Zero-Custom-Axiom Lean 4.16.0 (`lean/ProtocolProofs/`):** Eliminated all `native_decide` (`Lean.ofReduceBool`) from `CrcAlgebra.lean`; added `IsaTiming.lean` (ALL `65,536` 16-bit words constant-time + `10BASE-T` diff opposition/mid-bit + `PWM` dead-time `∀ t : Nat`) & `GeneratedCerts.lean` (`pdlcc --emit-lean`).
5. **Formal `10 → 15` SBY / `22 → 30` Mutants + `20` `cocotb` Tests + `signoff_sdf.yaml`:** Added `pwm_deadtime`, `tape_sram`, `pdl_bounds`, `reset_glitch`, `owner_atomic`; fixed genuine 1-clock Capture-DR→Shift-DR omission in `programs/jtag_idcode.asm`; added fast 3-PVT SDF + `100 MHz` overspeed negative + `256`-phase reset glitch sweep workflow.

---

## Reproducible Commands

```bash
python sw/judge_demo.py                                # <1s compile -> LCT -> Tape-Teach -> Wave2Lane -> wave
python -m pytest -v                                    # Full Python suite (incl. 100 protocols & contracts)
python -m sw.tape_teach                                # Blind RLE capture -> .pdl -> 0-jitter hot-swap
python -m sw.wave2lane examples/wavedrom/spi_mode0_burst.json --verify
python sw/fuzz_lockstep.py --cycles 100000 --seed 2026 # 100k-cycle dual-lane lockstep fuzz
python sw/mutation_test.py                             # 40/40 golden-model mutants
python sw/package_web.py && python web/lab/check.py    # Zero-CDN Offline Studio ZIP + SHA256SUMS
cd lean && LEAN_NUM_THREADS=1 lake build               # Lean 4.16.0 proofs (0 sorry, 0 custom axioms)
```

## Documentation Index

[1-Page Datasheet](docs/datasheet.md) · [All 100 Protocols](docs/protocols.md) · [Architecture & Floorplan](docs/architecture.md) · [ISA & MMIO Map](docs/isa.md) · [Verification Matrix](docs/verification.md) · [Physical Limits](docs/physical-limits.md) · [Shmoo Margins](docs/margin.md) · [Blind Test](docs/blind-test.md) · [AI Attribution](docs/ai-attribution.md) · [TT Info](docs/info.md) · [Progress](PROGRESS.md) · [Decisions](DECISIONS.md) · [Evidence Ledger](EVIDENCE_LEDGER.md)
