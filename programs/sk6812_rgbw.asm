; sk6812_rgbw: 32-bit SK6812 RGBW LED timing @ 60 MHz (18/36/75 cyc)
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 3, 0
  .cfg shift_out=MSB, sync_bypass=1
  SET val, 0x1, 0x0
  SET oe,  0x1, 0x1
  LDI Y, 3
byte_loop:
  PULL blk osr
  LDI X, 7
bit_loop:
  OUT y, 1
  SET val, 0x1, 0x1 [5]
  JMP X--, bit_next
bit_next:
  OUT pin0, 1 [5]
  SET val, 0x1, 0x0 [7]
  JMP Y--, byte_loop
  IRQ set
done:
  JMP done
