# Architecture — Protocol Synthesis Engine (`v3-peak`)

> **Unfabricated ASIC Notice:** This design has **not yet been fabricated**. All architectural parameters, area budgets, proof results, and simulations come from RTL source, pinned PDK LEF/Liberty files, formal/Lean proofs, and digital simulation — **not** measured silicon.

## 1. Design Thesis: Unifying 7 Proven Silicon Patterns

`tt_um_sajitgazula_protocol_emu` (`v3-peak`) is a **60 MHz dual-lane deterministic protocol synthesis engine with 2.5 KB of foundry SRAM**, targeting Tiny Tapeout IHP SG13CMOS5L (`8×4` tiles, `1724.16 × 710.64 µm`, core `1718.40 × 703.08 µm` = `1,208,172.7 µm²`, `186` `CoreSite` rows × `3.78 µm`).

Rather than placing a general-purpose soft CPU inside the tile budget, `v3-peak` unifies 7 commercial silicon patterns in one compact, jitter-free datapath:

| # | Commercial Pattern | `v3-peak` Realization | RTL Module |
| --- | --- | --- | --- |
| 1 | RP2040 / RP2350 PIO | Dual independent 16-bit lanes, inline 3-bit delay, 16.8 fractional `clkdiv` | `src/protocol_lane.v` |
| 2 | TI PRU-ICSS | Single-cycle deterministic pin-to-register execution, 0-bubble tight loops via 4-entry loop history buffer | `src/protocol_lane.v` |
| 3 | Microchip CLC / Silabs PRS | **0-cycle Inter-Lane Reflex Crossbar** selecting over registered event sources (loop-free) | `src/reflex_crossbar.v` |
| 4 | XMOS xCORE | 16-bit 60 MHz free-running `sys_timer`, edge timestamp capture (`TS`), scheduled waits (`WAIT_AT`) | `src/protocol_lane.v`, top |
| 5 | NXP FlexIO | Decoupled TX/RX shifters, joinable `FJOIN` FIFO pairs (`8+8` / `16 TX` / `16 RX`), registered open-drain crossbar + atomic `PIN_OWNER` | `src/fifo.v`, `src/pin_crossbar.v` |
| 6 | PSoC Smart I/O | Host-loadable **16-state × 2-symbol TX/RX Line-Coding Lookup Table (`LCT`)** + bounded digital CDR | `src/lct_unit.v`, `src/protocol_lane.v` |
| 7 | FTDI MPSSE + FX2LP (`fx2la`) | Hardened SPI host command/FIFO streamer (`CS_n` abort, ≥8-clk `host_ready`) + **2 KB shared RLE Capture/Replay Tape SRAM** | `src/spi_loader.v`, `src/sram_subsystem.v` |

## 2. Foundry SRAM Macro Subsystem & `8×4` Floorplan

To eliminate the `2,048` instruction-memory flip-flops used in `v2-submitted` (`6fcb0f4`) while expanding program depth **8×** (64 → 512 words/lane) and adding an autonomous 2 KB logic-analyzer/replay tape, `v3-peak` instantiates **3 hard macros** from `ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram` (symlinked to `../../ihp-sg13g2/libs.ref/sg13g2_sram` in `IHP-Open-PDK@e73adb4045731ddec21634146d536380057f6a26`):

| Instance | Macro | Size (µm) | Raw Area (µm²) | Location (µm) | Orient | Purpose |
| --- | --- | --- | --- | --- | --- | --- |
| `u_sram_l0` | `RM_IHPSG13_1P_512x16_c2_bm_bist` | `236.8 × 191.34` | `45,309.3` | `[1474.56, 11.34]` | `FS` | Lane 0 IMEM (`512 × 16`) |
| `u_sram_tape` | `RM_IHPSG13_1P_256x16_c2_bm_bist` | `236.8 × 118.78` | `28,127.1` | `[1474.56, 291.06]` | `N` | Shared RLE Capture / Replay (`256 × 16`, `512 B`) |
| `u_sram_l1` | `RM_IHPSG13_1P_512x16_c2_bm_bist` | `236.8 × 191.34` | `45,309.3` | `[1474.56, 502.74]` | `N` | Lane 1 IMEM (`512 × 16`) |

