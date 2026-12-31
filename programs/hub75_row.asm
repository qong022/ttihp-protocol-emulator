; hub75_row: HUB75 LED matrix shift/latch/OE row strobe @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1, uio2=L0_2, uio3=L0_3
.lane 0
  .div 4, 0
  .cfg shift_out=MSB
  SET oe, 0x0F, 0x0F
  SET val, 0x0F, 0x04        ; OE_N high (blank)
  LDI X, 7
shift_lp:
  SET val, 0x01, 0x01 [1]
  SET val, 0x01, 0x00 [1]
  JMP X--, shift_lp
  SET val, 0x02, 0x02 [1]    ; LAT pulse
  SET val, 0x02, 0x00
  SET val, 0x04, 0x00        ; OE_N low (display)
done:
  JMP done
