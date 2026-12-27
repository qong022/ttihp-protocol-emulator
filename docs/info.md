<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

**Dual-Lane Deterministic Protocol Emulator** (`tt_um_sajitgazula_protocol_emu`) is a compact, cycle-exact programmable protocol ASIC targeting **IHP 130nm (`sg13cmos5l`)** on **8×4 tiles** at **50 MHz**.

Instead of a general-purpose CPU, the design implements two completely independent protocol execution lanes running a fixed-width **16-bit protocol-first ISA** (12 opcodes + 3-bit inline delay field):

- **Per-lane hardware:** `32 × 16-bit` instruction memory (`IMEM_DEPTH` parameterized, default 32), 16.8 fixed-point fractional clock divider, 8-bit `OSR`/`ISR` shifters (LSB- or MSB-first), scratch/loop counters `X`/`Y`, `8 × 8-bit` TX and RX FIFOs, and a **1-cycle programmable CRC engine** (CRC-8, CRC-16-CCITT, CRC-15/CAN, CRC-8/MAXIM).
- **Shared pin crossbar (`pin_crossbar.v`):** Routes any lane output (`L0[3:0]`, `L1[3:0]`) to any bidirectional pad `uio[7:0]` with per-pin hardware open-drain masking (`OD_MASK`), optional 2-FF input synchronization / bypass, and internal loopback channels.
- **Host boot interface (`spi_loader.v`):** 4-pin SPI Mode 0 slave (`CS_N`, `SCLK`, `MOSI`, `MISO`) synchronized into the 50 MHz domain. Supports burst-loading instruction memory, writing divider/crossbar configs, polling IRQ/FIFO status, and streaming TX/RX FIFOs with peek-then-pop burst reads.
- **Inter-lane sync:** Sticky `SYNC` pulse/wait mechanism lets Lane 0 and Lane 1 coordinate cleanly even when configured for completely different clock dividers.

Full instruction encodings, pin mapping, and the SPI loader register map are documented in `docs/isa.md`.

### ISA Summary

| Opcode | Mnemonic | Description |
|--------|----------|-------------|
| `0x0` | `NOP` | Pure `1 + D` tick delay |
| `0x1` | `WAIT` | Stall on pin / `SYNC_IN` / `PEER_IRQ` level or edge |
| `0x2` | `SET` | Masked 1-cycle update to `OUT_VAL[3:0]` or `OUT_OE[3:0]` |
| `0x3` | `OUT` | Shift `1..8` bits from `OSR` to pin, `OE`, `X`, or `Y` |
| `0x4` | `IN` | Shift `1..8` bits from `in0`/`in1`/`X`/`Y` into `ISR` |
| `0x5` | `PUSH` | Push `ISR`, `CRC_LO`, `CRC_HI`, or `X` into `RX_FIFO` |
| `0x6` | `PULL` | Pop `TX_FIFO` into `OSR`, `X`, or `Y` |
| `0x7` | `JMP` | Conditional jump (`always`, `X==0`, `X--`, `Y--`, `in0`, `in1`, `!TXE`, `OSR`) |
| `0x8` | `MOV` | Register move with ALU ops (`copy`, `inv`, `bitrev8`, `dec`, `inc`) |
| `0x9` | `LDI` | Load 8-bit immediate into `X` or `Y` |
| `0xA` | `CRC` | 1-cycle hardware CRC update (`reset`, `zero`, `bit`, `byte`) |
| `0xB` | `IRQ` | Set/clear host IRQ or pulse/wait inter-lane `SYNC` latch |

## How to test

1. **Reset:** Hold `rst_n = 0` for at least 10 cycles of the 50 MHz clock with `ui_in[0]` (`SPI_CS_N`) high.
2. **Verify SPI loader:** Read `CHIP_ID` (`0x03`) over SPI Mode 0 (≤ 5 MHz recommended); expect `0xA5`.
3. **Load a protocol:** Write crossbar registers (`0x04..0x08`), lane configs and dividers (`0x10..0x15` / `0x20..0x25`), then burst-write 16-bit instruction words (low byte then high byte) to `0x16`/`0x26`.
4. **Run & stream data:** Soft-reset the lanes and clear FIFOs via `GLOBAL_CTRL` (`0x00`), push payload bytes to `TX_FIFO` (`0x18`/`0x28`), start lanes atomically (`GLOBAL_CTRL = 0x03`), and read results from `RX_FIFO` (`0x19`/`0x29`) or monitor `IRQ_N` (`uo_out[1]`).

### Included Protocol Programs

- **`programs/uart_tx_rx.asm`** — Full-duplex 115200 baud UART (Lane 0 TX, Lane 1 RX loopback, 0.0008% baud error).
- **`programs/spi_controller.asm`** — Full-duplex SPI Mode 0 controller (3.33 MHz).
- **`programs/i2c_controller.asm`** — Open-drain 400 kHz I²C controller (30 words: START, write+ACK, repeated START, read+NACK, STOP).
- **`programs/ws2812.asm`** — Cycle-exact WS2812B LED driver (`400/840 ns` and `800/440 ns` pulses at 40 ns tick resolution).
- **`programs/can_frame.asm`** — 1.000 Mbit/s CAN frame transmitter (32 words) with 1-cycle hardware CRC-15/CAN and open-drain ACK detection.

Run the Python golden-model test suite locally with `python -m pytest -v` (30/30 passing). Full RTL and gate-level `cocotb` tests run automatically in GitHub Actions (`test.yaml` and `gds.yaml`).

## External hardware

- **RP2350 / Tiny Tapeout Demo Board** acting as the SPI Mode 0 host loader on `ui_in[2:0]` and `uo_out[0]`.
- **External pull-up resistors** (e.g., 2.2 kΩ–4.7 kΩ to VDDIO) when using open-drain modes on `uio[7:0]` (I²C, CAN, 1-Wire).
- Optional target peripherals: WS2812B LED strip, SPI flash/sensor, I²C EEPROM/sensor, CAN transceiver, or logic analyzer on `uo_out[7:4]` and `uio[7:0]`.

## AI-Assisted Development Disclosure

AI coding assistance (Gemini via Antigravity) was used to help draft the ISA specification, Python assembler and golden simulator, Verilog-2005 RTL modules, protocol programs, testbenches, and documentation, under the direction and review of **Sajit Gazula**. All verification, synthesis, and submission results should be confirmed via the repository's GitHub Actions CI workflows before tapeout.