- **Total raw SRAM area:** `118,745.7 µm²` (**`9.83%`** of core area `1,208,172.7 µm²`).
- **With `12/16 µm` macro halo:** `157,108.8 µm²` (`13.00%` approx. single-edge haloed envelope).
- **Single flush-right X-column routing architecture (`D018`/`D019`):** Stacking all 3 macros flush-right at `x = 1474.56 µm` (`2.88 + 3066 × 0.48` exact `CoreSite`; right edge `1711.36 <= 1721.28`, `9.92 µm < 12 µm` halo → zero placeable strip behind SRAMs) eliminated all 34 horizontal `Metal4` crossing nets seen at `x = 1352.16`, leaving `1,471.68 µm` (`85.6%` of core width) completely open directly facing all 43 TT `Metal4` pins (`x = 29.76..191.04 µm`), and preserving `88.38 µm` (`l0→tape`) and `92.90 µm` (`tape→l1`) vertical escape channels.
- **LibreLane 3.1.0 routability knobs:** `PL_TARGET_DENSITY_PCT: 50`, `GPL_CELL_PADDING: 2`, `DPL_CELL_PADDING: 2`, `PL_RESIZER_HOLD_SLACK_MARGIN: 0.03`, `FP_MACRO_HORIZONTAL_HALO: 12`, `FP_MACRO_VERTICAL_HALO: 16`, `GRT_MACRO_EXTENSION: 2`, `GRT_ADJUSTMENT: 0.05`, `GRT_ALLOW_CONGESTION: 1`, `DRT_OPT_ITERS: 32`, `EXTEND_STRIPES_SRAM_ARRAY_EVERY_OTHER: false`, `"OpenROAD.IRDropReport": null`.
- **Metal stack & pin clearance:** All 3 SRAM LEFs use strictly `Metal1–Metal4`, matching SG13CMOS5L's user routing layers (`TopMetal1` is reserved for chip-level power).
- **Mux congestion reduction:** `src/lct_unit.v` shares a single 32:1×8 read mux per LUT bank via `host_rd_mode = !lane_en` (50% fewer readback muxes); `src/tt_um_sajitgazula_protocol_emu.v` splits the flat 100-line readback mux into localized 8-bit page sub-muxes feeding a 6:1 page select.
- **Exact `Metal4` PDN stripe alignment:**
  - `tt_block_8x4_pgvdd.def` `CoreSite` origin is `(2.88, 3.78)` with `0.48 µm` X pitch and `3.78 µm` row height.
  - All 3 macros share identical `VDD!`, `VDDARRAY!`, and `VSS!` `Metal4` vertical column pitch (`11.24 µm`, `VSS!` `5.62 µm` right of `VDD!`).
  - `FP_PDN_VPITCH = 44.96` (`4 × 11.24`), `FP_PDN_VWIDTH = 2.1`, `FP_PDN_VSPACING = 3.52`, `FP_PDN_VOFFSET = 6.15`.
  - `Project.ExtendPowerStripes` (`librelane_plugin_sram_pdn.py` + `odb_stripes.py` + `src/pdn_cfg.tcl`, adapted from `TinyTapeout/ttihp-cmos5l-sram-example`, Apache-2.0) extends full-height `Metal4` stripes across all 3 stacked macros' `VDD!`, `VDDARRAY!`, and `VSS!` columns.
- **Macro isolation & tie-offs:**
  - All SRAM macro control/address/data inputs are **registered** in `src/sram_subsystem.v` (zero raw pads touch macro pins).
  - `A_DLY = 1'b1` (mandatory — enforced by `$stop` in IHP behavioral model), `A_BM = 16'hFFFF`, all `A_BIST_*` pins tied to `0`.
  - Host IMEM writes while `lane_run == 1` are blocked and latch sticky `CONFIG_ERR[0]` (Lane 0) or `CONFIG_ERR[1]` (Lane 1).
- **Corner pairing note:** Stdcell fast corner in `ihp-sg13cmos5l` is `nom_fast_1p32V_m40C`, while SRAM fast Liberty file is `*_fast_1p32V_m55C.lib`; `src/config.json` maps it via wildcard `*_fast_*` (`*_slow_*` = `1p08V_125C`, `*_typ_*` = `1p20V_25C`).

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

