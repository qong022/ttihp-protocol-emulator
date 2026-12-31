; ws2811_400k: WS2811 400 kHz low-speed RGB LED exact timing @ 60 MHz (div=15)
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 15, 0
  .cfg shift_out=MSB, sync_bypass=1
  SET val, 0x01, 0x00
  SET oe,  0x01, 0x01
  LDI X, 7
led_lp:
  SET val, 0x01, 0x01 [2]
  SET val, 0x01, 0x00 [5]
  JMP X--, led_lp
done:
  JMP done
