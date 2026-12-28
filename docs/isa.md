# ISA & Register Map Reference — Protocol Synthesis Engine (`v3-peak`)

> **Unfabricated ASIC Notice:** Hardware described below is unfabricated RTL verified in simulation, formal definitions, and Lean 4.16.0 proofs.

## 1. Instruction Format (16-Bit Fixed Width, 512 Words / Lane)

Each lane fetches 16-bit instructions from its dedicated `RM_IHPSG13_1P_512x16_c2_bm_bist` SRAM (`u_sram_l0` / `u_sram_l1`):

```text
[15:12]  OPCODE (4 bits, 0x0–0xF)
[11:9]   DELAY  (3 bits, 0–7 extra ticks after execution)
[8:0]    OPERAND (9 bits, opcode-specific)
```

### Timing Contract
- Sequential instructions and inline delays: **1.0 CPI** (+ `DELAY` ticks).
- Tight loops (1–5 instructions matching the 4-entry loop history buffer `h_pc0..3`): **0 fetch bubbles**.
- Cold taken `JMP`/`JMP9` (miss in history buffer) or lane start (`0 → 1`): **exact 2-cycle fetch bubble** (deterministic, zero jitter).

## 2. Complete 16-Opcode Table (`0x0`–`0xF`)

| Opcode | Mnemonic | `op[8:0]` Encoding | Semantics |
| --- | --- | --- | --- |
| `0x0` | `NOP` | ignored | Wait `1 + delay` ticks |
| `0x1` | `WAIT` | `[8]` pol, `[7:6]` src (`0`=in0, `1`=in1, `2`=sync_in, `3`=peer_irq), `[5]` edge | Stall until pin/edge condition holds |
| `0x2` | `SET` | `[8]` sel (`0`=val, `1`=oe), `[7:4]` mask, `[3:0]` bits | Masked update of `out_val[3:0]` or `out_oe[3:0]` |
| `0x3` | `OUT` | `[8:7]` dst (`0`=val, `1`=X, `2`=Y, `3`=oe), `[6:5]` pin, `[4:0]` count (`0`→8) | Shift 1–8 bits out of `OSR` |
| `0x4` | `IN` | `[8:7]` src (`0`=in0, `1`=in1, `2`=X, `3`=Y), `[4:0]` count (`0`→8) | Shift 1–8 bits into `ISR` |
| `0x5` | `PUSH` | `[8]` if_full, `[7]` blk, `[6:5]` src (`0`=ISR, `1`=CRC[7:0], `2`=CRC[15:8], `3`=X) | Push byte to RX FIFO (clears `ISR` when src=0) |
| `0x6` | `PULL` | `[8]` if_empty, `[7]` blk, `[6:5]` dst (`0`=OSR, `1`=X, `2`=Y) | Pull byte from TX FIFO (falls back to `X` if non-blocking empty) |
| `0x7` | `JMP` | `[8:6]` cond (`0`=always, `1`=X==0, `2`=X--, `3`=Y--, `4`=in0, `5`=in1, `6`=!tx_empty, `7`=osr_cnt!=0), `[5:0]` addr | 6-bit jump (`0..63`) |
| `0x8` | `MOV` | `[8:6]` dst (`X,Y,OSR,ISR,val,oe,osr_cnt,isr_cnt`), `[5:3]` src (`X,Y,OSR,ISR,CRC0,CRC1,STATUS,0`), `[2:0]` alu (`copy,inv,bitrev,dec,inc`) | Single-cycle register move/ALU |
| `0x9` | `LDI` | `[8]` dst (`0`=X, `1`=Y), `[7:0]` imm | Load 8-bit immediate |
| `0xA` | `CRC` | `[8:7]` op (init/bit/byte), `[6:5]` src (`0`=OSR, `1`=ISR, `2`=in0/X, `3`=in1/Y) | 1-cycle 7-mode CRC update |
| `0xB` | `IRQ` | `[8:7]` (`0`=set, `1`=clr, `2`=sync_pulse, `3`=wait_sync) | IRQ / registered inter-lane sync |
| `0xC` | `LCODE` | `[8:6]` sub-op: `0`=RESET, `1`=NRZI_TX (or LCT_TX if `lct_en`), `2`=NRZI_RX (or LCT_RX if `lct_en`), `3`=MANCH_TX, `4`=MANCH_RX, `5`=STAT→X, `6`=explicit LCT_TX, `7`=explicit LCT_RX; `[5]` stuff/pol, `[4]` diff pair, `[1:0]` pin | Hardware line coding / bit-stuffing / `LCT` FSM |
| `0xD` | `TS` | `[8:6]` sub-op: `0`=cap now, `1`=wait+cap, `2`=push lo, `3`=push hi, `4–6`=delta ops, `7`=load `wait_at_target` | 16-bit 60 MHz timestamping & `WAIT_AT` target |
| `0xE` | `JMP9` | `[8:0]` target (`0..511`) | Unconditional 9-bit jump across full 512-word SRAM |
| `0xF` | `EXT` | Extended sub-ops: `WAIT_AT_TIME`, `WAIT_AT_EDGE`, `WAIT_REFLEX`, `LCT_RST`, `WAIT_AT_ADD`, `PUSH_CRC_B2`, `PUSH_CRC_B3`, `LCT_STAT` | Scheduled waits, Reflex wait, CRC-32 bytes 2–3, `LCT` control |

