# Complete Protocol Library (`100` `.asm` + `6` `.pdl`, Zero RTL Edits)

> **Epistemic Honesty:** All `100` `.asm` programs assemble cleanly into `<= 512` SRAM words/lane and execute with `config_err == 0` on `sw/sim.py` (`pytest`). **Not every program is a full analog PHY or bidirectional multi-packet stack.** This table strictly separates:
> - **Tier A (Full End-to-End Loopback / CRC / Slave-FSM Verified):** tested against full peer responders or hardware CRC residuals in `cocotb` (RTL + GLS) and/or `pytest`.
> - **Tier B (Autonomous Reflex Bridges & `Tape-Teach` / Analyzer):** verified dual-lane cross-lane triggers, live hot-swap, or RLE capture.
> - **Tier C (60 MHz Framing / Timing / Command Profiles):** digital logic-level timing/framing demonstrations verified to assemble and run cleanly without faults; external analog PHYs (e.g., 10BASE-T ±2.5 V, USB transceivers, CAN transceivers, RS-485) require off-chip components.

## Tier A — Full End-to-End Verified (`19` rows = `20` `.asm` + `6` `.pdl`)

| Protocol | File(s) | Verification Scope |
| --- | --- | --- |
| Full-Duplex UART 115200 | `uart_tx_rx.asm`, `uart_tx.pdl` | L0 TX → L1 RX loopback, 12B streaming torture, `cocotb` RTL+GLS, `sigrok-cli` (`0x54, 0x54`) |
| SPI Mode 0 Controller | `spi_controller.asm`, `spi_mode0.pdl` | 4.0 MHz full-duplex vs peer slave, `cocotb` RTL+GLS, `sigrok-cli` |
| SPI Mode 0 Target | `spi_target.asm` | Bidirectional slave vs external master, `cocotb` RTL+GLS |
| I²C 400 kHz Controller | `i2c_controller.asm` | START/W/ACK/rSTART/R/NACK/STOP + live SCL clock stretching + NACK recovery, `cocotb` RTL+GLS, `sigrok-cli` |
| I²C Open-Drain Target | `i2c_target.asm` | Slave Write (`0xA0`) & Read (`0xA1`), `cocotb` RTL+GLS |
| WS2812B 800 kHz | `ws2812.asm`, `ws2812_bit.pdl` | Exact 24/48-cycle pulse checks, `cocotb` RTL+GLS |
| CAN 1.000 Mbit/s + CRC-15 | `can_frame.asm`, `can_bit.pdl` | HW CRC-15/CAN + live open-drain ACK, `cocotb` RTL+GLS |
| USB 1.1 LS 1.5 Mbit/s TX | `usb_ls_tx.asm`, `usb_ls_bit.pdl` | NRZI + bit-stuffing + CRC-16/USB + SE0/J EOP, `cocotb` RTL+GLS |
| USB 1.1 LS Loopback | `usb_ls_loopback.asm` | Dual-lane TX+RX via `LCT` unstuff + CRC-16 residual + retry (`pytest`) |
| IEEE 802.3 10BASE-T TX | `eth_10baset_tx.asm`, `eth_10baset.pdl` | Exact 6 clk/bit diff Manchester (`TD+ = !TD-`), `cocotb` RTL+GLS + Lean 4 theorem |
| IEEE 802.3 CRC-32 FCS RX | `eth_10baset_rx_fcs.asm` | Valid residual `0xDEBB20E3` vs 1-bit corrupt rejection, `cocotb` (`v4`) + `pytest` |
| 1-Wire DS18B20 | `onewire_ds18b20.asm` | Reset/presence + R/W + HW CRC-8/MAXIM, `cocotb` RTL+GLS, `sigrok-cli` |
| Bus Analyzer (`TS`) | `bus_analyzer.asm` | 123/260-cycle pulse delta measurement @ 60 MHz, `cocotb` RTL+GLS |
| JTAG IDCODE Scan | `jtag_idcode.asm` | Real IEEE 1149.1 TAP FSM returning `0x1BEEF123`, `cocotb` (`v4`) + OpenOCD stub |
| Complementary PWM Dead-Time | `pwm_deadtime.asm` | Zero `H==1 && L==1` shoot-through + H/L/dead states, `cocotb` (`v4`) + SBY + Lean 4 |
| Modbus RTU (CRC-16) | `modbus_rtu.asm` | CRC-16 checksum generation verified in `sw/test_v4_protocols.py` |
| PMBus PEC / SMBus PEC | `pmbus_pec.asm`, `smbus_pec.asm` | Hardware CRC-8 PEC verified in `pytest` |
| RS-485 DE/RE Turnaround | `rs485_dere.asm` | Direction-enable toggle verified in `sw/test_v4_protocols.py` |
| RMII 100M Early Match | `rmii_100m_hdr_match.asm` | Early `0xA5` IRQ trigger (contrasts vs full CRC-32 FCS) |

