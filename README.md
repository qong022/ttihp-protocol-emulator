![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# Dual-Lane Deterministic Protocol Emulator (Master Peak v2)

A cycle-exact, post-silicon programmable protocol ASIC built for the **Jane Street × Tiny Tapeout Protocol Emulator ASIC Competition** on **IHP 130nm `sg13cmos5l`** (`8x4` tiles, ~1.0 mm², **60 MHz** single clock domain).

- **Top module:** `tt_um_sajitgazula_protocol_emu` (`v2`, `IRQ_STATUS[7:6] = 2'b10`)
- **Author:** Sajit Gazula
- **Full ISA & Register Map:** [docs/isa.md](docs/isa.md)
- **Verification & Mutation Report:** [docs/verification.md](docs/verification.md)
- **Tiny Tapeout Datasheet:** [docs/info.md](docs/info.md)

---

## Architecture Overview

```mermaid
flowchart LR
    HOST["Host MCU (RP2350)\nSPI Mode 0"] -->|"CS_N, SCLK, MOSI / MISO"| SPI["spi_loader.v\n(2-FF Synced)"]
    TMR["Shared 16-bit\nsys_timer (60 MHz)"] --> L0
    TMR --> L1
    SPI -->|"IMEM, Config, TX/RX FIFOs"| L0["protocol_lane.v — Lane 0\n64×16 IMEM • 16.8 Div\nCRC-5/8/15/16 • LCODE • TS"]
    SPI -->|"IMEM, Config, TX/RX FIFOs"| L1["protocol_lane.v — Lane 1\n64×16 IMEM • 16.8 Div\nCRC-5/8/15/16 • LCODE • TS"]
    L0 <-->|"Sticky SYNC / PEER_IRQ"| L1
    L0 --> XBAR["pin_crossbar.v\n(Open-Drain + 2-FF Sync)"]
    L1 --> XBAR
    XBAR <-->|"uio[7:0], ui_in[7:3]\nuo_out[7:4]"| PINS["Physical I/O Pads"]
```

### Why This Beats RP2040 PIO, TI PRU, and Soft CPUs

| Capability | Soft CPU (RISC-V) | RP2040 PIO | TI PRU | **This ASIC (v2)** |
|------------|-------------------|------------|--------|--------------------|
| Deterministic 1-cycle timing w/ inline delay | No (cache/branch jitter) | Yes | Partial | **Yes (every op: `1 + D` ticks)** |
| Fractional clock divider (16.8 fixed-point) | External peripheral | Yes (16.8) | No | **Yes (per lane, 0.001% UART err)** |
| 1-cycle HW CRC-5/8/15/16 (incl. USB & CAN) | ~15–40 cycles/byte | **No** | No | **Yes (6 standards, 1 cycle/byte)** |
| 1-cycle NRZI + USB auto bit-stuff/unstuff | Software loop | **~12 inst/bit** | No | **Yes (`LCODE nrzi_tx/rx`)** |
| 1-cycle diff. Manchester (10BASE-T TX/RX) | Software loop | Bit-bang | No | **Yes (exact 10.000 Mbit/s @ 60 MHz)** |
| Shared 16-bit edge-timestamping (bus analyzer) | External timer | **No** | Separate IEP | **Yes (`TS wait_cap/delta`, 16.67 ns)** |
| Hardware open-drain + pin crossbar | External mux | Pin-dir trick | Fixed pins | **Yes (per-pin `OD_MASK` + 2-FF sync)** |
| Post-silicon host boot & FIFO streaming | Flash/UART | Bus fabric | Host RAM | **Yes (4-pin SPI Mode 0, peek-then-pop)** |

---

## Verified Protocol Suite (11 Protocols, Zero RTL Changes)

Every program fits cleanly inside **`<= 44 / 64` words/lane** and runs on the exact same silicon netlist at **60 MHz**:

| # | Program | Role | Words (of 64) | Rate @ 60 MHz | Key Feature Proven |
|---|---------|------|---------------|---------------|--------------------|
| 1 | [uart_tx_rx.asm](programs/uart_tx_rx.asm) | Mandatory | L0: `9`, L1: `10` | 115200 baud (0.001% err) | Dual-lane full-duplex TX+RX + 12B streaming |
| 2 | [spi_controller.asm](programs/spi_controller.asm) | Mandatory | L0: `14` | 4.0 MHz Mode 0 | Full-duplex MSB-first, glitch-free `CS_N` |
| 3 | [i2c_controller.asm](programs/i2c_controller.asm) | Mandatory | L0: `34` | 400.00 kHz | Open-drain W/rSTART/R + **SCL clock stretch** + NACK |
| 4 | [ws2812.asm](programs/ws2812.asm) | Stretch | L0: `15` | 800 kHz (50 ns/tick) | Exact `400/850 ns` (0) & `800/450 ns` (1) |
| 5 | [can_frame.asm](programs/can_frame.asm) | Stretch | L0: `32` | 1.000 Mbit/s | 1-cycle HW **CRC-15/CAN** + open-drain ACK |
| 6 | [spi_target.asm](programs/spi_target.asm) | Bidir | L0: `16` | Multi-MHz Mode 0 | SPI Slave with Hi-Z MISO & `CS_N` framing |
| 7 | [i2c_target.asm](programs/i2c_target.asm) | Bidir | L0: `44` | 400 kHz OD Slave | R/W decode via 1-cycle `MOV rev` ALU op |
| 8 | [usb_ls_tx.asm](programs/usb_ls_tx.asm) | Stretch | L0: `33` | **1.500 Mbit/s** | HW **NRZI + cross-byte bit-stuff + CRC-16/USB + SE0 EOP** |
| 9 | [eth_10baset_tx.asm](programs/eth_10baset_tx.asm) | Stretch | L0: `11` | **10.000 Mbit/s** | HW **IEEE 802.3 diff. Manchester** (50.0 ns half-bits) |
| 10 | [onewire_ds18b20.asm](programs/onewire_ds18b20.asm) | Sensor | L0: `44` | 1.000 µs/tick | Reset/presence + W/R + HW **CRC-8/MAXIM** |
| 11 | [bus_analyzer.asm](programs/bus_analyzer.asm) | Analyzer | L0: `17` | 16.67 ns res | Shared-timer **`TS wait_cap/delta`** capture |

---

## Verification & Quality Highlights

| Verification Layer | Result | Details |
|--------------------|--------|---------|
| Local `pytest` suite (`sw/test_toolchain.py` + `sw/test_protocols.py`) | **47 / 47 passed** | All 14 opcodes, 6 CRC standards, 11 protocols + 4 torture tests |
| Constrained-random lockstep fuzzer (`sw/fuzz_lockstep.py` + `cocotb`) | **5,120 cycles / 117,760 bit checks** | All 14 opcodes randomized; zero mismatches RTL/GLS vs. `sw/sim.py` |
| Mutation testing (`sw/mutation_test.py`) | **8 / 8 (100.0%) killed** | CRC poly, delay, OD, `JMP X--`, FIFO depth, bit-stuff, `TS delta`, NRZI |
| Icarus Verilog RTL + Gate-Level Sim (`test.yaml` & `gds.yaml`) | **17 / 17 `cocotb` tests** | Strictly top-level pins & SPI loader (zero internal probes) |
| IHP 130nm GDS & Precheck (`gds.yaml`, `ihp-sg13cmos5l`) | **Verified via GitHub Actions** | `8x4` tiles, `CLOCK_PERIOD: 16.67` ns (60 MHz), `RUN_LINTER: 1` |

See [docs/verification.md](docs/verification.md) for the complete mutation-kill table, fuzzer stats, and 1-command reproduction instructions.

---

## Physical Silicon Bring-Up (RP2350 Demo Board)

[sw/rp2350_bringup.py](sw/rp2350_bringup.py) targets the official `ttboard` SDK (`DemoBoard.get()`, `RPMode.ASIC_RP_CONTROL`, `tt.shuttle.tt_um_sajitgazula_protocol_emu.enable()`):
1. Generate bundle: `python -m sw.asm programs/uart_tx_rx.asm -o build/uart_tx_rx --json`
2. Copy `sw/rp2350_bringup.py` and `build/uart_tx_rx.json` to the RP2350 board.
3. Run `run_all_bringup("uart_tx_rx.json")` — checks `CHIP_ID == 0xA5`, `version == v2`, live `SYS_TIMER` increment, uploads UART TX/RX over SPI, and executes a live 115200 baud loopback self-test.

---

## Repository Structure

```
src/       Pure Verilog-2005 RTL (6 modules) + config.json (60 MHz)
sw/        Assembler (asm.py), golden sim (sim.py), fuzzer, mutation tester, RP2350 bring-up
programs/  11 verified protocol .asm programs (<= 44 / 64 words each)
test/      17-test GL-safe cocotb 2.1.0 suite (tb.v, test.py, Makefile)
docs/      ISA v2 spec (isa.md), verification report (verification.md), datasheet (info.md)
```

---

## AI-Assisted Development Disclosure

In accordance with Jane Street × Tiny Tapeout competition guidelines, this repository transparently discloses that **AI coding assistance** (Gemini via Antigravity) was used to help draft and iterate on the ISA specification, Verilog-2005 RTL, Python assembler/simulator/fuzzer/mutation harness, RP2350 bring-up script, 11 protocol assembly programs, `cocotb` testbench, and documentation — all directed, reviewed, and overseen by **Sajit Gazula**.

To prevent unverified AI-generated bugs from reaching silicon, every block is independently cross-checked by:
1. A **5,120-cycle constrained-random lockstep fuzzer** comparing Verilog RTL **and** the extracted IHP 130nm gate-level netlist (`gl_test`) cycle-by-cycle against the independent Python golden model (`sw/sim.py`).
2. **17 GL-safe `cocotb` tests** exercising all 11 protocol programs + torture tests strictly through external pins and the SPI loader.
3. **Mutation testing (8/8 killed, 100%)** verifying the test suite actually catches realistic hardware bugs rather than passing vacuously.
4. Full **LibreLane IHP 130nm `sg13cmos5l` GDS synthesis, static linting, DRC/LVS precheck, and gate-level simulation** in GitHub Actions.
