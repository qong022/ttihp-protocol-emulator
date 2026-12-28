# Dual-Lane Deterministic Protocol Engine — ISA & Hardware Specification (v2)

**Top module:** `tt_um_sajitgazula_protocol_emu`  
**Target:** Tiny Tapeout IHP `sg13cmos5l`, `8x4` tiles (~1.0 mm²), **60 MHz** system clock  
**Architecture Version:** `v2` (`IRQ_STATUS[7:6] = 2'b10`)  
**Author:** Sajit Gazula

---

## 1. Architecture Overview

The ASIC contains **two independent, cycle-exact protocol lanes** (`Lane 0` and `Lane 1`) sharing a 16-bit free-running cycle timer (`sys_timer`, **16.67 ns resolution** @ 60 MHz) and a programmable pin crossbar:

- **64 × 16-bit Instruction Memory (`IMEM`)** per lane (`IMEM_DEPTH = 64`, parameterized) — independent read ports for simultaneous zero-contention dual-lane execution.
- **24-bit Fractional Clock Divider (16.8 fixed-point)** — exact baud/bit rates from 60 MHz.
- **8-bit `OSR` / `ISR`** with bit counters (`0..8`) and programmable LSB-first / MSB-first shift direction.
- **Two 8-bit scratch / loop counters:** `X`, `Y`.
- **Two 8-entry × 8-bit synchronous FIFOs:** `TX_FIFO` (host → lane) and `RX_FIFO` (lane → host).
- **Single-cycle 3-bit programmable CRC engine** supporting **6 standards**: CRC-8, CRC-16-CCITT, CRC-15/CAN, CRC-8/MAXIM (1-Wire), **CRC-5/USB**, and **CRC-16/USB**.
- **Single-cycle `LCODE` line-coding & bit-stuffing engine** (v2): NRZI TX/RX, automatic USB bit-stuffing/unstuffing (6 consecutive `1`s), and differential Manchester TX/RX (IEEE 802.3 & G.E. Thomas).
- **Hardware `TS` edge-timestamping unit** (v2): captures 16-bit `sys_timer` on pin/sync/peer edges with 1-cycle delta subtraction for bus-analyzer and timing-margin applications.
- **Shared Pin Crossbar** with 2-FF input synchronizers, optional per-lane sync bypass, internal loopback channels, and per-pin hardware open-drain masking (`OD_MASK`).
- **4-pin SPI Mode 0 Host Loader** (`CS_N`, `SCLK`, `MOSI`, `MISO`, all 2-FF synchronized).

All state registers reset cleanly on active-low `rst_n` (zero `initial` blocks for state).

---

## 2. Pinout (24 Digital Pins)

| Pin | Name | Dir | Function |
|-----|------|-----|----------|
| `ui_in[0]` | `SPI_CS_N` | In | Host SPI loader chip select (active low) |
| `ui_in[1]` | `SPI_SCLK` | In | Host SPI loader clock (Mode 0, max ≤ `clk / 8` = 7.5 MHz; recommended ≤ 5 MHz) |
| `ui_in[2]` | `SPI_MOSI` | In | Host SPI loader data in (MSB first) |
| `ui_in[7:3]` | `EXT_IN[4:0]` | In | General-purpose external inputs (`ui_in[5]` also feeds `SYNC_IN`) |
| `uo_out[0]` | `SPI_MISO` | Out | Host SPI loader data out (MSB first) |
| `uo_out[1]` | `IRQ_N` | Out | Combined active-low interrupt (`~(L0_IRQ_MASKED \| L1_IRQ_MASKED)`) |
| `uo_out[2]` | `L0_IRQ` | Out | Lane 0 interrupt flag |
| `uo_out[3]` | `L1_IRQ` | Out | Lane 1 interrupt flag |
| `uo_out[5:4]` | `L0_OUT[1:0]` | Out | Push-pull mirrors of Lane 0 logical outputs `[1:0]` |
| `uo_out[7:6]` | `L1_OUT[1:0]` | Out | Push-pull mirrors of Lane 1 logical outputs `[1:0]` |
| `uio[7:0]` | `BUS[7:0]` | Bidir | Crossbar-mapped protocol pins (push-pull or hardware open-drain) |

