; tformat_tamagawa: Tamagawa T-Format 2.5 Mbit/s encoder @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1
.lane 0
  .div 3, 0
  .cfg shift_out=MSB, shift_in=MSB, crc=CRC8
  SET oe, 0x03, 0x03
  LDI X, 15
clk_lp:
  SET val, 0x02, 0x02 [1]
  SET val, 0x02, 0x00 [1]
  JMP X--, clk_lp
done:
  JMP done
