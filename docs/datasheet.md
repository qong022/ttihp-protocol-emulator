# Datasheet — `tt_um_sajitgazula_protocol_emu` (`v4-crown`)

> **Unfabricated ASIC Notice:** This silicon design has **not yet been fabricated**. All physical, timing, power, and verification figures below come verbatim from frozen `v3-rtl-freeze` (`63c1079`) OpenROAD/OpenSTA/KLayout/Netgen signoff, Lean 4.16.0 proofs, SymbiYosys formal verification, and RTL/gate-level simulation — **not** measured silicon. Digital host-software interop does not validate analog electrical PHYs.

## 1. Key Specifications (IHP SG13CMOS5L, `8×4` Tiny Tapeout)

| Parameter | Value | Source |
| --- | --- | --- |
| Top module | `tt_um_sajitgazula_protocol_emu` | `info.yaml` |
| Process / Tiles | IHP SG13CMOS5L (130 nm, M1–M4) / `8×4` tiles | `src/config.json` |
| Die / Core Area | `1724.16 × 710.64 µm` / `1,208,172.7 µm²` | `v3-signoff-summary.json` |
| Target Clock | `60 MHz` (`16.67 ns` period) | `src/config.json` |
| Standard Cells | `28,177` instances (`36.57%` stdcell, `42.80%` total util) | `v3-signoff-summary.json` |
| Foundry SRAM | `2.5 KB` (`2× RM_IHPSG13_1P_512x16` + `1× RM_IHPSG13_1P_256x16`) | `src/sram_bb.v` |
| Routing | `1,847,473 µm` wirelength, `208,829` vias, **`0` Route DRC** | `v3-signoff-summary.json` |
| Physical Checks | Netgen LVS **`0` errors**, KLayout SG13CMOS5L DRC **`0`**, TT precheck **`10/10`** | `precheck_reports` / `v3-signoff-summary.json` |
| Antenna / Magic | `4` `ANT-0001` ratio warnings; `36` Magic LEF `OBS` overlaps (disclosed) | `v3-signoff-summary.json` |
| Typical Power | `13.255 mW` (activity estimate @ `1.20 V, 25 °C`) | `v3-signoff-summary.json` |
| Chip ID / Magic | `REG_CHIP_ID (0x03) = 0xA6`; `REG_MAGIC0..3 (0x38..0x3B) = "PE3\0"` (`50 45 33 00`) | `src/tt_um_sajitgazula_protocol_emu.v` |
| Host Interface | 4-pin SPI Mode 0 slave (`CS_N`, `SCLK`, `MOSI`, `MISO`), `host_ready` after 8 idle `clk`s | `src/spi_loader.v` |
| Firmware Library | **`100` `.asm` + `6` `.pdl`** (zero RTL edits past `63c1079`) | `programs/` |

## 2. Three-Corner Static Timing (`16.67 ns` = `60 MHz`)

| Corner | Setup WS | Setup Vios | Hold WS | Hold Vios | Est. Fmax |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nom_slow_1p08V_125C` | `+0.1796 ns` | **`0`** | `+0.3225 ns` | **`0`** | `60.64 MHz` (reg-reg `68.26 MHz` on `00a0e96`) |
| `nom_typ_1p20V_25C` | `+5.0970 ns` | **`0`** | `+0.1378 ns` | **`0`** | `86.41 MHz` |
| `nom_fast_1p32V_m40C` | `+8.0339 ns` | **`0`** | `+0.0177 ns` | **`0`** | `115.79 MHz` |

## 3. Pinout & Memory Architecture

| Pin Group | Assignment |
| --- | --- |
| `ui_in[2:0]` | SPI Host Loader: `[0]=CS_N`, `[1]=SCLK`, `[2]=MOSI` |
| `ui_in[7:3]` | `ext_in[4:0]` (`ui_in[5]` = hardware barrier `SYNC_IN`) |
| `uo_out[0]` | SPI Host Loader `MISO` (gated by `host_ready && cs_active`) |
| `uo_out[7:1]` | `[1]=IRQ_N`, `[2]=L0_IRQ`, `[3]=L1_IRQ`, `[4:5]=L0_OUT[1:0]`, `[6:7]=L1_OUT[1:0]` |
| `uio[7:0]` | Crossbar I/O with atomic `PIN_OWNER[15:0]`, `OD_MASK[7:0]`, same-cycle registered `pad_out`/`pad_oe`, raw+2-FF reset clamp |

**SRAM Banks (Single X-Column, Right Edge `x = 1474.56 µm`, Dual-VDD `VDD!+VDDARRAY! -> VPWR`):**
- `u_sram_l0`: `512 × 16` (`1 KB`, `1474.56, 11.34 µm`, `FS`) — Lane 0 instruction memory
- `u_sram_tape`: `256 × 16` (`512 B`, `1474.56, 291.06 µm`, `N`) — Shared RLE capture / replay tape
- `u_sram_l1`: `512 × 16` (`1 KB`, `1474.56, 502.74 µm`, `N`) — Lane 1 instruction memory

## 4. Core Hardware Features

- **Dual Independent Lanes:** 16-bit protocol-first ISA (`0x0`–`0xF`), 1.0 CPI sequential with 3-entry prefetch + 4-entry loop buffer, 16.8 fractional clock divider, digital phase-tracking CDR.
- **Host-Loadable `LCT`:** 16-state × 2-symbol TX & RX lookup tables per lane (`nrz`, `usb_ls_nrzi_stuff`, `can_stuff`, `can_alt_stuff`, `hdlc`, `manchester`, `diff_manchester`, `biphase_mark`).
- **7-Mode 1-Cycle CRC Engine:** CRC-8, CRC-16-CCITT, CRC-15/CAN, CRC-8/MAXIM, CRC-5/USB, CRC-16/USB, IEEE 802.3 CRC-32 (`0xDEBB20E3` residual).
- **0-Cycle Reflex Crossbar + `TS` / `WAIT_AT`:** Autonomous inter-lane triggers (e.g., CRC match -> peer ACK/capture) + 16-bit 60 MHz timestamping.
- **Joinable FIFOs (`FJOIN_TX`/`FJOIN_RX`)** with sticky OVF/UVF flags, atomic `PIN_OWNER`, sticky `CONFIG_ERR`, and `CMD_STROBE` decoupled from `GLOBAL_EN`.

## 5. Electrical & Bring-Up Limits

See [physical-limits.md](physical-limits.md) for 3.3 V external pull-ups (I²C, 1-Wire, USB-LS 1.5 kΩ D- pull-up), 10BASE-T analog coupling requirements, SPI flight-time margin, and the exact post-reset `CS_n` high holdoff contract (`>= 8` `clk` cycles after `rst_sync_n`).
