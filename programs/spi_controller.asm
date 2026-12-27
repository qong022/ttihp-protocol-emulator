; =============================================================================
; Full-Duplex SPI Mode 0 Controller (CPOL=0, CPHA=0, MSB-first)
;   uio[0] = SCLK (L0_0)
;   uio[1] = MOSI (L0_1)
;   uio[2] = CS_N (L0_2, active low)
;   uio[3] = MISO (input selected as in0=UIO3)
;
; Clocking at 50 MHz:
;   div_int = 3 => 16.67 MHz tick; 5 ticks/bit => 3.33 MHz SPI SCLK
; =============================================================================

.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1, uio2=L0_2, uio3=HIZ

.lane 0
  .div 3, 0
  .cfg shift_out=MSB, shift_in=MSB, sync_bypass=1, irq_en=1
  .in  in0=UIO3, in1=UIO0
  SET val, 0x7, 0x4       ; preload idle (SCLK=0, MOSI=0, CS_N=1) glitch-free
  SET oe,  0x7, 0x7       ; enable SCLK, MOSI, CS_N outputs
spi_next:
  PULL blk osr            ; wait for host TX byte
  SET val, 0x4, 0x0 [1]   ; assert CS_N low (2 ticks setup)
  LDI X, 7                ; 8 bits (7..0)
spi_bit:
  OUT pin1, 1             ; drive MOSI while SCLK=0 (1 tick setup)
  SET val, 0x1, 0x1       ; rising edge: slave samples MOSI
  IN  in0, 1              ; sample MISO on SCLK high (Mode 0)
  SET val, 0x1, 0x0       ; falling edge: slave advances next MISO bit
  JMP X--, spi_bit
  SET val, 0x4, 0x4 [1]   ; deassert CS_N high
  PUSH isr                ; push received MISO byte to host RX FIFO
  IRQ set                 ; notify host frame completed
  JMP spi_next
