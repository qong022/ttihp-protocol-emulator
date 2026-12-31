; dht11_sensor: DHT11 humidity/temp 1-wire OD start @ 60 MHz
.xbar od_mask=0x01, uio0=L0_0, uio1=L0_1
.lane 0
  .div 60, 0
  .cfg shift_out=MSB
  SET oe, 0x03, 0x00
  LDI X, 7
lp:
  SET val, 0x02, 0x00 [2]
  SET val, 0x02, 0x00 [2]
  JMP X--, lp
done:
  JMP done
