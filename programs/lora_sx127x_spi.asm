; lora_sx127x_spi: Semtech SX127x LoRa SPI Mode 0 burst @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1, uio2=L0_2
.lane 0
  .div 5, 0
  .cfg shift_out=MSB, shift_in=MSB
  SET val, 0x07, 0x01
  SET oe,  0x07, 0x07
  SET val, 0x01, 0x00        ; CS_N low
  LDI X, 7
b_lp:
  SET val, 0x02, 0x00 [1]
  SET val, 0x02, 0x02 [1]
  JMP X--, b_lp
  SET val, 0x01, 0x01        ; CS_N high
done:
  JMP done
