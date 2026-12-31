; irda_sir: IrDA SIR 115200 3/16-width optical pulse modulation @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 65, 27
  .cfg shift_out=LSB, sync_bypass=1
  SET val, 0x01, 0x00
  SET oe,  0x01, 0x01
  SET val, 0x01, 0x01 [1]
  SET val, 0x01, 0x00 [5]
  LDI X, 7
ir_b:
  SET val, 0x01, 0x01 [1]
  SET val, 0x01, 0x00 [5]
  JMP X--, ir_b
done:
  JMP done
