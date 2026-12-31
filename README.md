# Protocol Synthesis Engine (`v3-peak`) — `tt_um_sajitgazula_protocol_emu`

> **Unfabricated ASIC Notice:** This design has **not yet been fabricated**. Every metric, trace, proof, and simulation below comes from Lean 4.16.0 proofs, exhaustive Python verification, cycle-exact modeling, and pre-tapeout EDA workflows — **not** measured silicon. Digital host-software interop (OpenOCD JTAG / Ethernet ARP) validates protocol logic only, not analog electrical PHYs.

**Tiny Tapeout IHP SG13CMOS5L · `8×4` tiles (`1724.16 × 710.64 µm`) · `60 MHz` target · `2.5 KB` Foundry SRAM · `54` Protocols · Lean 4.16.0 Zero-`sorry` Proofs**

- **Protected submitted baseline (`v2-submitted`):** `6fcb0f4` (`main` untouched; CI run `52224965094` `gds`/`gl_test`/`viewer`/`precheck` all `completed/success`)
- **Active release branch:** `v3-peak`
- **Interactive Signal Lab & Offline Studio:** [`web/index.html`](web/index.html) · [`web/studio.html`](web/studio.html) (deployed via `.github/workflows/pages.yaml`)
- **One-command judge replay (`0.01s`):** `make judge-demo` (or `python sw/judge_demo.py`)

---

## Headline Evidence Banner (Exact Local & CI Status)

| Metric | Value | Source |
| --- | --- | --- |
| Local `pytest` suite | **`142 passed`** (`0` failed, `0` skipped; CI `8.30s`) | `python -m pytest -v` / CI `52899547393` |
| `cocotb` RTL simulation (w/ IHP SRAM) | **`17/17 PASS`** (incl. `5,120`-cycle lockstep fuzz) | CI `test` `52899547393` |
| `cocotb` Gate-Level (`gl_test`) | `00a0e96`: **`16/17 PASS`** (fixed uninit `u_sram_l0[0]` test preload; re-run queued) | CI `gds` `52899547350` |
| Lean 4.16.0 proofs | **Exit `0`, zero `sorry`** (`ResetSafety`, `DeadlineCert`, `CrcAlgebra`, `LctBijection`) | [evidence/lean_build.log](evidence/lean_build.log) / CI `52899547346` |
| SymbiYosys 10 suites + 22 RTL/CDC mutants | **`10/10 PASS`, `22/22 (100.0%) KILLED`** | CI `formal` `52899547425` |
| Real-Verilog RTL mutation score | **`12/12 (100.0%) KILLED`** (`R01`–`R12` vs `cocotb`) | CI `test` `52899547393` |
| Golden-model mutation score | **`40/40 (100.0%) KILLED`** (`sw/sim.py`) | [evidence/golden_mutants.json](evidence/golden_mutants.json) |
| Constrained-random lockstep fuzz | **`100,000` cycles OK** (`34,699`/`39,421` insts, `4,475` `uio` toggles) | [evidence/fuzz_100k.json](evidence/fuzz_100k.json) |
| Exhaustive `LCT` encoding proofs | **`8/8 PROVED`** (`nrz`, `usb_ls_nrzi_stuff`, `can_stuff`, `can_alt_stuff`, `hdlc`, `manchester`, `diff_manchester`, `biphase_mark`) | [evidence/lct_proofs.json](evidence/lct_proofs.json) |
| Analytical shmoo sweep | **`775` pts** (`uart` 92.0%, `spi`/`i2c`/`manchester` 100.0%) | [evidence/margin_shmoo.json](evidence/margin_shmoo.json) |
| `sw/pdlcc.py` deadline compiler | **`6/6` `.pdl` compiled, `10/10` rejections (`E101`–`E110`)** | `sw/test_stage2.py` |
| Protocol firmwares (`programs/`) | **`54` `.asm`** (`11` legacy + `39` new + `4` blind random) + **`6` `.pdl`** | `sw/test_protocol_suite.py` |
| **LibreLane 3.1.0 GDS / DRC / LVS** | **`28,177` stdcells, `3` macros, `42.80%` util, `0` Route DRC, `0` Netgen LVS, `0` KLayout SG13CMOS5L DRC (`10/10` `precheck` ✅)** | CI `gds` `52899547350` (`00a0e96`) |
| Drawn-GDS probe auditor | Self-test **`PASS`** (`3/3` negative controls); DEF/PNL + `Metal4` stripe fix queued | [sw/audit_gds.py](sw/audit_gds.py) |
| Web Lab & Offline Studio check | **`PASS`** (`errors: []`, `11,968 B` ZIP, `SHA256SUMS` valid) | `web/lab/check.py` / CI `52899547388` |