### Input Crossbar Selector (`IN_SEL`, 4 bits per input `in0` / `in1`)

| Value | Source |
|-------|--------|
| `0..7` | `uio_in[0..7]` |
| `8..12` | `ui_in[3..7]` (`EXT_IN[0..4]`) |
| `13` | Internal loopback: Lane 0 `out_val[0]` |
| `14` | Internal loopback: Lane 1 `out_val[0]` |
| `15` | Constant `1'b0` |

### Output Crossbar Selector (`XBAR_SEL[i]`, 4 bits per `uio[i]`)

| Value | Output Source |
|-------|---------------|
| `0..3` | Lane 0 logical pin `0..3` |
| `4..7` | Lane 1 logical pin `0..3` |
| `8` | Constant drive `0` (`oe=1, val=0`) |
| `9` | Constant drive `1` (`oe=1, val=1`) |
| `10..15` | High-Z (`oe=0, val=0`) |

Default on reset: `uio[0..3]` ← Lane 0 `[0..3]`, `uio[4..7]` ← Lane 1 `[0..3]`, `OD_MASK = 0x00`.

---

## 3. Fractional Clock Divider (16.8 Fixed-Point)

Average tick period = `div_int + div_frac / 256` system clock cycles (`div_int=0, div_frac=0` runs at 1 tick/cycle = 60 MHz).

| Protocol Example | Tick Rate | `div_int` | `div_frac` | Error |
|------------------|-----------|-----------|------------|-------|
| UART 115200 (8 ticks/bit) | 921.6 kHz | `65` | `27` | 0.001% |
| UART 9600 (8 ticks/bit) | 76.8 kHz | `781` | `64` | 0.000% |
| I²C 400 kHz (5 ticks/bit) | 2.0 MHz | `30` | `0` | 0.000% |
| WS2812B 800 kHz (50 ns/tick) | 20.0 MHz | `3` | `0` | 0.000% |
| CAN 1.000 Mbit/s (10 ticks/bit) | 10.0 MHz | `6` | `0` | 0.000% |
| USB Low-Speed 1.500 Mbit/s (8 ticks/bit) | 12.0 MHz | `5` | `0` | 0.000% |
| 10BASE-T Ethernet 10.000 Mbit/s (3 ticks/half-bit) | 60.0 MHz | `1` | `0` | 0.000% |
| 1-Wire DS18B20 (1.000 µs/tick) | 1.0 MHz | `60` | `0` | 0.000% |

---

## 4. 16-bit Instruction Set Encoding (14 Opcodes)

```
 15   14   13   12 | 11   10    9 |  8    7    6    5    4    3    2    1    0
+------------------+--------------+--------------------------------------------+
|     OPCODE       |    DELAY     |                  OPERAND                   |
+------------------+--------------+--------------------------------------------+
```

Total duration of a non-stalling instruction = **`1 + DELAY` ticks** (`1..8` ticks). Opcodes `0xE`–`0xF` reserved as `NOP`.

