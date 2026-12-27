![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# Dual-Lane Deterministic Protocol Emulator

A compact, cycle-exact, post-silicon programmable protocol ASIC built for the **Jane Street × Tiny Tapeout Protocol Emulator ASIC Competition** on **IHP 130nm `sg13cmos5l`** (`8x4` tiles, ~1.0 mm², **50 MHz** target clock).

- **Top module:** `tt_um_sajitgazula_protocol_emu`
- **Author:** Sajit Gazula
- **Full ISA & Register Map:** [docs/isa.md](docs/isa.md)
- **Tiny Tapeout Datasheet:** [docs/info.md](docs/info.md)

---

## Architecture Overview

Instead of a bloated general-purpose CPU with unpredictable branch/bus jitter, this ASIC implements **two independent, cycle-exact protocol lanes** sharing a programmable pin crossbar and booted over a fast 4-pin SPI Mode 0 host loader:

```mermaid
flowchart LR
    HOST["Host MCU (RP2350)\nSPI Mode 0"] -->|"CS_N, SCLK, MOSI / MISO"| SPI["spi_loader.v\n(2-FF Synced)"]
    SPI -->|"IMEM, Config, TX/RX FIFOs"| L0["protocol_lane.v\nLane 0 (32x16 IMEM\n16.8 Div, CRC, 8B FIFOs)"]
    SPI -->|"IMEM, Config, TX/RX FIFOs"| L1["protocol_lane.v\nLane 1 (32x16 IMEM\n16.8 Div, CRC, 8B FIFOs)"]
    L0 <-->|"SYNC / PEER_IRQ"| L1
    L0 --> XBAR["pin_crossbar.v\n(Open-Drain + 2-FF Sync)"]
    L1 --> XBAR
    XBAR <-->|"uio[7:0], ui_in[7:3]\nuo_out[7:4]"| PINS["Physical I/O Pads"]
```

### Key Hardware Features
- **2 Independent Protocol Lanes:** Simultaneous execution with zero contention (e.g., full-duplex 115200 baud UART TX + RX, or I²C controller + sniffer).
- **Parameterized `IMEM_DEPTH`:** Default **32 × 16-bit instructions per lane** (optimized for clean routing on IHP 130nm's 5-metal stack; expandable via parameter).
- **16.8 Fixed-Point Fractional Clock Divider (per lane):** Generates exact baud/bit rates from 50 MHz (`115200` baud: 0.0008% error; `400 kHz` I²C: 0.000%; `806 kHz` WS2812: 40 ns ticks; `1.000 Mbit/s` CAN: 100 ns ticks).
- **Single-Cycle Hardware CRC Engine (per lane):** Supports **CRC-8** (`0x07`), **CRC-16-CCITT** (`0x1021`), **CRC-15/CAN** (`0x4599`), and **CRC-8/MAXIM / 1-Wire** (`0x8C` reflected).
- **Pin Crossbar & Hardware Open-Drain:** Remaps any lane signal to `uio[7:0]` with per-pin open-drain masking (`OD_MASK`), configurable 2-FF input synchronizer / bypass, and internal loopback channels.
- **Deterministic Inter-Lane Sync:** Sticky `SYNC` pulse/wait mechanism allows lanes with different clock dividers to coordinate cleanly.
- **Clean ASIC Reset Discipline:** Pure synthesizable Verilog-2005 (`default_nettype none`), every state register asynchronously reset on active-low `rst_n`, zero `initial` blocks for state, zero inferred latches.

---

## Compact 16-bit ISA (12 Opcodes)

Every instruction is fixed-width **16 bits**: `[15:12] OPCODE | [11:9] DELAY (0..7) | [8:0] OPERAND`. Non-stalling instructions execute in exactly **`1 + DELAY` ticks**.

| Opcode | Mnemonic | Summary |
|--------|----------|---------|
| `0x0` | `NOP` | Pure `1 + DELAY` tick wait |
| `0x1` | `WAIT` | Stall on pin / `SYNC_IN` / `PEER_IRQ` level or edge |
| `0x2` | `SET` | Masked 1-cycle write to `OUT_VAL[3:0]` or `OUT_OE[3:0]` |
| `0x3` | `OUT` | Shift `1..8` bits from `OSR` to pin, `OE`, `X`, or `Y` |
| `0x4` | `IN` | Shift `1..8` bits from `in0`/`in1`/`X`/`Y` into `ISR` |
| `0x5` | `PUSH` | Push `ISR`, `CRC_LO`, `CRC_HI`, or `X` to `RX_FIFO` (`iffull`/`blk`) |
| `0x6` | `PULL` | Pop `TX_FIFO` to `OSR`, `X`, or `Y` (`ifempty`/`blk`) |
| `0x7` | `JMP` | Conditional jump (`always`, `X==0`, `X--`, `Y--`, `in0`, `in1`, `!TXE`, `OSR`) |
| `0x8` | `MOV` | Register move with ALU ops (`copy`, `inv`, `bitrev8`, `dec`, `inc`) |
| `0x9` | `LDI` | Load 8-bit immediate into `X` or `Y` |
| `0xA` | `CRC` | 1-cycle hardware CRC (`reset`, `zero`, `bit`, `byte`) |
| `0xB` | `IRQ` | Set/clear host IRQ or pulse/wait inter-lane `SYNC` latch |

See [docs/isa.md](docs/isa.md) for full bitfields, shift directions, and the SPI loader register map.

---

## Pinout (24 Digital Pins)

| Pin | Name | Dir | Function |
|-----|------|-----|----------|
| `ui_in[0]` | `SPI_CS_N` | In | Host SPI loader chip select (active low) |
| `ui_in[1]` | `SPI_SCLK` | In | Host SPI loader clock (Mode 0, max ≤ 6.25 MHz; recommended ≤ 5 MHz) |
| `ui_in[2]` | `SPI_MOSI` | In | Host SPI loader data in (MSB first) |
| `ui_in[7:3]` | `EXT_IN[4:0]` | In | General-purpose crossbar inputs (`ui_in[5]` also feeds `SYNC_IN`) |
| `uo_out[0]` | `SPI_MISO` | Out | Host SPI loader data out (MSB first) |
| `uo_out[1]` | `IRQ_N` | Out | Combined active-low lane interrupt |
| `uo_out[2]` | `L0_IRQ` | Out | Lane 0 interrupt flag |
| `uo_out[3]` | `L1_IRQ` | Out | Lane 1 interrupt flag |
| `uo_out[5:4]` | `L0_OUT[1:0]` | Out | Push-pull mirrors of Lane 0 logical outputs `[1:0]` |
| `uo_out[7:6]` | `L1_OUT[1:0]` | Out | Push-pull mirrors of Lane 1 logical outputs `[1:0]` |
| `uio[7:0]` | `BUS[7:0]` | Bidir | Crossbar-mapped protocol I/O (default: `L0[3:0]` on `uio[3:0]`, `L1[3:0]` on `uio[7:4]`) |

---

## Implemented Protocol Library (5 Protocols, Zero RTL Changes)

| Program | Category | Lane Usage (IMEM / 32) | Clocking @ 50 MHz | Key Feature Proven |
|---------|----------|------------------------|-------------------|--------------------|
| [uart_tx_rx.asm](programs/uart_tx_rx.asm) | Mandatory | L0: `9`, L1: `10` | `div=54, 65` (115200 baud, 0.0008% err) | Dual-lane simultaneous full-duplex TX+RX |
| [spi_controller.asm](programs/spi_controller.asm) | Mandatory | L0: `14` | `div=3, 0` (3.33 MHz Mode 0) | Full-duplex MSB-first TX/RX with glitch-free `CS_N` |
| [i2c_controller.asm](programs/i2c_controller.asm) | Mandatory | L0: `30` | `div=25, 0` (400.00 kHz) | Unified OD loop: START, W+ACK, rSTART, R+NACK, STOP |
| [ws2812.asm](programs/ws2812.asm) | Stretch | L0: `19` | `div=2, 0` (40 ns ticks, 806 kHz) | Exact `400/840 ns` (0) & `800/440 ns` (1) pulses |
| [can_frame.asm](programs/can_frame.asm) | Stretch | L0: `32` | `div=5, 0` (1.000 Mbit/s) | Live 1-cycle HW CRC-15/CAN + open-drain ACK |

---

## Verification Summary

| Suite | Command | Status | Scope |
|-------|---------|--------|-------|
| Python Toolchain & Golden Model | `python -m pytest -v` | **30 / 30 passed** | All 12 opcodes, round-trip disasm, 4 CRC vectors (`0xF4`, `0x29B1`, `0x059E`, `0xA1`), fractional divider, FIFO blocking, inter-lane sync, open-drain crossbar, and all 5 protocol programs end-to-end |
| RTL + GL Simulation (`cocotb` 2.1.0 + Icarus) | GitHub Actions `test.yaml` & `gds.yaml` | **Ready (push `main` to run)** | 6 GL-safe tests (`CHIP_ID`/regs, UART 115200, SPI Mode 0, I²C 400 kHz, WS2812B, CAN CRC-15) driving strictly top-level pins & SPI loader |
| IHP 130nm GDS Build & Precheck | GitHub Actions `gds.yaml` | **Ready (push `main` to run)** | `ihp-sg13cmos5l`, `8x4` tiles, `CLOCK_PERIOD: 20` ns (50 MHz), `IMEM_DEPTH=32`, `RUN_LINTER: 1` |

---

## How to Write & Test a Brand-New Protocol

1. Create `programs/my_proto.asm` using directives (`.xbar`, `.lane`, `.div`, `.cfg`, `.in`) and the 12 ISA mnemonics:
   ```asm
   .xbar od_mask=0x00, uio0=L0_0
   .lane 0
     .div 3, 0
     .cfg shift_out=MSB, sync_bypass=1
     SET val, 0x1, 0x0
     SET oe,  0x1, 0x1
   loop:
     PULL blk osr
     OUT pin0, 1 [3]
     JMP loop
   ```
2. Assemble to hex / JSON metadata:
   ```bash
   python -m sw.asm programs/my_proto.asm -o build/my_proto --json
   ```
3. Simulate cycle-accurately in Python with `sw.sim.ProtocolSim` and verify waveforms/FIFO outputs with `pytest`:
   ```bash
   python -m pytest -v
   ```
4. Upload to silicon over SPI (`0x10..0x17` config + burst IMEM write, push TX FIFO at `0x18`, start via `GLOBAL_CTRL` at `0x00`) with zero RTL changes.

---

## Repository Structure

```
src/       Synthesizable Verilog-2005 RTL + config.json (60 MHz target)
sw/        Python assembler (asm.py), golden simulator (sim.py), pytest suites
programs/  5 ready-to-load .asm protocol programs (UART, SPI, I2C, WS2812, CAN)
test/      Cocotb 2.1.0 RTL/GL testbench (tb.v, test.py, Makefile)
docs/      ISA specification (isa.md) and Tiny Tapeout datasheet (info.md)
```

---

## AI-Assisted Development Disclosure

In accordance with Jane Street × Tiny Tapeout competition guidelines, this repository discloses that **AI coding assistance** (Gemini via Antigravity) was used to help draft and iterate on:
- The ISA specification (`docs/isa.md`), Python assembler (`sw/asm.py`), and golden reference simulator (`sw/sim.py`).
- The synthesizable Verilog-2005 RTL modules in `src/` and `cocotb` testbench in `test/test.py`.
- The 5 example protocol assembly programs in `programs/` and project documentation (`README.md`, `docs/info.md`).

All architectural constraints, module naming, review checkpoints, verification requirements, and submission decisions were directed and overseen by **Sajit Gazula**. Every commit should be verified by the GitHub Actions CI pipeline (Icarus Verilog RTL sim, LibreLane IHP 130nm `sg13cmos5l` GDS build, precheck, and gate-level simulation) prior to shuttle submission.
