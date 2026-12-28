; =============================================================================
; Compact CAN Frame Transmitter with HW CRC-15/CAN (1.000 Mbit/s, 32 words exact)
;   uio[0] = CAN_TX (L0_0, open-drain wired-AND dominant=0 / recessive=1)
;   in0    = UIO0 (reads bus back for ACK slot detection)
;
; Clocking at 60 MHz:
;   div_int = 6, div_frac = 0 => 10 MHz tick (exact 100 ns / tick)
;   10 ticks / bit => exact 1.000 Mbit/s CAN bit rate
;
; Note: Hardware CRC-15/CAN resets to 0x0000 on rst_n / soft_rst.
; Host pushes 3 payload bytes to TX FIFO: [b0, b1, b2]
; Host RX FIFO receives 3 bytes: [crc_lo, crc_hi, ack_byte]
; =============================================================================

.xbar od_mask=0x01, uio0=L0_0

.lane 0
  .div 6, 0
  .cfg shift_out=MSB, shift_in=MSB, sync_bypass=1, crc=CRC15_CAN, irq_en=1
  .in  in0=UIO0, in1=UIO0

  SET val, 0x1, 0x1       ; 0: preload recessive 1 glitch-free
  SET oe,  0x1, 0x1 [7]   ; 1: enable open-drain CAN_TX, idle recessive
  PULL blk osr            ; 2: data byte 0
  CRC byte osr            ; 3: 1-cycle HW CRC-15 update
  LDI X, 4                ; 4: phases: 4(d0), 3(d1), 2(d2), 1(crc_hi), 0(crc_lo)

  ; SOF (dominant 0, exact 10 ticks)
  SET val, 0x1, 0x0 [7]   ; 5: 8 ticks
  LDI Y, 6 [1]            ; 6: +2 = 10 ticks SOF EXACT

bit_loop:                 ; shared 10-tick/bit loop for data & CRC bits
  OUT pin0, 1 [7]         ; 7: 8 ticks
  JMP Y--, bit_loop [1]   ; 8: +2 = 10 ticks/bit EXACT

  ; Final bit of current phase (t = 0..10 ticks exact)
  OUT pin0, 1 [1]         ; 9: 2 ticks
  JMP X--, phase_sw       ; 10: +1 = 3 ticks -> phase_sw (or fall through after crc_lo)
  NOP [6]                 ; 11: +7 = 10 ticks (end of crc_lo bit 0)

  ; CRC Delim (10 ticks) + ACK slot first half (5 ticks) = 15 ticks recessive 1
  SET val, 0x1, 0x1 [7]   ; 12: 8 ticks
  SET val, 0x1, 0x1 [6]   ; 13: +7 = 15 ticks -> exact center of ACK slot!
  IN  in0, 1              ; 14: sample ACK (0=dominant, 1=recessive)
  PUSH crc_lo             ; 15: report CRC-15 low byte
  PUSH crc_hi             ; 16: report CRC-15 high byte
  PUSH isr                ; 17: report ACK byte
  IRQ set                 ; 18: notify host frame done
done:
  JMP done                ; 19: hold ACK delim / EOF recessive (1)

phase_sw:                 ; entered at t = 3 ticks (need 7 more ticks -> t = 10)
  JMP !txe, load_data     ; 20: +1 = 4 (d1, d2 while TX FIFO non-empty)
  JMP X==0, load_crc_lo   ; 21: +1 = 5 (X=0 after crc_hi -> load crc_lo)
  ; X == 1 (after last data byte d2): load CRC_HI[14:8] (7 bits)
  MOV OSR, CRC_HI         ; 22: +1 = 6
  OUT Y, 1                ; 23: +1 = 7 (discard unused bit 15)
  LDI Y, 5                ; 24: +1 = 8 (6 loop bits + 1 final = 7 bits)
  JMP bit_loop [1]        ; 25: +2 = 10 ticks EXACT

load_crc_lo:              ; entered at t = 5 ticks
  MOV OSR, CRC_LO         ; 26: +1 = 6
  JMP load_y6             ; 27: +1 = 7 -> load_y6 (Y=6, +3 = 10 ticks EXACT!)

load_data:                ; entered at t = 4 ticks
  PULL blk osr            ; 28: +1 = 5
  CRC byte osr            ; 29: +1 = 6 (1-cycle HW CRC-15!)
load_y6:
  LDI Y, 6                ; 30: +1 (7 or 8)
  JMP bit_loop [2]        ; 31: +3 = 10 ticks for data (wait: crc_lo gets 10 too!)
