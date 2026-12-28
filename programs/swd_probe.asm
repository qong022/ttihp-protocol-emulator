; swd_probe: ARM Serial Wire Debug request header (SWCLK=uio0, SWDIO=uio1 OD)
.xbar od_mask=0x02, uio0=L0_0, uio1=L0_1
.lane 0
  .div 6, 0
  .cfg shift_out=LSB, shift_in=LSB, sync_bypass=1
  .in in0=UIO1
  SET val, 0x3, 0x2
  SET oe,  0x3, 0x3
  PULL blk osr
  LDI X, 7
hdr:
  OUT pin1, 1 [1]
  SET val, 0x1, 0x1 [1]
  SET val, 0x1, 0x0
  JMP X--, hdr
  SET val, 0x2, 0x2
  LDI X, 2
ack_loop:
  SET val, 0x1, 0x1
  IN in0, 1
  SET val, 0x1, 0x0
  JMP X--, ack_loop
  PUSH isr
  IRQ set
done:
  JMP done
