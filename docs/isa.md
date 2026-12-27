# Dual-Lane Deterministic Protocol Engine — ISA & Hardware Specification

**Top module:** `tt_um_sajitgazula_protocol_emu`  
**Target:** Tiny Tapeout IHP `sg13cmos5l`, `8x4` tiles (~1.0 mm²), **50 MHz** system clock  
**Author:** Sajit Gazula

---

## 1. Architecture Overview

The ASIC contains **two independent, cycle-exact protocol lanes** (`Lane 0` and `Lane 1`), each with:

- **32 × 16-bit Instruction Memory (`IMEM`)** (`IMEM_DEPTH = 32` default; parameterized) — independent read ports so both lanes execute simultaneously with zero contention.
- **24-bit Fractional Clock Divider (16.8 fixed-point)** — generates exact protocol tick rates from the 50 MHz system clock (e.g., 115200 baud, 9600 baud, 400 kHz I²C, 806 kHz WS2812, 1.0 Mbit/s CAN).
- **8-bit `OSR` (Output Shift Register)** and **8-bit `ISR` (Input Shift Register)** with bit counters (`OSR_CNT`, `ISR_CNT`, range `0..8`) and programmable shift direction (LSB-first / MSB-first).
- **Two 8-bit scratch / loop counters:** `X`, `Y`.
- **Two 8-entry × 8-bit synchronous FIFOs:** `TX_FIFO` (host → lane) and `RX_FIFO` (lane → host).
- **Single-cycle programmable CRC engine** supporting CRC-8, CRC-16-CCITT, CRC-15/CAN, and CRC-8/MAXIM (1-Wire).
- **4 logical output pins (`out[3:0]`, `oe[3:0]`)** and **2 selectable input pins (`in0`, `in1`)**.
- **Shared Pin Crossbar** mapping logical lane signals to `uio[7:0]` (with per-pin hardware open-drain mode) and mirroring `{L1[1:0], L0[1:0]}` onto `uo_out[7:4]`.
- **Inter-lane deterministic `SYNC` flags** allowing lockstep coordination without stalling the clock.
- **4-pin SPI Host Loader** (`CS_N`, `SCLK`, `MOSI`, `MISO`) for boot loading, configuration, and FIFO streaming.

All state registers reset cleanly on active-low `rst_n` (no `initial` blocks for state).

---

## 2. Pinout (24 Digital Pins)

| Pin | Name | Dir | Function |
|-----|------|-----|----------|
| `ui_in[0]` | `SPI_CS_N` | In | Host SPI loader chip select (active low) |
| `ui_in[1]` | `SPI_SCLK` | In | Host SPI loader clock (Mode 0, max ≤ `clk / 8` = 6.25 MHz; recommended ≤ 5 MHz) |
| `ui_in[2]` | `SPI_MOSI` | In | Host SPI loader data in (MSB first) |
| `ui_in[7:3]` | `EXT_IN[4:0]` | In | General-purpose external inputs (selectable by lane crossbar) |
| `uo_out[0]` | `SPI_MISO` | Out | Host SPI loader data out (MSB first) |
| `uo_out[1]` | `IRQ_N` | Out | Combined active-low interrupt (`~(L0_IRQ_MASKED \| L1_IRQ_MASKED)`) |
| `uo_out[2]` | `L0_IRQ` | Out | Lane 0 interrupt flag |
| `uo_out[3]` | `L1_IRQ` | Out | Lane 1 interrupt flag |
| `uo_out[4]` | `L0_OUT0` | Out | Push-pull mirror of Lane 0 logical output 0 |
| `uo_out[5]` | `L0_OUT1` | Out | Push-pull mirror of Lane 0 logical output 1 |
| `uo_out[6]` | `L1_OUT0` | Out | Push-pull mirror of Lane 1 logical output 0 |
| `uo_out[7]` | `L1_OUT1` | Out | Push-pull mirror of Lane 1 logical output 1 |
| `uio[7:0]` | `BUS[7:0]` | Bidir | Crossbar-mapped protocol pins (push-pull or hardware open-drain) |

### Input Crossbar Selector (`IN_SEL`, 4 bits per input `in0` / `in1`)

