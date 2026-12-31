; ibutton_ds1990: Dallas iButton DS1990A OD ROM ID @ 60 MHz
.xbar od_mask=0x01, uio0=L0_0, uio1=L0_1
.lane 0
  .div 12, 0
  .cfg shift_out=LSB, crc=CRC8_MAXIM
  
  SET oe, 0x03, 0x00
  LDI X, 7
lp:
  SET val, 0x01, 0x00 [2]
  SET val, 0x01, 0x00 [2]
  JMP X--, lp
done:
  JMP done
