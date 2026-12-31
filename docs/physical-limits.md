# Physical Limits, External Wiring & Bring-Up Contract (`v3-peak`)

> **Unfabricated ASIC Notice:** This document states theoretical and pre-tapeout constraints for the unfabricated `tt_um_sajitgazula_protocol_emu` chip on Tiny Tapeout IHP SG13CMOS5L. No bench silicon measurements exist yet.

## 1. Electrical & Timing Boundaries

| Parameter | Limit / Contract | Notes |
| --- | --- | --- |
| Target system clock | `60 MHz` (`16.67 ns` period) | Closed across all 3 PVT corners on `00a0e96` (`0` setup / `0` hold vios; `68.26 MHz` slow reg-reg) |
| External clock slew | Sharp 3.3 V rail-to-rail edge on TT `clk` | Slow edges increase jitter and degrade `WAIT_AT`/`TS` `16.67 ns` resolution |
| I/O voltage domain | Tiny Tapeout 3.3 V digital CMOS I/O (muxed) | Internal core logic & SRAM macros run at `1.2 V` (`1.08–1.32 V` PVT corners) |
| Digital-only boundary | **No analog PHYs on-die** | USB-LS, 10BASE-T, CAN, I²C, and 1-Wire require external passive/transceiver networks below |
| Power-down / deselection | **All SRAM & register state lost** | Tiny Tapeout gates power/select; reload IMEM, `LCT`, and config via SPI after every re-enable |

## 2. Mandatory External Pmod / Breadboard Components

Because all `uio[7:0]` / `uo_out[7:0]` / `ui_in[7:0]` pins are plain 3.3 V digital pads:

- **I²C (`100/400 kHz`) & 1-Wire (`DS18B20`):** External **4.7 kΩ pull-up resistors** to 3.3 V on `SDA`/`SCL`/`DQ` (with `OD_MASK` bits set `1` so the chip only drives `0` or Hi-Z).
- **USB 1.1 Low-Speed (`1.5 Mbit/s`):** External **1.5 kΩ pull-up resistor on `D-`** to 3.3 V plus series termination (~22–33 Ω) for host attach signaling. Digital loopback tests do **not** validate USB electrical eye diagrams, Vih/Vil thresholds, or differential crossover slew.
- **10BASE-T Ethernet (`10 Mbit/s`):** External resistive divider / pulse-transformer magnetics network to generate the `±2.5 V` differential Manchester signaling required by IEEE 802.3; bare 3.3 V CMOS pads cannot connect directly to an RJ45 port.
- **CAN (`1 Mbit/s`):** External 3.3 V CAN transceiver (e.g., SN65HVD230 / TJA1051T/3) converting digital `TXD`/`RXD` to differential `CANH`/`CANL` with 120 Ω bus termination.
- **UART / SPI / JTAG / PS/2 / WS2812B:** Direct 3.3 V digital connections (level-shift to 5 V if driving 5 V WS2812B/PS/2 devices).

## 3. SPI Host Flight-Time & `host_ready` Startup Contract

1. **Reset-to-SPI Holdoff:** After `rst_n` rises, `pin_crossbar.v` runs a 2-FF reset synchronizer (`rst_sync_n`). `spi_loader.v` then requires `CS_N` (`ui_in[0]`) held **HIGH for ≥8 `clk` cycles** (`host_ready` = `1`). Any SPI activity before `host_ready == 1` is ignored with zero writes. `sw/rp2350_bringup.py` holds `CS_N` high for `16+` cycles before querying `CHIP_ID` (`0xA6`) and `MAGIC_ID` (`"PE3\0"`).
2. **SPI `SCLK` Round-Trip Budget:** Tiny Tapeout's input/output mux + 2-FF/3-FF `sclk` synchronizer imposes roughly `~10 ns` external pad+mux flight time plus 2–3 internal `60 MHz` cycles (`33–50 ns`) for `rd_data` capture (`rd_reload_pipe[3]` adds 4 cycles = `66.7 ns` settling for burst Tape SRAM reads).
   - **Recommended conservative RP2350 board default:** `SCLK ≤ 1–6 MHz` (well inside the 60 MHz 3-FF synchronizer Nyquist limit of `<10 MHz` and Tape SRAM burst read settle time).
3. **`CS_N` Mid-Frame Abort:** Raising `CS_N` mid-byte clears `bit_cnt`, `byte_idx`, and `rd_reload_pipe` immediately with zero spurious writes or FIFO pops.

## 4. Honest Known Limitations

1. **No analog electrical signoff:** Digital simulations, `sigrok-cli` decoding, OpenOCD JTAG IDCODE scan, and Ethernet ARP frame responder tests validate **protocol logic only**, never analog PHYs, SI/PI, ESD, or EMI.
2. **Experimental SRAM Metal4 power routing:** `Project.ExtendPowerStripes` (`odb_stripes.py`) matches the official `TinyTapeout/ttihp-cmos5l-sram-example` single-layer `Metal4` stripe scheme, which Tiny Tapeout itself explicitly warns has not yet been silicon-proven on `ihp-sg13cmos5l`.
3. **SRAM corner temperature mismatch:** Stdcell fast Liberty is `m40C`, while IHP SRAM fast Liberty is `m55C` (`nom_fast_1p32V_m40C` paired with `*_fast_1p32V_m55C.lib` via wildcard `*_fast_*`).
4. **Magic DRC / `OpenROAD.IRDropReport` waived with explicit evidence:** `RUN_MAGIC_DRC: 0` (standard for IHP SRAM macros on Tiny Tapeout; Magic reports `36` LEF-`OBS` overlaps at `VDD!`/`VDDARRAY!` breaks); `"OpenROAD.IRDropReport": null` (OpenROAD 26Q4 PSM flags those exact same 12 `Metal4` `OBS` bars across 4 array stripes × 3 SRAMs, `0` signal-net hits). Real GDS signoff passed **`0` Route DRC**, **`0/0/0/0/0/0/0` Netgen LVS**, and **`0` KLayout SG13CMOS5L DRC items across all 332 rules** (`10/10` Tiny Tapeout `precheck` ✅).
5. **Remaining OpenROAD antenna ratio warnings (`4`):** `48-openroad-checkantennas-1` on `00a0e96` reported `4` `ANT-0001` ratio > 200 warnings (`_05842_`, `_16177_`, `u_xbar.next_pad_out[2]`, `u_xbar.next_pad_out[5]`) after inserting `178` diodes (`191` antenna cells in `metrics.json`); KLayout SG13CMOS5L precheck DRC remained **`0`** items.
6. **Local EDA gap:** `iverilog`, `verilator`, `yosys`, `sby`, `klayout`, `netgen`, and `sigrok-cli` are not installed on the local Windows host (`~0.98 GiB` free RAM); those checks run in GitHub Actions Linux workflows (`.github/workflows/{test,formal,gds}.yaml`).