| Value | Source |
|-------|--------|
| `0..7` | `uio_in[0..7]` |
| `8..12` | `ui_in[3..7]` (`EXT_IN[0..4]`) |
| `13` | Internal loopback: Lane 0 `out_val[0]` |
| `14` | Internal loopback: Lane 1 `out_val[0]` |
| `15` | Constant `1'b0` |

When `SYNC_BYPASS = 0` (default), external inputs pass through a 2-FF synchronizer. Internal loopback (`13`, `14`) and `SYNC_BYPASS = 1` bypass the synchronizer for zero-latency testing and high-speed synchronous protocols.

### Output Crossbar Selector (`XBAR_SEL[i]`, 4 bits per `uio[i]`)

| Value | Output Source |
|-------|---------------|
| `0..3` | Lane 0 logical pin `0..3` |
| `4..7` | Lane 1 logical pin `0..3` |
| `8` | Constant drive `0` (`oe=1, val=0`) |
| `9` | Constant drive `1` (`oe=1, val=1`) |
| `10..15` | High-Z (`oe=0, val=0`) |

Default on reset: `uio[0..3]` ← Lane 0 `[0..3]`, `uio[4..7]` ← Lane 1 `[0..3]`, `OD_MASK = 0x00`.

### Hardware Open-Drain Mode (`XBAR_OD_MASK[i]`)

When `XBAR_OD_MASK[i] = 1`:
- Output value `0` with `oe = 1` → `uio_out[i] = 0`, `uio_oe[i] = 1` (pulls bus low).
- Output value `1` (or `oe = 0`) → `uio_out[i] = 0`, `uio_oe[i] = 0` (releases bus / Hi-Z).

---

## 3. Fractional Clock Divider (16.8 Fixed-Point)

Each lane runs an independent Bresenham-style fractional divider generating a 1-cycle `tick` pulse:

- `div_int` = 16-bit integer period (`0` treated as `1` when `div_frac == 0`, giving 1 tick per `clk` cycle = 60 MHz max).
- `div_frac` = 8-bit fractional increment (`0..255` representing `div_frac / 256`).
- On reset: `int_cnt = 0`, `frac_acc = 0`.
- Each `clk` cycle while `EN = 1`:
  - If `div_int == 0 && div_frac == 0`: `tick = 1`.
  - Else if `int_cnt == 0`:
    - `tick = 1`
    - `sum = frac_acc + div_frac` (9-bit)
    - `frac_acc <= sum[7:0]`
    - `int_cnt <= (div_int == 0 ? 1 : div_int) - 1 + sum[8]`
  - Else:
    - `tick = 0`
    - `int_cnt <= int_cnt - 1`

Average tick period = `div_int + div_frac / 256` system clock cycles (for `div_int >= 1`).

| Protocol Example | Tick Rate | `div_int` | `div_frac` | Error |
|------------------|-----------|-----------|------------|-------|
| UART 115200 (8 ticks/bit) | 921.6 kHz | `54` | `65` | 0.0008% |
| UART 9600 (8 ticks/bit) | 76.8 kHz | `651` | `11` | 0.0003% |
| I²C 400 kHz (5 ticks/bit) | 2.0 MHz | `25` | `0` | 0.000% |
| WS2812 806 kHz (40 ns/tick) | 25.0 MHz | `2` | `0` | 0.000% |
| CAN 1.000 Mbit/s (10 ticks/bit) | 10.0 MHz | `5` | `0` | 0.000% |
| SPI 3.33 MHz (5 ticks/bit) | 16.67 MHz | `3` | `0` | 0.000% |

---

## 4. 16-bit Instruction Set Encoding

Every instruction is fixed-width **16 bits**:

```
 15   14   13   12 | 11   10    9 |  8    7    6    5    4    3    2    1    0
+------------------+--------------+--------------------------------------------+
|     OPCODE       |    DELAY     |                  OPERAND                   |
+------------------+--------------+--------------------------------------------+
```

- **`OPCODE` `[15:12]`:** 4-bit opcode (`0x0`–`0xB` defined; `0xC`–`0xF` reserved as `NOP`).
- **`DELAY` `[11:9]`:** 3-bit inline delay (`0..7` extra ticks after execution). Total duration of a non-stalling instruction = **`1 + DELAY` ticks** (1 to 8 ticks).
- **Stall behavior:** When `WAIT`, blocking `PUSH`, blocking `PULL`, or `IRQ WAIT` stalls, `PC` holds and `DELAY` does not start until the stall clears.

