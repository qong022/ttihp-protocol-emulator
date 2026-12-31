; rmii_100m_hdr_match: 100 Mb/s RMII Ethernet early header match @ 60 MHz (digital model)
; Raises IRQ immediately on matched header byte 0xA5, contrasting w/ eth_10baset_rx_fcs CRC-32.
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1
.lane 0
  .div 1, 0
  .cfg shift_out=LSB, shift_in=LSB, irq_en=1
  SET oe, 0x03, 0x03
  PULL blk osr
  MOV isr, osr
  PUSH isr
  IRQ set
done:
  JMP done
