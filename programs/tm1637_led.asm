; tm1637_led: TM1637 7-seg 2-wire OD LED driver @ 60 MHz
.xbar od_mask=0x03, uio0=L0_0, uio1=L0_1
.lane 0
  .div 30, 0
  .cfg shift_out=MSB
  SET oe, 0x03, 0x00
  LDI X, 7
lp:
  SET val, 0x02, 0x00 [2]
  SET val, 0x02, 0x00 [2]
  JMP X--, lp
done:
  JMP done