### Instruction Table

| Opcode | Mnemonic | `[8:0]` Operand Layout | Semantics |
|--------|----------|------------------------|-----------|
| `0x0` | `NOP` | `000000000` | No operation (`1 + D` ticks). |
| `0x1` | `WAIT` | `[8]` `pol`, `[7:6]` `src`, `[5]` `edge`, `[4:0]` `0` | Stall until signal condition holds. `src`: `00`=`in0`, `01`=`in1`, `10`=`sync_in` (`ui_in[5]`), `11`=`peer_irq`. `edge=0`: level `sig == pol`. `edge=1`: edge `prev != pol && sig == pol` (previous value sampled on ticks). |
| `0x2` | `SET` | `[8]` `tgt`, `[7:4]` `mask`, `[3:0]` `val` | Update any subset of the 4 logical outputs in 1 cycle. `tgt=0`: `OUT_VAL`; `tgt=1`: `OUT_OE`. For each `k` in `0..3`, if `mask[k]==1`, target`[k] <= val[k]`. |
| `0x3` | `OUT` | `[8:7]` `dst`, `[6:5]` `pin`, `[4:0]` `cnt` | Shift `n` bits (`cnt==0` means `8`, else `cnt` in `1..8`) from `OSR` using `SHIFT_DIR_OUT`. `dst`: `00`=`OUT_VAL[pin]`, `01`=`X`, `10`=`Y`, `11`=`OUT_OE[pin]`. Decrements `OSR_CNT` (floor 0). For `dst=00/11`, last shifted bit drives the pin (use `cnt=1` for serial shifting). |
| `0x4` | `IN` | `[8:7]` `src`, `[6:5]` `00`, `[4:0]` `cnt` | Shift `n` bits (`cnt==0` means `8`, else `cnt` in `1..8`) into `ISR` using `SHIFT_DIR_IN`. `src`: `00`=`in0`, `01`=`in1`, `10`=`X`, `11`=`Y`. Increments `ISR_CNT` (cap 8). |
| `0x5` | `PUSH` | `[8]` `iffull`, `[7]` `blk`, `[6:5]` `src`, `[4:0]` `0` | Push byte from `src` (`00`=`ISR`, `01`=`CRC[7:0]`, `10`=`CRC[15:8]`, `11`=`X`) into `RX_FIFO`. If `iffull=1`, only executes when `ISR_CNT >= 8`. If FIFO full: `blk=1` stalls, `blk=0` drops write. When `src=ISR` and push succeeds, clears `ISR=0, ISR_CNT=0`. |
| `0x6` | `PULL` | `[8]` `ifempty`, `[7]` `blk`, `[6:5]` `dst`, `[4:0]` `0` | Pop byte from `TX_FIFO` into `dst` (`00`=`OSR`, `01`=`X`, `10`=`Y`, `11`=`OSR` without updating `OSR_CNT`). If `ifempty=1`, only executes when `OSR_CNT == 0`. If FIFO empty: `blk=1` stalls, `blk=0` loads `X` into `OSR` (sets `OSR_CNT=8` when `dst=00`). When `dst=00` and pull succeeds, sets `OSR_CNT=8`. |
| `0x7` | `JMP` | `[8:6]` `cond`, `[5:0]` `target` | Jump to `IMEM[target]` (`0..63`) if `cond` is true: `000`=always, `001`=`X==0`, `010`=`X--!=0` (post-decrement X unconditionally), `011`=`Y--!=0` (post-decrement Y unconditionally), `100`=`in0==1`, `101`=`in1==1`, `110`=`!TX_EMPTY`, `111`=`OSR_CNT!=0`. |
| `0x8` | `MOV` | `[8:6]` `dst`, `[5:3]` `src`, `[2:0]` `op` | Single-cycle register move with ALU op. `dst`: `000`=`X`, `001`=`Y`, `010`=`OSR`, `011`=`ISR`, `100`=`OUT_VAL`, `101`=`OUT_OE`, `110`=`OSR_CNT`, `111`=`ISR_CNT`. `src`: `000`=`X`, `001`=`Y`, `010`=`OSR`, `011`=`ISR`, `100`=`CRC_LO`, `101`=`CRC_HI`, `110`=`STATUS`, `111`=`0`. `op`: `000`=copy, `001`=invert (`~`), `010`=bit-rev8, `011`=dec (`-1`), `100`=inc (`+1`). Writing `OSR` sets `OSR_CNT=8`; writing `ISR` sets `ISR_CNT=0`. `STATUS = {tx_empty, tx_full, rx_empty, rx_full, in1, in0, sync_in, peer_sync}`. |
| `0x9` | `LDI` | `[8]` `dst`, `[7:0]` `imm8` | Load 8-bit immediate (`0..255`) into `X` (`dst=0`) or `Y` (`dst=1`). |
| `0xA` | `CRC` | `[8:7]` `op`, `[6:5]` `src`, `[4:0]` `0` | 1-cycle hardware CRC update. `op`: `00`=RESET (mode init), `01`=FEED_1BIT, `10`=FEED_8BIT, `11`=RESET_ZERO. `src` (1-bit): `00`=next `OSR` bit, `01`=next `ISR` bit, `10`=`in0`, `11`=`in1`. `src` (8-bit): `00`=`OSR`, `01`=`ISR`, `10`=`X`, `11`=`Y`. |
| `0xB` | `IRQ` | `[8:7]` `op`, `[6:0]` `0` | `00`=SET my `IRQ`, `01`=CLR my `IRQ`, `10`=PULSE `peer_sync` latch, `11`=WAIT & clear `peer_sync` latch. |