| Opcode | Mnemonic | `[8:0]` Operand Layout | Semantics |
|--------|----------|------------------------|-----------|
| `0x0` | `NOP` | `000000000` | No operation (`1 + D` ticks). |
| `0x1` | `WAIT` | `[8]` `pol`, `[7:6]` `src` (`in0`/`in1`/`sync`/`peer`), `[5]` `edge` | Stall until level/edge match. |
| `0x2` | `SET` | `[8]` `tgt` (`0`=val, `1`=oe), `[7:4]` `mask`, `[3:0]` `val` | Masked 1-cycle update to `OUT_VAL` or `OUT_OE`. |
| `0x3` | `OUT` | `[8:7]` `dst` (`pin`/`X`/`Y`/`oe`), `[6:5]` `pin`, `[4:0]` `cnt` (`0`→`8`) | Shift `1..8` bits from `OSR`. |
| `0x4` | `IN` | `[8:7]` `src` (`in0`/`in1`/`X`/`Y`), `[4:0]` `cnt` (`0`→`8`) | Shift `1..8` bits into `ISR`. |
| `0x5` | `PUSH` | `[8]` `iffull`, `[7]` `blk`, `[6:5]` `src` (`isr`/`crc_lo`/`crc_hi`/`x`) | Push byte to `RX_FIFO`. Clears `ISR` if `src=isr`. |
| `0x6` | `PULL` | `[8]` `ifempty`, `[7]` `blk`, `[6:5]` `dst` (`osr`/`x`/`y`/`osr_raw`) | Pop byte from `TX_FIFO`. Non-blocking loads `X`. |
| `0x7` | `JMP` | `[8:6]` `cond` (`always`, `X==0`, `X--`, `Y--`, `in0`, `in1`, `!txe`, `osr`), `[5:0]` `target` | Jump to `0..63`. |
| `0x8` | `MOV` | `[8:6]` `dst`, `[5:3]` `src`, `[2:0]` `op` (`copy`/`inv`/`rev`/`dec`/`inc`) | 1-cycle register move + ALU op. |
| `0x9` | `LDI` | `[8]` `dst` (`0`=X, `1`=Y), `[7:0]` `imm8` | Load immediate byte into `X` or `Y`. |
| `0xA` | `CRC` | `[8:7]` `op` (`reset`/`bit`/`byte`/`zero`), `[6:5]` `src` | 1-cycle hardware CRC update. |
| `0xB` | `IRQ` | `[8:7]` `op` (`set`/`clr`/`sync`/`wait`) | Host IRQ or inter-lane sticky `SYNC` barrier. |
| `0xC` | **`LCODE`** | `[8:6]` `mode`: `0`=RESET(`op[0]` pol), `1`=NRZI_TX(`op[5]` stuff, `op[4]` diff, `op[1:0]` pin), `2`=NRZI_RX(`op[5]` unstuff, `op[0]` in), `3`=MANCH_TX(`op[5]` Thomas, `op[4]` diff, `op[1:0]` pin), `4`=MANCH_RX(`op[5]` Thomas, `op[0]` in), `5`=STAT→`X` | 1-cycle NRZI TX/RX, auto USB bit-stuff/unstuff (6× `1` → `0`), differential Manchester TX/RX (IEEE 802.3 & G.E. Thomas). |
| `0xD` | **`TS`** | `[8:6]` `mode`: `0`=CAP, `1`=WAIT_CAP(`op[5]` edge, `op[4]` pol, `op[3:2]` src), `2`=PUSH_LO(`op[5]` blk), `3`=PUSH_HI(`op[5]` blk), `4`=DELTA, `5`=MOV_XY, `6`=SUB_XY | 16-bit shared-timer edge-timestamping (16.67 ns resolution) & 1-cycle elapsed delta. |

### Hardware CRC Modes (`{LANE_CFG[7], LANE_CFG[5:4]}`)

| `CRC_MODE` | Standard | Width | Polynomial | Init | Order | Check (`"123456789"`) |
|------------|----------|-------|------------|------|-------|----------------------|
| `3'b000` | CRC-8 (SMBus) | 8 | `0x07` | `0x0000` | MSB-first | `0xF4` |
| `3'b001` | CRC-16-CCITT | 16 | `0x1021` | `0xFFFF` | MSB-first | `0x29B1` |
| `3'b010` | CRC-15/CAN | 15 | `0x4599` | `0x0000` | MSB-first | `0x059E` |
| `3'b011` | CRC-8/MAXIM (1-Wire) | 8 | `0x31` (ref `0x8C`) | `0x0000` | LSB-first | `0xA1` |
| `3'b100` | **CRC-5/USB** | 5 | `0x05` (ref `0x14`) | `0x001F` | LSB-first | residual `0x06` |
| `3'b101` | **CRC-16/USB** | 16 | `0x8005` (ref `0xA001`) | `0xFFFF` | LSB-first | `~0x4B37 = 0xB4C8` (res `0xB001`) |

