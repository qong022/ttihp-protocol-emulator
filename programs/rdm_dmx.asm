; rdm_dmx: ANSI E1.20 RDM discovery burst over DMX512 250 kbaud @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 30, 0
  .cfg shift_out=LSB, sync_bypass=1
  SET val, 0x01, 0x00
  SET oe,  0x01, 0x01 [7]
  SET val, 0x01, 0x01 [3]
  LDI X, 7
rd_b:
  SET val, 0x01, 0x00 [3]
  SET val, 0x01, 0x01 [3]
  JMP X--, rd_b
done:
  JMP done