`STATUS` byte (`MOV src=6`): `{tx_empty, tx_full, rx_empty, rx_full, in1, in0, sync_in, peer_sync_latch}`.

## 3. 7-Mode Hardware CRC Engine (`src/crc_unit.v`)

Selected per lane via `crc_mode = {L*_CFG[7], L*_CFG[5:4]}`:

| `crc_mode` | Standard | Init | Raw `crc_match` Residual |
| --- | --- | --- | --- |
| `3'b000` | CRC-8 | `0x00` | `0x00` |
| `3'b001` | CRC-16-CCITT | `0xFFFF` | `0x0000` |
| `3'b010` | CRC-15 / CAN | `0x0000` | `0x0000` |
| `3'b011` | CRC-8 / MAXIM | `0x00` | `0x00` |
| `3'b100` | CRC-5 / USB | `0x1F` | **`0x06`** *(corrected from `0x0C` after Lean 4 proof)* |
| `3'b101` | CRC-16 / USB | `0xFFFF` | `0xB001` |
| `3'b110` | **IEEE 802.3 CRC-32** (`0xEDB88320`) | `0xFFFFFFFF` | **`0xDEBB20E3`** *(corrected from `~0xDEBB20E3 = 0x2144DF1C`)* |

## 4. `LCT` Entry Format (64 Bytes / Lane)

Each lane holds a **16-state × 2-symbol TX table** (`ptr 0..31`) and **16-state × 2-symbol RX table** (`ptr 32..63`), indexed by `{state[3:0], sym}`:
- **TX byte:** `{next_state[3:0], out_bit1, out_bit0, out_len_is_2, consume_in_bit}`
- **RX byte:** `{next_state[3:0], data_bit, data_valid, err_flag, reserved}`

Writes to `LCT_DATA` (`0x37` / `0x3D`) are blocked while the lane is running and set `CONFIG_ERR[6]` / `[7]`. Reset initializes all entries to transparent NRZ-L.

## 5. SPI Host Loader Frame Protocol & Complete MMIO Register Map (`0x00`–`0x5D`)

