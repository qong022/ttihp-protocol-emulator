; =============================================================================
; SPI Mode 0 Target / Slave (CPOL=0, CPHA=0, MSB-first)
;   uio[0]   = SCLK (in0 = UIO0)
;   uio[1]   = MOSI (in1 = UIO1)
;   ui_in[5] = CS_N (SYNC_IN, active low)
;   uio[3]   = MISO (L0_3, tri-stated when CS_N is high)
;
; Clocking at 60 MHz:
;   div_int = 1, div_frac = 0 => 60 MHz edge response (supports multi-MHz masters)
; =============================================================================

.xbar od_mask=0x00, uio0=HIZ, uio1=HIZ, uio2=HIZ, uio3=L0_3

.lane 0
  .div 1, 0
  .cfg shift_out=MSB, shift_in=MSB, sync_bypass=1, irq_en=1
  .in  in0=UIO0, in1=UIO1
  SET oe, 0x8, 0x0        ; MISO Hi-Z when idle

frame_loop:
  PULL blk osr            ; preload TX response byte before CS_N drops
  OUT pin3, 1             ; drive MSB onto pin3 latch before enabling OE
  WAIT 0, sync, level     ; wait for external CS_N active low
  SET oe, 0x8, 0x8        ; enable MISO driver (MSB already valid!)
  LDI X, 7                ; 8 bits (7..0)

bit_loop:
  WAIT 1, in0, edge       ; Mode 0 rising edge: sample MOSI
  IN   in1, 1
  WAIT 0, in0, edge       ; Mode 0 falling edge: shift out next MISO bit
  OUT  pin3, 1
  JMP  X--, bit_loop

  WAIT 1, sync, level     ; wait for CS_N deassert
  SET oe, 0x8, 0x0        ; tri-state MISO cleanly
  PUSH isr                ; push captured MOSI byte to host RX FIFO
  IRQ set                 ; notify host frame complete
  JMP frame_loop