---

## 5. SPI Host Loader Register Map (Mode 0, MSB-first)

Byte 0: `[7]` `RW` (`1`=Write, `0`=Read), `[6:0]` `ADDR[6:0]`. IMEM LO/HI (`0x16`/`0x17`, `0x26`/`0x27`) auto-toggle for burst uploads; FIFOs (`0x18`/`0x19`, `0x28`/`0x29`) stay fixed for burst streaming with peek-then-pop RX reads.

| Addr | Name | Access | Description |
|------|------|--------|-------------|
| `0x00` | `GLOBAL_CTRL` | R/W | `[0]` `L0_EN`, `[1]` `L1_EN`, `[2]` `L0_SOFT_RST`*, `[3]` `L1_SOFT_RST`*, `[4]` `L0_IRQ_CLR`*, `[5]` `L1_IRQ_CLR`*, `[6]` `L0_FIFO_CLR`*, `[7]` `L1_FIFO_CLR`* (*self-clearing; lane runs when `GLOBAL_CTRL[lane] \| LANE_CFG[0]`) |
| `0x01` | `FIFO_STATUS` | RO | `[3:0]` L0 `{rx_e, rx_f, tx_e, tx_f}`, `[7:4]` L1 `{rx_e, rx_f, tx_e, tx_f}` |
| `0x02` | `IRQ_STATUS` | RO | `[0]` `L0_IRQ`, `[1]` `L1_IRQ`, `[2]` `L0_EN`, `[3]` `L1_EN`, `[5:4]` `00`, `[7:6]` version **`10` (v2)** |
| `0x03` | `CHIP_ID` | RO | Fixed `0xA5` |
| `0x04` | `XBAR_OD_MASK` | R/W | `[7:0]` open-drain enable per `uio[7:0]` |
| `0x05`–`0x08` | `XBAR_SEL_*` | R/W | Packed 4-bit selectors for `uio[0..7]` |
| `0x09` | **`SYS_TIMER_LO`** | RO | Shared 16-bit 60 MHz timer `[7:0]` |
| `0x0A` | **`SYS_TIMER_HI`** | RO | Shared 16-bit 60 MHz timer `[15:8]` |

### Per-Lane Registers (Lane 0: `0x10`–`0x1F`, Lane 1: `0x20`–`0x2F`)

| Offset | Name | Access | Description |
|--------|------|--------|-------------|
| `+0x0` | `LANE_CFG` | R/W | `[0]` `EN`, `[1]` `SHIFT_DIR_OUT`, `[2]` `SHIFT_DIR_IN`, `[3]` `SYNC_BYPASS`, `[5:4]` `CRC_MODE[1:0]`, `[6]` `IRQ_EN`, `[7]` **`CRC_MODE[2]`** |
| `+0x1` | `IN_SEL` | R/W | `[3:0]` `in0`, `[7:4]` `in1` |
| `+0x2`–`+0x4` | `DIV_INT_LO/HI`, `DIV_FRAC` | R/W | 16.8 fixed-point fractional clock divider |
| `+0x5` | `IMEM_ADDR` | R/W | `[5:0]` word index `0..63` |
| `+0x6`–`+0x7` | `IMEM_DATA_LO/HI` | W | Writes `{HI, LO}` on `HI` write and auto-increments `IMEM_ADDR` |
| `+0x8` / `+0x9` | `TX_FIFO` / `RX_FIFO` | WO / RO | Stream bytes (burst-safe, peek-then-pop) |
| `+0xA`–`+0xB` | `CRC_LO` / `CRC_HI` | RO | Live CRC state `[15:0]` |
| `+0xC`–`+0xF` | `PC`, `REG_X`, `REG_Y`, `FIFO_LVL` | RO | Debug readback & `{rx_cnt[3:0], tx_cnt[3:0]}` |