## 3. 60 MHz Fetch Pipeline & 4-Entry Loop History Buffer

Target clock is **`60 MHz` (`CLOCK_PERIOD: 16.67 ns`)** — exact integer bit counts for key protocols:
- **10BASE-T Ethernet (10 Mbit/s Manchester):** `6` clk/bit (`3`H + `3`L)
- **USB 1.1 Low-Speed (1.5 Mbit/s):** `40` clk/bit
- **CAN (1 Mbit/s):** `60` clk/bit
- **UART (115200 baud):** fractional `div_int = 65`, `div_frac = 27`

Because `RM_IHPSG13_1P_256x16` slow-corner `A_DOUT` `cell_rise` is `4.9940–5.3030 ns` (and `512x16`/`1024x16` timing awaits CI OpenSTA), `src/protocol_lane.v` breaks the SRAM-to-execute critical path with:
1. **Registered `IR` + 3-entry prefetch queue (`pbuf0..2`)** fed by registered SRAM requests in `sram_subsystem.v`.
2. **4-entry zero-overhead loop history buffer (`h_pc0..3`, `h_ir0..3`, `h_valid[3:0]`):** caches the last 4 executed instructions (always coherent because host IMEM writes are blocked while `lane_en == 1` and `h_valid` flushes on `!lane_en`/`soft_rst`). Tight 1–5 instruction loops (like 10BASE-T `3H+3L`) execute with **0 fetch bubbles**.
3. Cold taken `JMP`/`JMP9` (target not in history buffer) and lane start (`0 → 1`) incur a deterministic **2-cycle fetch bubble** (zero jitter).

## 4. Clock, Reset & Pad Safety Architecture

- **Single clock domain:** `clk` (60 MHz target). All external SPI (`ui_in[2:0]`) and bus/ext inputs (`uio_in[7:0]`, `ui_in[7:3]`) pass through 2-FF synchronizers (`sclk` uses 3-FF edge detect). `ena` is ignored per the Tiny Tapeout mux contract.
- **Open-drain reset clamp (`src/pin_crossbar.v`):** Both `uio_out` and `uio_oe` come from same-cycle registers (`pad_out`, `pad_oe`), async-reset to `8'h00`, and `uio_oe` is clamped by **both** raw `rst_n` and 2-FF synchronized `rst_sync2`:
  ```verilog
  assign uio_oe = pad_oe & {8{rst_n & rst_sync2}};
  ```
  Whenever `od_mask[i] == 1`, `next_pad_out[i]` is forced `1'b0`, guaranteeing `!(uio_oe[i] && uio_out[i])` across every state and reset edge (machine-checked in Lean 4 `ResetSafety.lean`).
- **Registered inter-lane sync:** `peer_sync_pulse` is registered in `protocol_lane.v` (fixing v2's combinational pulse path).
- **Atomic `PIN_OWNER[15:0]`:** 2 bits per `uio[i]` (`00`=free, `01`=Lane 0, `10`=Lane 1, `11`=Tape/Host). Default reset `16'hAA55` (`uio[3:0]`=Lane 0, `uio[7:4]`=Lane 1). Drives violating ownership are masked off and latch `CONFIG_ERR[4]`.

## 5. Post-Layout & Physical Metrics Status (`00a0e96`, CI `52899547350`)

Verified from `runs/wokwi/final/metrics.json` & `precheck_reports`: `28,177` stdcells, `3` macros, `42.801%` utilization (`36.5664%` stdcell), `1,847,473 µm` wirelength, `208,829` vias, **`0` Route DRC**, **`0/0/0/0/0/0/0` Netgen LVS**, **`0` KLayout SG13CMOS5L DRC items (332 rules)**, **`10/10` Tiny Tapeout `precheck` ✅**, **`13.255 mW` typ power**, and **`0` setup / `0` hold violations across all 3 PVT corners @ 60 MHz** (`reg-reg` Fmax: `68.2587 MHz` slow / `109.5246 MHz` typ / `165.3712 MHz` fast). See [EVIDENCE_LEDGER.md](../EVIDENCE_LEDGER.md) and [docs/verification.md](verification.md).
