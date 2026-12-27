; =============================================================================
; Compact I2C Controller (400 kHz Fast-Mode, Open-Drain, 30 words <= 32)
;   uio[0] = SCL (L0_0, open-drain)
;   uio[1] = SDA (L0_1, open-drain)
;
; Clocking at 50 MHz:
;   5 ticks/bit => 2.0 MHz tick rate
;   50,000,000 / 2,000,000 = 25.000 => div_int = 25, div_frac = 0 (0.000% err)
;
; Unified open-drain shift loop handles both WRITE and READ (shifting out 0xFF
; releases SDA Hi-Z so IN samples the target byte!).
;
; Host pushes 4 bytes to TX FIFO: [addr_w, data_w, addr_r, 0xFF]
; Sequence: START -> addr_w -> ACK -> data_w -> ACK -> rSTART -> addr_r -> ACK
;         -> READ -> NACK -> STOP -> IRQ
;
; Host RX FIFO receives 8 bytes:
;   [addr_w_echo, ack1, data_w_echo, ack2, addr_r_echo, ack3, read_byte, nack]
; =============================================================================

.xbar od_mask=0x03, uio0=L0_0, uio1=L0_1

.lane 0
  .div 25, 0
  .cfg shift_out=MSB, shift_in=MSB, sync_bypass=0, irq_en=1
  .in  in0=UIO1, in1=UIO0

  SET val, 0x3, 0x3       ; preload released Hi-Z glitch-free
  SET oe,  0x3, 0x3 [1]   ; enable open-drain SCL/SDA
  LDI Y, 3                ; 4 phases: Y=3(addr_w), 2(data_w), 1(addr_r), 0(READ)

start_cond:
  SET val, 0x1, 0x1 [1]   ; ensure SCL high (SDA already released)
  SET val, 0x2, 0x0 [1]   ; SDA falling while SCL high (START / rSTART)
  SET val, 0x1, 0x0 [1]   ; SCL low

tx_rx_byte:
  PULL blk osr            ; next byte (0xFF keeps SDA released for READ)
  LDI X, 7                ; 8 bits (MSB first)
bit_loop:
  OUT pin1, 1             ; drive SDA (1 = release Hi-Z in open-drain)
  SET val, 0x1, 0x1       ; SCL high
  IN  in0, 1              ; sample SDA (echo on W, target byte on R)
  SET val, 0x1, 0x0       ; SCL low
  JMP X--, bit_loop
  PUSH isr                ; push byte (on R: exact target read byte)

  ; 9th clock: ACK (target drives 0) or NACK (master releases 1)
  SET val, 0x2, 0x2       ; release SDA (stays high for rSTART too)
  SET val, 0x1, 0x1       ; SCL high
  IN  in0, 1              ; sample ACK (0) / NACK (1)
  SET val, 0x1, 0x0       ; SCL low
  PUSH isr                ; push ACK/NACK byte

  JMP Y--, phase_chk      ; 3->2, 2->1, 1->0 -> phase_chk; 0 -> STOP

  ; STOP condition: SDA rising while SCL high
  SET val, 0x2, 0x0
  SET val, 0x1, 0x1 [1]
  SET val, 0x2, 0x2 [1]
  IRQ set
done:
  JMP done

phase_chk:
  MOV X, Y                ; X=2 (after addr_w), X=1 (after data_w), X=0 (after addr_r)
  JMP X--, phase_wr       ; X=2->1 or X=1->0 -> phase_wr; X=0 -> READ
  JMP tx_rx_byte          ; after addr_r -> READ (0xFF)
phase_wr:
  JMP X--, tx_rx_byte     ; after addr_w (X=1) -> data_w; after data_w (X=0) -> rSTART
  JMP start_cond          ; after data_w -> repeated START