### Hardware CRC Modes (`LANE_CFG[5:4]`)

| `CRC_MODE` | Standard | Width | Polynomial | Init | Bit Order |
|------------|----------|-------|------------|------|-----------|
| `2'b00` | CRC-8 (SMBus/ATM) | 8 | `0x07` | `0x00` | MSB-first |
| `2'b01` | CRC-16-CCITT | 16 | `0x1021` | `0xFFFF` | MSB-first |
| `2'b10` | CRC-15/CAN | 15 | `0x4599` | `0x0000` | MSB-first |
| `2'b11` | CRC-8/MAXIM (1-Wire) | 8 | `0x31` (ref `0x8C`) | `0x00` | LSB-first (reflected) |

Check values on ASCII `"123456789"`:
- CRC-8: `0xF4`
- CRC-16-CCITT: `0x29B1`
- CRC-15/CAN: `0x059E`
- CRC-8/MAXIM: `0xA1`

### Shift Direction Semantics

- **LSB-first (`SHIFT_DIR = 0`):**
  - `OUT`: outputs `OSR[0]`, shifts `OSR <= {1'b0, OSR[7:1]}`.
  - `IN`: shifts `ISR <= {in_bit, ISR[7:1]}`.
- **MSB-first (`SHIFT_DIR = 1`):**
  - `OUT`: outputs `OSR[7]`, shifts `OSR <= {OSR[6:0], 1'b0}`.
  - `IN`: shifts `ISR <= {ISR[6:0], in_bit}`.

---

## 5. SPI Host Loader Protocol & Register Map

SPI Mode 0 (`CPOL=0, CPHA=0`), MSB-first, active-low `SPI_CS_N`:
- **Byte 0 (Command):** `[7]` = `RW` (`1`=Write, `0`=Read), `[6:0]` = `ADDR[6:0]`.
- **Subsequent bytes:** Data payload.
  - Registers `0x16`/`0x17` (`L0_IMEM_DATA_LO/HI`) and `0x26`/`0x27` (`L1_IMEM_DATA_LO/HI`) auto-toggle between `LO` and `HI` during burst writes, committing the 16-bit word on `HI` and auto-incrementing `IMEM_ADDR`.
  - FIFO addresses (`0x18`, `0x19`, `0x28`, `0x29`) stay fixed during burst transfers for high-speed streaming.
  - All other addresses auto-increment by 1 per byte.

### Global & Crossbar Registers (`0x00`–`0x0F`)

