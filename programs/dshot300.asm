; dshot300: Digital ESC PWM throttle protocol @ 60 MHz (div=12)
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 12, 0
  .cfg shift_out=MSB, sync_bypass=1
  SET val, 0x01, 0x00
  SET oe,  0x01, 0x01
  LDI X, 15
bit_loop:
  SET val, 0x01, 0x01 [5]
  SET val, 0x01, 0x00 [5]
  JMP X--, bit_loop
done:
  JMP done