## Tier B — Autonomous Reflex Bridges & Tape SRAM (`4` `.asm`)

- `bridge_uart_to_spi.asm` — Lane 0 UART RX → 0-cycle Reflex → Lane 1 SPI TX
- `bridge_usb_loop_ts.asm` — Lane 0 USB-LS TX ↔ Lane 1 RX + `TS` timing verifier
- `can_reflex_ack.asm` — Lane 0 CAN RX CRC-15 match → 0-cycle Reflex → Lane 1 ACK
- `fx2la_rle_analyzer.asm` — 60 MHz RLE edge analyzer into `256×16` `u_sram_tape`

## Pre-Committed Public-Random Blind Trial (`4` `.asm`)

Drawn from `docs/blind_candidates.json` (seed `2026-12-28` + commit hash, zero RTL edits — see [blind-test.md](blind-test.md)):
- `blind_j1850_vpw.asm`, `blind_mbus_en13757.asm`, `blind_nmea_0183.asm`, `blind_spacewire_ds.asm`

## Tier C — 60 MHz Framing, Timing & Real-IC Command Profiles (`72` `.asm`)

- **Serial / Fieldbus / Automotive (19):** `uart_8e1.asm`, `uart_autobaud_ts.asm`, `can_fd_arb.asm`, `lin_frame.asm`, `sent_j2716.asm`, `flexray_static.asm`, `nmea_2000.asm`, `profibus_dp.asm`, `knx_tp.asm`, `dali_biphase.asm`, `midi_31250.asm`, `dmx512.asm`, `rdm_dmx.asm`, `irda_sir.asm`, `iso7816_smartcard.asm`, `sbus_rc.asm`, `crsf_rc.asm`, `mavlink_uart.asm`, `hdlc_crc16.asm`
- **SPI / I²C / Memory / RF / Sensors (20):** `spi_mode1.asm`, `spi_mode2.asm`, `spi_mode3.asm`, `spi_nand_cmd.asm`, `qspi_1bit_hdr.asm`, `i2c_100k.asm`, `i3c_sdr.asm`, `ads1115_i2c.asm`, `lora_sx127x_spi.asm`, `nrf24l01_spi.asm`, `sd_spi_cmd.asm`, `microwire_93c46.asm`, `mipi_rffe.asm`, `spmi_pmic.asm`, `onewire_overdrive.asm`, `unio_11aa.asm`, `swp_nfc.asm`, `ibutton_ds1990.asm`, `dht11_sensor.asm`, `dht22_sensor.asm`
- **Encoders / Debug / Control / Security / IR (15):** `swd_probe.asm`, `ps2_keyboard.asm`, `wiegand_26.asm`, `ir_nec.asm`, `ir_rc5.asm`, `ir_sirc.asm`, `ssi_encoder.asm`, `biss_c.asm`, `endat_22.asm`, `tformat_tamagawa.asm`, `hx711_adc.asm`, `arinc_429.asm`, `mil_std_1553.asm`, `dshot150.asm`, `dshot300.asm`
- **Motor / Display / LED / Audio / Video (13):** `dshot600.asm`, `sk6812_rgbw.asm`, `ws2811_400k.asm`, `apa102_dotstar.asm`, `p9813_rgb.asm`, `max7219_display.asm`, `tm1637_led.asm`, `ht16k33_matrix.asm`, `hub75_row.asm`, `vga_640x480_sync.asm`, `i2s_audio.asm`, `pcm_tdm.asm`, `pdm_mic.asm`
- **Digital Audio & LCT Line Codes (5):** `spdif_aes3.asm`, `aclink_audio.asm`, `manchester_lct.asm`, `diff_manchester_lct.asm`, `biphase_mark_lct.asm`

> *Exact count verification:* `20` (Tier A) + `4` (Tier B) + `4` (Blind) + `72` (Tier C) = **`100` `.asm` files**, plus **`6` `.pdl` files**. See `sw/test_v4_protocols.py` and `sw/test_protocol_suite.py` for automated assertions.
