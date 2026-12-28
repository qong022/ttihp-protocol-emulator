; IEEE 802.3 10BASE-T TX + RX preamble/FCS CRC-32 checker (6 clk/bit exact @ 60 MHz)
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1
.lane 0
  .div 1, 0
  .cfg shift_out=LSB, crc=CRC32, sync_bypass=1
  LCODE reset, 0
  CRC reset
  SET val, 0x3, 0x0
  SET oe,  0x3, 0x3
  PULL blk osr
  CRC byte osr
bit_loop:
  LCODE manch_tx, ieee, diff [2]
  LCODE manch_tx, ieee, diff
  PULL ifempty blk osr
  JMP bit_loop
.lane 1
  .div 1, 0
  .cfg shift_in=LSB, crc=CRC32, sync_bypass=1
  .in in0=L0_LOOP
  CRC reset
  PULL blk osr
  CRC byte osr
  PULL blk osr
  CRC byte osr
  PULL blk osr
  CRC byte osr
  PULL blk osr
  CRC byte osr
  PULL blk osr
  CRC byte osr
  PUSH crc_lo
  PUSH crc_hi
  PUSH_CRC_B2
  PUSH_CRC_B3
done1:
  JMP done1
