; uart_autobaud_ts: 60 MHz TS edge-delta autobaud estimator @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 1, 0
  .cfg shift_in=LSB, irq_en=1
  .in in0=UIO0
  SET oe, 0x01, 0x00
  TS cap
  TS push_lo
  TS push_hi
  IRQ set
done:
  JMP done
