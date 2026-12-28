; bridge_uart_to_spi: Autonomous L0 UART RX -> 0-cycle Reflex -> L1 SPI TX translator
.xbar od_mask=0x00, uio0=L0_0, uio4=L1_0, uio5=L1_1
.reflex l1_src=L0_IRQ, l1_ts=1
.lane 0
  .div 8, 0
  .cfg shift_in=LSB, sync_bypass=1
  .in in0=UIO2
  PULL blk osr
  MOV ISR, OSR
  PUSH isr
  IRQ set
done0:
  JMP done0
.lane 1
  .div 4, 0
  .cfg shift_out=MSB, sync_bypass=1
  SET oe, 0x3, 0x3
  WAIT_REFLEX
  PULL blk osr
  LDI X, 7
tx_s:
  OUT pin1, 1
  SET val, 0x1, 0x1
  SET val, 0x1, 0x0
  JMP X--, tx_s
  IRQ set
done1:
  JMP done1
