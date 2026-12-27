; =============================================================================
; Classic CAN Frame Transmitter with Hardware CRC-15/CAN (1.000 Mbit/s)
;   uio[0] = CAN_TX (L0_0, open-drain wired-AND dominant=0 / recessive=1)
;   in0    = UIO0 (reads bus back for ACK slot detection)
;
; Clocking at 60 MHz:
;   div_int = 6, div_frac = 0 => 10 MHz tick (exact 100 ns / tick)
;   10 ticks / bit => exact 1.000 Mbit/s CAN bit rate
;
; Frame format (host pushes 3 payload bytes into TX FIFO):
;   SOF(0) -> 24 data bits (MSB-first) -> 15-bit HW CRC-15/CAN -> CRC_DELIM(1)
;          -> ACK_SLOT(sample bus) -> ACK_DELIM(1) -> EOF(7x 1) -> IRQ
;
; Host RX FIFO receives 3 bytes: [crc_lo, crc_hi, ack_byte]
;   (ack_byte == 0x00 if CAN node pulled ACK dominant low, else 0x01)
; =============================================================================

.xbar od_mask=0x01, uio0=L0_0

.lane 0
  .div 6, 0
  .cfg shift_out=MSB, shift_in=MSB, sync_bypass=1, crc=CRC15_CAN, irq_en=1
  .in  in0=UIO0, in1=UIO0

  CRC reset               ; initialize CRC-15/CAN to 0x0000
  SET val, 0x1, 0x1       ; preload recessive 1 glitch-free
  SET oe,  0x1, 0x1 [7]   ; enable open-drain CAN_TX, idle recessive

  PULL blk osr            ; wait for payload byte 0
  LDI X, 2                ; 2 more bytes remain after byte 0 (total 3 bytes)
  CRC byte osr            ; 1-cycle hardware CRC-15 update for byte 0

  ; SOF (dominant 0, exact 10 ticks)
  SET val, 0x1, 0x0 [7]   ; 8 ticks
  LDI Y, 6                ; + 1 tick (9)
  NOP                     ; + 1 tick (10 ticks SOF EXACT)

data_b7_1:
  OUT pin0, 1 [7]         ; 8 ticks
  NOP                     ; + 1 tick (9)
  JMP Y--, data_b7_1      ; + 1 tick (10 ticks/bit EXACT for bits 7..1)

  ; Data bit 0 (exact 10 ticks, overlaps next-byte fetch + 1-cycle CRC)
  OUT pin0, 1 [3]         ; 4 ticks
  JMP X==0, go_crc        ; + 1 tick (5)
  MOV X, X, dec           ; + 1 tick (6)
  PULL blk osr            ; + 1 tick (7)
  CRC byte osr            ; + 1 tick (8) - 1-cycle HW CRC-15!
  LDI Y, 6                ; + 1 tick (9)
  JMP data_b7_1           ; + 1 tick (10 ticks EXACT)

go_crc:
  MOV OSR, CRC_HI         ; + 1 tick (6): {1'b0, crc[14:8]}
  OUT X, 1                ; + 1 tick (7): discard unused bit 15
  LDI Y, 5                ; + 1 tick (8): bits 14..9 via loop (6 bits)
  NOP [1]                 ; + 2 ticks (10 ticks EXACT)

crc_hi_loop:
  OUT pin0, 1 [7]         ; 8 ticks
  NOP                     ; + 1 tick (9)
  JMP Y--, crc_hi_loop    ; + 1 tick (10 ticks/bit EXACT)

  ; CRC bit 8 (exact 10 ticks, transitions to CRC_LO)
  OUT pin0, 1 [6]         ; 7 ticks
  MOV OSR, CRC_LO         ; + 1 tick (8)
  LDI Y, 7                ; + 1 tick (9)
  NOP                     ; + 1 tick (10 ticks EXACT)

crc_lo_loop:
  OUT pin0, 1 [7]         ; 8 ticks
  NOP                     ; + 1 tick (9)
  JMP Y--, crc_lo_loop    ; + 1 tick (10 ticks/bit EXACT for bits 7..0)

  ; CRC Delimiter (recessive 1, exact 10 ticks)
  SET val, 0x1, 0x1 [7]   ; 8 ticks
  NOP [1]                 ; + 2 ticks (10 ticks EXACT)

  ; ACK slot (release recessive 1, sample bus at center = tick 5)
  SET val, 0x1, 0x1 [4]   ; 5 ticks
  IN  in0, 1              ; + 1 tick (6): 0 = ACK dominant, 1 = NACK
  NOP [3]                 ; + 4 ticks (10 ticks EXACT)

  ; ACK Delimiter + EOF (recessive 1) and report CRC-15 + ACK to host
  SET val, 0x1, 0x1 [7]   ; 8 ticks
  PUSH crc_lo
  PUSH crc_hi
  PUSH isr
  IRQ set
done:
  JMP done