- **SPI Mode 0** (`ui_in[0]=CS_N`, `ui_in[1]=SCLK`, `ui_in[2]=MOSI`, `uo_out[0]=MISO`).
- **Startup contract:** Hold `CS_N` high for **≥8 `clk` cycles** after `rst_sync_n` rises (`host_ready` = `IRQ_STATUS[5]` = `0x3F[7]`). Writes while `!host_ready` are dropped; rising `CS_N` aborts any partial frame with zero spurious writes.
- **Header byte:** `[7]` RW (`1`=write, `0`=read), `[6:0]` address.
- **Burst addressing:** `0x16↔0x17`, `0x26↔0x27`, `0x55↔0x56` toggle (16-bit word bursts); `0x18`, `0x19`, `0x28`, `0x29`, `0x37`, `0x3D` stay fixed; all others auto-increment.
- **Read pipeline:** `spi_loader.v` reloads `tx_shift` 4 `clk` cycles (`rd_reload_pipe[3]`) after pop/advance so both FIFO and `u_sram_tape` prefetch settle.

| Addr | Name | R/W | Reset | Description |
| --- | --- | --- | --- | --- |
| `0x00` | `GLOBAL_EN` | RW | `0x00` | `[1:0]` global lane run bits (`l*_run = global_en[i] \| l*_cfg[0]`) |
| `0x01` | `FIFO_STATUS` | R | — | `{l1_rx_e,f,tx_e,f, l0_rx_e,f,tx_e,f}` |
| `0x02` | `IRQ_STATUS` | R | — | `{2'b11, host_ready, tape_full, l1_run, l0_run, l1_irq, l0_irq}` |
| `0x03` | `CHIP_ID` | R | `0xA6` | `v3-peak` discriminator (`v2-submitted` was `0xA5`) |
| `0x04` | `OD_MASK` | RW | `0x00` | Open-drain mask for `uio[7:0]` (forces `pad_out[i]=0` when `1`) |
| `0x05–0x08` | `XBAR_SEL[0..3]` | RW | `0x76543210` | Eight 4-bit selectors mapping signals onto `uio[7:0]` |
| `0x09–0x0A` | `SYS_TIMER` | R | `0x0000` | 16-bit 60 MHz free-running timer (`lo`, `hi`) |
| `0x0B` | `CMD_STROBE` | W1P | `0x00` | `[0]` L0 soft_rst, `[1]` L1 soft_rst, `[2]` L0 irq_clr, `[3]` L1 irq_clr, `[4]` L0 fifo_clr, `[5]` L1 fifo_clr, `[6]` tape_clr, `[7]` fifo_fault_clr |
| `0x0C` | `CONFIG_ERR` | R/W1C | `0x00` | `[0]` L0 IMEM wr-while-run, `[1]` L1 IMEM wr-while-run, `[2]` tape err, `[3]` `FJOIN` chg-while-run, `[4]` `PIN_OWNER` clash, `[5]` FIFO ovf/uvf, `[6]` L0 bad op/LCT wr, `[7]` L1 bad op/LCT wr |
| `0x0D–0x0E` | `PIN_OWNER` | RW | `0xAA55` | 2 bits/pin (`00`=free, `01`=L0, `10`=L1, `11`=Tape/Host) |
| `0x10 / 0x20` | `L0/L1_CFG` | RW | `0x40` | `[0]` run, `[1]` out_msb, `[2]` in_msb, `[3]` sync_bypass, `[5:4]` crc_mode[1:0], `[6]` irq_en, `[7]` crc_mode[2] |
| `0x11 / 0x21` | `L0/L1_IN_SEL` | RW | `0x10/0x54` | `[3:0]` in0 sel, `[7:4]` in1 sel |
| `0x12–0x14` / `0x22–0x24` | `L0/L1_DIV` | RW | `1, 0` | 16-bit `div_int` (`lo, hi`) + 8-bit `div_frac` |
| `0x15 / 0x25` | `L0/L1_IMEM_ADDR_LO` | RW | `0x00` | IMEM pointer `[7:0]` |
| `0x16–0x17` / `0x26–0x27` | `L0/L1_IMEM_LO/HI` | W | — | Staging low byte + write high byte & auto-increment |
| `0x18 / 0x28` | `L0/L1_TX_DATA` | W | — | Push TX FIFO (fixed burst addr) |
| `0x19 / 0x29` | `L0/L1_RX_DATA` | R | — | Peek-then-pop RX FIFO (fixed burst addr) |
| `0x1A–0x1B` / `0x2A–0x2B` | `L0/L1_CRC_LO/HI` | R | — | `crc_reg[15:0]` |
| `0x1C / 0x2C` | `L0/L1_PC_LO` | R | `0x00` | `pc[7:0]` |
| `0x1D–0x1E` / `0x2D–0x2E` | `L0/L1_X / Y` | R | `0x00` | Scratch registers |
| `0x1F / 0x2F` | `L0/L1_FCNT` | R | `0x00` | `{rx_cnt[3:0], tx_cnt[3:0]}` |
| `0x30 / 0x31` | `L0/L1_IMEM_ADDR_HI` | RW | `0x00` | `[0]` IMEM pointer bit `[8]` (512 words) |
| `0x32 / 0x33` | `L0/L1_STATE` | R | — | `{stalled, wait_at_act, fjoin_rx, fjoin_tx, cdr_en, lct_en, ir_valid, pc[8]}` |
| `0x34 / 0x35` | `L0/L1_CFG2` | RW | `0x00` | `[0]` `lct_en`, `[1]` `cdr_en`, `[2]` `fjoin_tx`, `[3]` `fjoin_rx` (`[3:2]` locked while running) |
| `0x36 / 0x3C` | `L0/L1_LCT_PTR` | RW | `0x00` | `[5:0]` pointer (`0..63`) |
| `0x37 / 0x3D` | `L0/L1_LCT_DATA` | RW | — | Auto-increment `LCT` LUT byte (blocked while running) |
| `0x38–0x3B` | `MAGIC_ID` | R | `0x50,45,33,00` | ASCII `"PE3\0"` (`0x50453300`) |
| `0x3E` | `FIFO_FAULTS` | R | `0x00` | `{l1_rx_uvf,ovf,tx_uvf,ovf, l0_rx_uvf,ovf,tx_uvf,ovf}` |
| `0x3F` | `HOST_STATUS` | R | — | `{host_ready, 3'b000, cs_high_cnt[3:0]}` |
| `0x40–0x43` / `0x44–0x47` | `L0/L1_CRC32` | R | — | Full 32-bit CRC register (`B0..B3`) |
| `0x48–0x4B` | `FCNT5` | R | `0x00` | Exact 5-bit counts (`0..16`) for `FJOIN` mode (`l0_tx, l0_rx, l1_tx, l1_rx`) |
| `0x4C–0x4D` | `REFLEX_CFG0/1` | RW | `0x00` | 0-cycle Reflex trigger source selects (lanes + Tape start/stop) |
| `0x4E–0x4F` / `0x50–0x51` | `L0/L1_WAIT_AT` | RW | `0x0000` | 16-bit scheduled timer target (`lo, hi`) |
| `0x52` | `TAPE_CTRL` | RW | `0x00` | `[1:0]` mode (`00`=HOST_RW, `01`=CAPTURE_RLE, `10`=REPLAY), `[2]` arm, `[3]` wrap |
| `0x53–0x54` | `TAPE_PTR` | RW | `0x0000` | Read returns `{tape_full, tape_active, arm, 3'b0, ptr[9:8]}` on `0x54` |
| `0x55–0x56` | `TAPE_DATA_LO/HI` | RW | — | 16-bit burst access (`HOST_RW`, prefetches on `0x53`/`0x54` & advance) |
| `0x57` | `TAPE_DIV` | RW | `0x00` | Replay / capture clock divider |
| `0x58–0x59` | `TAPE_LAST_ADDR` | R | `0x0000` | Last captured 10-bit word address |
| `0x5A–0x5D` | `L0/L1_TS_CAP` | R | `0x0000` | Last captured 16-bit timestamp (`lo, hi`) |
