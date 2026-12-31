; ads1115_i2c: TI ADS1115 16-bit I2C ADC OD start @ 60 MHz
.xbar od_mask=0x03, uio0=L0_0, uio1=L0_1
.lane 0
  .div 37, 0
  .cfg shift_out=MSB
  SET oe, 0x03, 0x00
  LDI X, 7
lp:
  SET val, 0x02, 0x00 [2]
  SET val, 0x02, 0x00 [2]
  JMP X--, lp
done:
  JMP done