| Addr | Name | Access | Description |
|------|------|--------|-------------|
| `0x00` | `GLOBAL_CTRL` | R/W | `[0]` `L0_EN`, `[1]` `L1_EN`, `[2]` `L0_SOFT_RST`*, `[3]` `L1_SOFT_RST`*, `[4]` `L0_IRQ_CLR`*, `[5]` `L1_IRQ_CLR`*, `[6]` `L0_FIFO_CLR`*, `[7]` `L1_FIFO_CLR`* (*self-clearing pulse; each lane runs when `GLOBAL_CTRL[lane] \| LANE_CFG[0]`) |
| `0x01` | `FIFO_STATUS` | RO | `[0]` `L0_TX_FULL`, `[1]` `L0_TX_EMPTY`, `[2]` `L0_RX_FULL`, `[3]` `L0_RX_EMPTY`, `[4]` `L1_TX_FULL`, `[5]` `L1_TX_EMPTY`, `[6]` `L1_RX_FULL`, `[7]` `L1_RX_EMPTY` |
| `0x02` | `IRQ_STATUS` | RO | `[0]` `L0_IRQ`, `[1]` `L1_IRQ`, `[2]` `L0_EN`, `[3]` `L1_EN`, `[5:4]` `00`, `[7:6]` version `01` |
| `0x03` | `CHIP_ID` | RO | Fixed `0xA5` identification byte |
| `0x04` | `XBAR_OD_MASK` | R/W | `[7:0]` open-drain enable per `uio[7:0]` |
| `0x05` | `XBAR_SEL_1_0` | R/W | `[3:0]` `uio[0]`, `[7:4]` `uio[1]` |
| `0x06` | `XBAR_SEL_3_2` | R/W | `[3:0]` `uio[2]`, `[7:4]` `uio[3]` |
| `0x07` | `XBAR_SEL_5_4` | R/W | `[3:0]` `uio[4]`, `[7:4]` `uio[5]` |
| `0x08` | `XBAR_SEL_7_6` | R/W | `[3:0]` `uio[6]`, `[7:4]` `uio[7]` |

### Per-Lane Registers (Lane 0: `0x10`–`0x1F`, Lane 1: `0x20`–`0x2F`)

| Offset | Name | Access | Description |
|--------|------|--------|-------------|
| `+0x0` | `LANE_CFG` | R/W | `[0]` `EN`, `[1]` `SHIFT_DIR_OUT`, `[2]` `SHIFT_DIR_IN`, `[3]` `SYNC_BYPASS`, `[5:4]` `CRC_MODE`, `[6]` `IRQ_EN`, `[7]` reserved |
| `+0x1` | `IN_SEL` | R/W | `[3:0]` `in0` source, `[7:4]` `in1` source |
| `+0x2` | `DIV_INT_LO` | R/W | `DIV_INT[7:0]` |
| `+0x3` | `DIV_INT_HI` | R/W | `DIV_INT[15:8]` |
| `+0x4` | `DIV_FRAC` | R/W | `DIV_FRAC[7:0]` |
| `+0x5` | `IMEM_ADDR` | R/W | `[5:0]` word index `0..63` |
| `+0x6` | `IMEM_DATA_LO` | W | Staging low byte `[7:0]` of instruction word |
| `+0x7` | `IMEM_DATA_HI` | W | High byte `[15:8]`; commits `{HI, LO}` to `IMEM[IMEM_ADDR]` and auto-increments `IMEM_ADDR` |
| `+0x8` | `TX_FIFO` | WO | Push 1 byte into lane `TX_FIFO` (burst-safe) |
| `+0x9` | `RX_FIFO` | RO | Pop 1 byte from lane `RX_FIFO` (burst-safe) |
| `+0xA` | `CRC_LO` | RO | `CRC[7:0]` |
| `+0xB` | `CRC_HI` | RO | `CRC[15:8]` |
| `+0xC` | `PC` | RO | `[5:0]` current program counter |
| `+0xD` | `REG_X` | RO | Current `X` register |
| `+0xE` | `REG_Y` | RO | Current `Y` register |
| `+0xF` | `FIFO_LVL` | RO | `[3:0]` `TX_FIFO` count (`0..8`), `[7:4]` `RX_FIFO` count (`0..8`) |