---

## What · Why · How · Evidence

- **What:** A dual-lane deterministic **Protocol Synthesis Engine** (`tt_um_sajitgazula_protocol_emu`) uniting 7 commercial silicon patterns — RP2350 PIO, TI PRU-ICSS, Microchip CLC / Silabs PRS 0-cycle Reflex Crossbar, XMOS `TS`/`WAIT_AT`, NXP FlexIO joinable FIFOs & registered OD crossbar, PSoC Smart I/O host-loadable `LCT` + CDR, and FTDI MPSSE + `fx2la` **512 B RLE Tape SRAM** — inside `8×4` IHP SG13CMOS5L (`2.5 KB` foundry SRAM total, single flush-right X-column).
- **Why:** Eliminates soft-CPU jitter and replaces `v2`'s `2,048` IMEM flip-flops with `3` real foundry SRAM macros (`9.83%` raw core area, `13.72%` w/ `12/16 µm` halo) while boosting program depth **8×** (`64 → 512` words/lane) and adding an autonomous `256×16` logic-analyzer/replay tape.
- **How:** Single `60 MHz` clock domain (`16.67 ns`), single-column flush-right `CoreSite`-aligned `Metal4` power-stripe integration via `Project.ExtendPowerStripes` (`TinyTapeout/ttihp-cmos5l-sram-example`, `EXTEND_STRIPES_SRAM_ARRAY_EVERY_OTHER: false`), `PL_TARGET_DENSITY_PCT: 50`, `GPL/DPL_CELL_PADDING: 2`, `PL_RESIZER_HOLD_SLACK_MARGIN: 0.03`, `GRT_ALLOW_CONGESTION: 1`, registered SRAM inputs, shared `LCT` read muxes, 4-entry loop history buffer, and raw+2-FF synchronized open-drain reset clamp.
- **Evidence:** Lean 4.16.0 proofs caught a real **CRC-5/USB residual bug** (`0x0C` → `0x06`) and confirmed **CRC-32** (`0xDEBB20E3`); CI `test` caught `rd_reload_pipe[1]` → `[3]`; mutation testing reached **`40/40`** golden, **`22/22`** formal/CDC, and **`12/12`** real-Verilog RTL kills.

---

## Floorplan (`8×4` IHP SG13CMOS5L, `1724.16 × 710.64 µm`)

```text
y=706.86 ┌──────────────────────────────────────────────────────────┬────────────┬─┐
         │                                                          │ u_sram_l1  │ │
         │                                                          │ 512x16 (N) │ │
         │             Open Stdcell & Routing Highway               ├────────────┤ │
         │              (1471.68 x 703.08 um, 85.6%)                │  92.9 um   │ │
         │                                                          ├────────────┤9│
         │          Direct access to all 43 TT Metal4 pins          │u_sram_tape │.│
         │            (x = 29.76..191.04 um, unobstructed)          │ 256x16 (N) │9│
         │                                                          ├────────────┤u│
         │          Dual Lanes · LCT · Reflex · CRC-32 · SPI        │  88.4 um   │m│
         │                                                          ├────────────┤ │
         │                                                          │ u_sram_l0  │ │
         │                                                          │ 512x16 (FS)│ │
y=3.78   └──────────────────────────────────────────────────────────┴────────────┴─┘
x=2.88                                                           1474.56    1711.36 1721.28
```

- `u_sram_l0`: `RM_IHPSG13_1P_512x16_c2_bm_bist` @ `[1474.56, 11.34]` `FS` (`236.8 × 191.34 µm`)
- `u_sram_tape`: `RM_IHPSG13_1P_256x16_c2_bm_bist` @ `[1474.56, 291.06]` `N` (`236.8 × 118.78 µm`)
- `u_sram_l1`: `RM_IHPSG13_1P_512x16_c2_bm_bist` @ `[1474.56, 502.74]` `N` (`236.8 × 191.34 µm`)

---

## 3-Corner Post-PnR OpenSTA Timing Table (`00a0e96`, `CLOCK_PERIOD = 16.67 ns`)

