; fx2la_rle_analyzer: 60 MHz (16.67 ns/sample) autonomous RLE capture into 1024x16 Tape SRAM
.xbar uio0=L0_0
.owner uio0=L0, uio1=TAPE
.tape mode=CAPTURE_RLE, arm=1, div=0
.lane 0
  .div 1, 0
  SET oe,  0x1, 0x1
  SET val, 0x1, 0x0 [4]
  SET val, 0x1, 0x1 [4]
  SET val, 0x1, 0x0 [4]
  SET val, 0x1, 0x1 [4]
  IRQ set
done:
  JMP done
