; =============================================================================
; I2C Controller (400 kHz Fast-Mode, Open-Drain)
;   uio[0] = SCL (L0_0, open-drain)
;   uio[1] = SDA (L0_1, open-drain)
;
; Clocking at 60 MHz:
;   4 ticks/bit => 1.6 MHz tick rate
;   60,000,000 / 1,600,000 = 37.5 => div_int = 37, div_frac = 128 (0.000% err)
;
; Transaction sequence (3 bytes from host TX FIFO: [addr_w, data_w, addr_r]):
;   START -> addr_w -> ACK -> data_w -> ACK -> rSTART -> addr_r -> ACK
;         -> read byte -> NACK -> STOP -> IRQ
;
; Host RX FIFO receives 4 bytes: [ack_addr_w, ack_data_w, ack_addr_r, read_byte]
;   (ACK bytes are 0x00 for ACK, 0x01 for NACK.)
; =============================================================================

.xbar od_mask=0x03, uio0=L0_0, uio1=L0_1

.lane 0
  .div 37, 128
  .cfg shift_out=MSB, shift_in=MSB, sync_bypass=0, irq_en=1
  .in  in0=UIO1, in1=UIO0

  ; Idle bus: preload released state BEFORE enabling open-drain drivers
  SET val, 0x3, 0x3
  SET oe,  0x3, 0x3 [2]

  ; Wait for slave address (write)
  PULL blk osr

  ; START condition: SDA falling while SCL high
  SET val, 0x2, 0x0 [1]
  SET val, 0x1, 0x0 [1]

  ; --- Transmit byte 1: addr_w ---
  LDI X, 7
tx1_bit:
  OUT pin1, 1
  SET val, 0x1, 0x1 [1]
  SET val, 0x1, 0x0
  JMP X--, tx1_bit
  ; Sample ACK1
  SET val, 0x2, 0x2       ; release SDA
  SET val, 0x1, 0x1       ; SCL high
  IN  in0, 1              ; sample SDA (0=ACK, 1=NACK)
  SET val, 0x1, 0x0       ; SCL low
  PUSH isr

  ; --- Transmit byte 2: data_w ---
  PULL blk osr
  LDI X, 7
tx2_bit:
  OUT pin1, 1
  SET val, 0x1, 0x1 [1]
  SET val, 0x1, 0x0
  JMP X--, tx2_bit
  ; Sample ACK2
  SET val, 0x2, 0x2
  SET val, 0x1, 0x1
  IN  in0, 1
  SET val, 0x1, 0x0
  PUSH isr

  ; --- Repeated START ---
  SET val, 0x2, 0x2       ; release SDA high
  SET val, 0x1, 0x1 [1]   ; release SCL high
  SET val, 0x2, 0x0 [1]   ; SDA falling while SCL high
  SET val, 0x1, 0x0 [1]   ; SCL low

  ; --- Transmit byte 3: addr_r ---
  PULL blk osr
  LDI X, 7
tx3_bit:
  OUT pin1, 1
  SET val, 0x1, 0x1 [1]
  SET val, 0x1, 0x0
  JMP X--, tx3_bit
  ; Sample ACK3
  SET val, 0x2, 0x2
  SET val, 0x1, 0x1
  IN  in0, 1
  SET val, 0x1, 0x0
  PUSH isr

  ; --- Read 1 byte from target ---
  SET val, 0x2, 0x2       ; release SDA for target drive
  LDI X, 7
rd_bit:
  SET val, 0x1, 0x1       ; SCL high
  IN  in0, 1              ; sample SDA MSB-first
  SET val, 0x1, 0x0       ; SCL low
  JMP X--, rd_bit
  PUSH isr

  ; Send NACK (SDA released high)
  SET val, 0x2, 0x2
  SET val, 0x1, 0x1 [1]
  SET val, 0x1, 0x0

  ; --- STOP condition: SDA rising while SCL high ---
  SET val, 0x2, 0x0
  SET val, 0x1, 0x1 [1]
  SET val, 0x2, 0x2 [1]

  IRQ set
done:
  JMP done
