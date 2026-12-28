# Analytical Timing Margin & Digital Shmoo Analysis (`docs/margin.md`)

> **Epistemic notice:** This ASIC is **unfabricated**. All sweeps below were executed in the digital cycle/waveform model (`sw/margin.py`, 775 total points) and are NOT analog voltage/temperature silicon shmoo measurements.

## Closed-Form Boundary Derivations (Pre-Derived Before Sweeping)

1. **UART 8N1 (300 pts):** With TX bit period `T_tx`, RX period `T_rx`, and normalized sample offset `S` inside bit 0, bit `i` (`i = 0..8`, 8 data bits + stop bit) decodes error-free iff `(1 + i) * T_tx <= (S + 1 + i) * T_rx + L_sync < (2 + i) * T_tx`.
2. **SPI Mode 0 (144 pts):** Data launched on SCLK falling edge arrives after the fixed 2-FF input synchronizer latency `L_sync = 2 clk` (when `sync_bypass = 0`) and remains valid across one full bit period `2 * T_half`: `2 <= t_sample < 2 + 2 * T_half`. *(Calibrated constant: `L_sync = 2` clk, directly from the 2-FF register chain in `src/pin_crossbar.v`.)*
3. **I2C Open-Drain (100 pts):** Requires `T_half >= 2` clk and `L_sync <= t_sda_setup <= T_half + L_sync`.
4. **10BASE-T Manchester (231 pts):** IEEE 802.3 encodes `0 -> HL` and `1 -> LH`; sampling the second half-bit at `(1 + S) * (T_rx / T_tx) * T_half` decodes accurately iff `T_half < t_sample < 2 * T_half`.

## Shmoo Plots (Dark Mode, Cyan = PASS, Slate = FAIL, Amber = DIFF)

![UART 8N1 Shmoo](assets/shmoo_uart.svg)
![SPI Mode 0 Shmoo](assets/shmoo_spi.svg)
![I2C Open-Drain Shmoo](assets/shmoo_i2c.svg)
![10BASE-T Manchester Shmoo](assets/shmoo_manchester.svg)

Reproduce cleanly in <1 second:
```bash
python sw/margin.py --assets-dir docs/assets --out evidence/margin_shmoo.json
```
Exact agreement counts are stored in `evidence/margin_shmoo.json`.
