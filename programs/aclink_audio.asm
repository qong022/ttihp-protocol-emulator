; aclink_audio: AC'97 AC-Link 12.288 MHz-class TDM sync+SDATA @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1, uio2=L0_2
.lane 0
  .div 5, 0
  .cfg shift_out=MSB
  SET oe, 0x07, 0x07
  SET val, 0x04, 0x04        ; SYNC/FS high
  LDI X, 7
lp:
  SET val, 0x02, 0x02 [1]
  SET val, 0x02, 0x00 [1]
  JMP X--, lp
  SET val, 0x04, 0x00
done:
  JMP done
