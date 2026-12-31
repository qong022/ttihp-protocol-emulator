; jtag_idcode: MPSSE-style JTAG TAP reset -> Shift-DR IDCODE scan (TCK=uio0, TMS=uio1, TDI=uio2, TDO=uio3)
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1, uio2=L0_2
.lane 0
  .div 5, 0
  .cfg shift_out=LSB, shift_in=LSB, sync_bypass=1
  .in in0=UIO3
  SET val, 0x7, 0x2
  SET oe,  0x7, 0x7 [1]
  LDI X, 4
rst_tap:
  SET val, 0x1, 0x1 [1]
  SET val, 0x1, 0x0 [1]
  JMP X--, rst_tap
  SET val, 0x2, 0x0       ; TMS=0 -> Run-Test/Idle
  SET val, 0x1, 0x1 [1]
  SET val, 0x1, 0x0
  SET val, 0x2, 0x2       ; TMS=1 -> Select-DR-Scan
  SET val, 0x1, 0x1 [1]
  SET val, 0x1, 0x0
  SET val, 0x2, 0x0       ; TMS=0 -> Capture-DR
  SET val, 0x1, 0x1 [1]
  SET val, 0x1, 0x0
  SET val, 0x1, 0x1 [1]   ; TMS=0 -> Shift-DR (TDO updates on falling edge)
  SET val, 0x1, 0x0
  LDI Y, 3
byte_loop:
  LDI X, 7
shift_loop:
  IN in0, 1
  SET val, 0x1, 0x1 [1]
  SET val, 0x1, 0x0 [1]
  JMP X--, shift_loop
  PUSH isr
  JMP Y--, byte_loop
  IRQ set
done:
  JMP done
