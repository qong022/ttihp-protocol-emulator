; spdif_aes3: Consumer S/PDIF AES3 biphase-mark audio framing (LCT) @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 10, 0
  .cfg shift_out=LSB
  .lct biphase_mark
  SET oe, 0x01, 0x01
  LDI X, 7
sp_b:
  SET val, 0x01, 0x01 [1]
  SET val, 0x01, 0x00 [1]
  JMP X--, sp_b
done:
  JMP done
