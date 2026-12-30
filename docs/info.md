# How it works — Protocol Synthesis Engine (`v3-peak`)

> **Unfabricated ASIC Notice:** This design has **not yet been fabricated**. All verification evidence comes from Lean 4.16.0 proofs, SymbiYosys formal suites (CI), cycle-exact Python simulation, cocotb RTL/gate-level simulations (CI), and pre-tapeout GDS checks (CI) — never measured silicon.

`tt_um_sajitgazula_protocol_emu` (`v3-peak`) is a **60 MHz dual-lane deterministic protocol synthesis engine** with **2.5 KB of IHP SG13CMOS5L foundry SRAM** inside an `8×4` Tiny Tapeout tile block (`1724.16 × 710.64 µm`).

It unifies 7 proven commercial silicon patterns in one compact, jitter-free datapath:
1. **RP2350 PIO** dual independent 16-bit protocol lanes with inline 3-bit delays and 16.8 fractional clock dividers.
2. **TI PRU-ICSS** single-cycle deterministic pin-to-register execution with a 4-entry loop history buffer (0-bubble tight loops; 2-cycle deterministic bubble on cold jumps).
3. **Microchip CLC / Silabs PRS** 0-cycle inter-lane Reflex Crossbar over registered event sources.
4. **XMOS xCORE** 16-bit 60 MHz timestamping (`TS`) and scheduled edge/timer waits (`WAIT_AT`).
5. **NXP FlexIO** decoupled TX/RX shifters, joinable `FJOIN_TX`/`FJOIN_RX` FIFOs (`8+8` or `16`), and registered open-drain pin crossbar with atomic `PIN_OWNER`.
6. **PSoC Smart I/O** host-loadable 16-state × 2-symbol TX/RX Line-Coding Lookup Table (`LCT`) + bounded digital CDR (8 encodings exhaustively proved in `sw/lct.py`).
7. **FTDI MPSSE + FX2LP (`fx2la`)** hardened SPI host loader (`CS_n` abort, ≥8-clk `host_ready` holdoff, `CHIP_ID = 0xA6`, magic `"PE3\0"`) + shared `256×16` RLE Capture/Replay Tape SRAM.

## Pinout

| Pin | Name | Direction | Function |
| --- | --- | --- | --- |
| `ui[0]` | `SPI_CS_N` | In | Active-low SPI host chip select (hold high ≥8 `clk` cycles after reset release) |
| `ui[1]` | `SPI_SCLK` | In | SPI Mode 0 clock (recommended ≤6 MHz on RP2350 demo board) |
| `ui[2]` | `SPI_MOSI` | In | SPI Mode 0 command/payload input |
| `ui[3..7]` | `EXT_IN0..4` | In | External trigger/data inputs (`ui[5]` = `SYNC_IN`) |
| `uo[0]` | `SPI_MISO` | Out | SPI Mode 0 readback output |
| `uo[1]` | `IRQ_N` | Out | Combined active-low interrupt output |
| `uo[2..3]` | `L0_IRQ`, `L1_IRQ` | Out | Per-lane interrupt flags |
| `uo[4..7]` | `L0_OUT0..1`, `L1_OUT0..1` | Out | Dedicated lane output mirrors |
| `uio[0..7]` | `BUS0..7` | Bidir | Crossbar-mapped protocol pins (default `uio[3:0]`=Lane 0, `uio[7:4]`=Lane 1; registered `pad_out`/`pad_oe` + raw/sync reset clamp) |

## How to test

1. **Power/deselection contract:** Tiny Tapeout loses SRAM and register state when deselected; reload program and config over SPI after every enable.
2. **RP2350 Demo Board:** Run `sw/rp2350_bringup.py` for a 6-stage progressive bring-up (hold `CS_N` high ≥16 clocks → verify `CHIP_ID = 0xA6` and `"PE3\0"` → SPI loopback & `CS_N` abort → March/checkerboard/address-uniqueness Tape SRAM BIST → FIFO/`FJOIN`/`CONFIG_ERR` self-test → `LCT`/CRC-32/`TS`/Reflex loopback → live UART/SPI/I²C/USB-LS Pmod demo).
3. **External hardware:** Add **4.7 kΩ pull-ups** for I²C/1-Wire (with `OD_MASK`), **1.5 kΩ on `D-`** for USB 1.1 Low-Speed attach signaling, a **3.3 V CAN transceiver** for CAN, and **resistive/magnetics coupling** for `±2.5 V` 10BASE-T Ethernet. See [docs/physical-limits.md](physical-limits.md).
4. **Software replay (no hardware):** Run `make judge-demo` (or `python sw/judge_demo.py`) for an end-to-end compile → prove → simulate → ASCII waveform replay in seconds.

## Documentation Index

- [Architecture & Floorplan](architecture.md)
- [ISA & Complete MMIO Register Map (`0x00`–`0x5D`)](isa.md)
- [Verification Matrix (L1–L6)](verification.md)
- [Physical Limits & Wiring](physical-limits.md)
- [Analytical Shmoo Margins](margin.md)
- [Pre-Committed Blind Test](blind-test.md)
- [Transparent AI Attribution](ai-attribution.md)
