<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

**Dual-Lane Deterministic Protocol Emulator (Master Peak v2)** (`tt_um_sajitgazula_protocol_emu`) is a cycle-exact programmable protocol ASIC targeting **IHP 130nm (`sg13cmos5l`)** on **8×4 tiles** at **60 MHz**.

Two completely independent protocol execution lanes run a fixed-width **16-bit protocol-first ISA (14 opcodes + 3-bit inline delay field)**:

- **Per-lane execution core:** `64 × 16-bit` instruction memory (`IMEM_DEPTH` parameterized, default 64), 16.8 fixed-point fractional clock divider, 8-bit `OSR`/`ISR` shifters (LSB/MSB-first), scratch/loop counters `X`/`Y`, and `8 × 8-bit` TX/RX FIFOs.
- **6-mode 1-cycle hardware CRC engine (`crc_unit.v`):** CRC-8, CRC-16-CCITT, CRC-15/CAN, CRC-8/MAXIM (1-Wire), **CRC-5/USB**, and **CRC-16/USB**.
- **1-cycle line-coding & bit-stuffing assist (`LCODE`):** Hardware NRZI TX/RX, automatic USB bit-stuffing/unstuffing (6 consecutive `1`s), and differential Manchester TX/RX (IEEE 802.3 & G.E. Thomas) — enabling **1.5 Mbit/s Low-Speed USB** and **10.0 Mbit/s 10BASE-T Ethernet** with zero jitter.
- **Hardware edge-timestamping (`TS`):** Shared 16-bit 60 MHz `sys_timer` (16.67 ns resolution, readable via SPI `0x09`–`0x0A`) with 1-cycle capture and delta subtraction for bus-analyzer and trigger workflows.
- **Shared pin crossbar (`pin_crossbar.v`):** Remaps `L0[3:0]` / `L1[3:0]` onto `uio[7:0]` with per-pin hardware open-drain masking (`OD_MASK`), 2-FF input synchronizers, optional sync bypass, and internal loopback channels.
- **Host SPI Mode 0 loader (`spi_loader.v`):** 2-FF synchronized 4-pin interface for burst IMEM uploads, configuration, status, and peek-then-pop FIFO streaming.

See `docs/isa.md` for full bitfields and register map, and `docs/verification.md` for lockstep fuzzing and mutation-testing results.

## How to test

1. **Reset:** Hold `rst_n = 0` for ≥ 10 cycles of the 60 MHz clock with `ui_in[0]` (`SPI_CS_N`) high.
2. **Verify link:** Read `CHIP_ID` (`0x03`) → `0xA5`, and `IRQ_STATUS[7:6]` (`0x02`) → `2'b10` (v2). Confirm `SYS_TIMER` (`0x09`–`0x0A`) increments.
3. **Load & run:** Write crossbar (`0x04`–`0x08`), lane configs/dividers (`0x10`–`0x15` / `0x20`–`0x25`), burst-write 16-bit words (`0x16` / `0x26`), soft-reset/clear FIFOs (`0x00`), push TX data (`0x18` / `0x28`), and start lanes atomically (`0x00`).
4. **Included 11 protocols (`programs/`):** `uart_tx_rx` (115200 full-duplex), `spi_controller`, `spi_target`, `i2c_controller` (400 kHz OD + clock stretching), `i2c_target` (R/W), `ws2812` (800 kHz), `can_frame` (1 Mbit/s + CRC-15), `usb_ls_tx` (1.5 Mbit/s NRZI + bit-stuff + CRC-16/USB + EOP), `eth_10baset_tx` (10 Mbit/s diff. Manchester), `onewire_ds18b20` (+ CRC-8/MAXIM), and `bus_analyzer` (`TS` 16.67 ns capture).
5. **Automated tests:** `python -m pytest -v` (47/47), `python -m sw.mutation_test` (8/8 killed), plus 17 GL-safe `cocotb` tests (including a 5,120-cycle constrained-random lockstep fuzzer) in GitHub Actions `test.yaml` and `gds.yaml`.

## External hardware

- **Tiny Tapeout RP2350 Demo Board** running `sw/rp2350_bringup.py` (uses `ttboard.demoboard.DemoBoard`, `RPMode.ASIC_RP_CONTROL`, `tt.shuttle.tt_um_sajitgazula_protocol_emu.enable()`).
- **External pull-up resistors** (2.2 kΩ–4.7 kΩ) for open-drain modes (I²C, CAN, 1-Wire).
- Optional peripherals: WS2812B LED strip, DS18B20 sensor, SPI/I²C targets or controllers, CAN/USB/10BASE-T receivers, or logic analyzer on `uo_out[7:4]` and `uio[7:0]`.

## AI-Assisted Development Disclosure

AI coding assistance (Gemini via Antigravity) was used to help draft the ISA, Verilog-2005 RTL, Python assembler/simulator/fuzzer/mutation suite, RP2350 bring-up script, 11 protocol programs, `cocotb` testbench, and documentation under the direction and review of **Sajit Gazula**. Every block is independently verified by a 5,120-cycle constrained-random lockstep fuzzer (`cocotb` RTL/GLS vs. `sw/sim.py`), 17 top-level-pin `cocotb` tests, mutation testing (8/8 killed), and GitHub Actions IHP 130nm GDS/precheck/GLS.
