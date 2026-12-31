; pwm_deadtime: Complementary H/L half-bridge PWM with guaranteed dead-time @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1
.lane 0
  .div 1, 0
  .cfg shift_out=LSB
  SET val, 0x03, 0x00
  SET oe,  0x03, 0x03
pwm_lp:
  SET val, 0x03, 0x01 [4]    ; H=1, L=0
  SET val, 0x03, 0x00 [1]    ; dead-time: H=0, L=0 (zero shoot-through!)
  SET val, 0x03, 0x02 [4]    ; H=0, L=1
  SET val, 0x03, 0x00 [1]    ; dead-time: H=0, L=0
  JMP pwm_lp
