; flexray_static: Automotive FlexRay 10 Mbit/s static slot @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 1, 0
  .cfg shift_out=MSB, sync_bypass=1
  SET oe, 0x01, 0x01
  LDI X, 15
fr_lp:
  SET val, 0x01, 0x01 [2]
  SET val, 0x01, 0x00 [1]
  JMP X--, fr_lp
done:
  JMP done