| Corner | Setup WS / TNS / Vios | Hold WS / TNS / Vios | Reg-to-Reg Fmax (`frequencies.rpt`) | Power (`typ` `metrics.json`) |
| --- | --- | --- | --- | --- |
| `nom_slow_1p08V_125C` *(SRAM `1p08V_125C`)* | **`+0.1796 ns` / `0` / `0`** | **`+0.3225 ns` / `0` / `0`** | **`68.2587 MHz`** *(all-path `60.64 MHz`)* | — |
| `nom_typ_1p20V_25C` *(SRAM `1p20V_25C`)* | **`+5.0970 ns` / `0` / `0`** | **`+0.1378 ns` / `0` / `0`** | **`109.5246 MHz`** *(all-path `86.41 MHz`)* | **`13.255 mW`** |
| `nom_fast_1p32V_m40C` *(SRAM `1p32V_m55C`)* | **`+8.0339 ns` / `0` / `0`** | **`+0.0177 ns` / `0` / `0`** | **`165.3712 MHz`** *(all-path `115.79 MHz`)* | — |

*(Raw metrics verbatim from `runs/wokwi/final/metrics.json` & `57-openroad-stapostpnr/frequencies.rpt` on CI run `52899547350`: die `1,225,260 µm²`, core `1,208,170 µm²`, `28,177` stdcells, `3` macros, `42.801%` util, `1,847,473 µm` wirelength, `208,829` vias, `0` Route DRC, `0/0/0/0/0/0/0` Netgen LVS, `0` critical disconnected pins, `4` OpenROAD `ANT-0001` ratio>200 warnings, `0` KLayout SG13CMOS5L DRC items across 332 rules.)*

---

## Protocol Matrix (`54` `.asm` + `6` `.pdl`, Zero RTL Changes)

- **Legacy Core & Stretch (11):** `uart_tx_rx`, `spi_controller`, `spi_target`, `i2c_controller`, `i2c_target`, `ws2812`, `onewire_ds18b20`, `can_frame`, `usb_ls_tx`, `eth_10baset_tx`, `bus_analyzer`
- **v3 Flagship & Reflex Bridges (6):** `usb_ls_loopback` (`LCT` NRZI + CRC-16/USB), `eth_10baset_rx_fcs` (CRC-32 `0xDEBB20E3` vs 1-bit corrupt negative), `can_reflex_ack`, `fx2la_rle_analyzer` (`256×16` Tape SRAM), `bridge_uart_to_spi`, `bridge_usb_loop_ts`
- **Commercial IC & Bus Library (33):** `uart_8e1`, `spi_mode1..3`, `i2c_100k`, `sk6812_rgbw`, `apa102_dotstar`, `max7219_display`, `jtag_idcode`, `swd_probe`, `ps2_keyboard`, `ir_nec`, `ir_rc5`, `ir_sirc`, `dht22_sensor`, `midi_31250`, `dmx512`, `lin_frame`, `sent_j2716`, `dali_biphase`, `wiegand_26`, `manchester_lct`, `diff_manchester_lct`, `biphase_mark_lct`, `hdlc_crc16`, `sd_spi_cmd`, `arinc_429`, `mil_std_1553`, `i2s_audio`, `pdm_mic`, `smbus_pec`, `microwire_93c46`, `ssi_encoder`
- **Pre-Committed Public-Random Blind Draw (4 — [docs/blind-test.md](docs/blind-test.md)):** `blind_nmea_0183` (PASS loopback), `blind_j1850_vpw` (PASS loopback), `blind_mbus_en13757` (PASS loopback), `blind_spacewire_ds` (PASS smoke)
- **Digital-Only Host SW Interop (2):** OpenOCD `remote_bitbang` JTAG IDCODE `0x10005093`, Ethernet II ARP IEEE 802.3 CRC-32 `0xBCE8D66C`

---

## Reproducible Commands

```bash
python sw/judge_demo.py                                # 0.01s compile -> prove -> sim -> ASCII wave
python -m pytest -v                                    # 142/142 tests
python sw/fuzz_lockstep.py --cycles 100000 --seed 2026 # 100k-cycle dual-lane fuzz
python sw/mutation_test.py                             # 40/40 golden-model mutants
python sw/lct.py                                       # 8/8 exhaustive LCT FSM proofs
python sw/margin.py                                    # 775-point analytical shmoo sweep
python sw/package_web.py && python web/lab/check.py    # Offline Studio ZIP + SHA256SUMS
cd lean && LEAN_NUM_THREADS=1 lake build               # Lean 4.16.0 proofs (zero sorry)
```

## Documentation Index

[Architecture & Floorplan](docs/architecture.md) · [ISA & MMIO Map](docs/isa.md) · [Verification Matrix](docs/verification.md) · [Physical Limits](docs/physical-limits.md) · [Analytical Shmoo Margins](docs/margin.md) · [Blind Test](docs/blind-test.md) · [AI Attribution](docs/ai-attribution.md) · [TT Datasheet](docs/info.md) · [Progress](PROGRESS.md) · [Decisions](DECISIONS.md) · [Evidence Ledger](EVIDENCE_LEDGER.md)
