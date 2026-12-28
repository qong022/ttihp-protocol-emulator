; =============================================================================
; 1-Wire (DS18B20) Controller with Hardware CRC-8/MAXIM (Open-Drain)
;   uio[0] = DQ (L0_0, open-drain, input feedback on in0 = UIO0)
;
; Clocking at 60 MHz:
;   div_int = 60, div_frac = 0 => exact 1.000 us / tick
;   - Reset pulse:     480 us low, release, sample presence at ~70 us
;   - Write slot:      60 us (0: low 60 us; 1: low 6 us + high 54 us)
;   - Read slot:       low 4 us, release, sample at ~14 us, total ~65 us
;   - Hardware CRC-8/MAXIM (mode 3, reflected poly 0x8C) updates in 1 cycle!
;
; Host pushes 1 command byte to TX FIFO (e.g., 0xCC Skip ROM).
; Host RX FIFO receives 3 bytes: [presence (0=present), read_byte, crc8_maxim]
; =============================================================================

.xbar od_mask=0x01, uio0=L0_0

.lane 0
  .div 60, 0
  .cfg shift_out=LSB, shift_in=LSB, sync_bypass=0, crc=CRC8_MAXIM, irq_en=1
  .in  in0=UIO0, in1=UIO0

  CRC reset                   ; init CRC-8/MAXIM = 0x00
  SET val, 0x1, 0x1           ; preload released Hi-Z glitch-free
  SET oe,  0x1, 0x1 [7]       ; enable open-drain DQ

  ; --- 1-Wire Reset Pulse (480 us low) ---
  SET val, 0x1, 0x0           ; pull DQ low
  LDI X, 59                   ; 60 iterations * 8 us = 480 us
rst_low:
  NOP [6]                     ; 7 us
  JMP X--, rst_low            ; +1 = 8 us/iter

  ; Release DQ and sample presence pulse ~70 us later
  SET val, 0x1, 0x1           ; release DQ high
  LDI X, 8                    ; 9 * 8 us = 72 us wait
pres_wait:
  NOP [6]
  JMP X--, pres_wait
  IN  in0, 1                  ; sample presence (0 = slave present!)
  PUSH isr                    ; RX[0] = presence byte

  ; Finish 480 us presence window (~408 us remaining)
  LDI X, 50
pres_end:
  NOP [6]
  JMP X--, pres_end

  ; --- Write 1 byte from TX FIFO (LSB first) ---
  PULL blk osr
  LDI Y, 7
wr_bit:
  OUT X, 1                    ; pop next LSB into X (0 or 1)
  SET val, 0x1, 0x0 [4]       ; pull DQ low (5 us)
  JMP X==0, wr_zero
wr_one:
  SET val, 0x1, 0x1           ; release DQ high early (~6 us low)
  LDI X, 6                    ; wait 56 us high
wr1_wait:
  NOP [6]
  JMP X--, wr1_wait
  JMP wr_next
wr_zero:
  LDI X, 6                    ; hold DQ low 56 us more (~61 us total)
wr0_wait:
  NOP [6]
  JMP X--, wr0_wait
  SET val, 0x1, 0x1 [4]       ; release DQ + 5 us recovery
wr_next:
  JMP Y--, wr_bit

  ; --- Read 1 byte from target (LSB first) + 1-cycle HW CRC-8/MAXIM ---
  LDI Y, 7
rd_bit:
  SET val, 0x1, 0x0 [3]       ; pull DQ low (4 us start of read slot)
  SET val, 0x1, 0x1 [7]       ; release DQ and wait 8 us (~12 us from start)
  IN  in0, 1                  ; sample DQ within valid 15 us window
  LDI X, 5                    ; wait ~48 us to finish 65 us slot
rd_wait:
  NOP [6]
  JMP X--, rd_wait
  JMP Y--, rd_bit

  CRC byte isr                ; 1-cycle HW CRC-8/MAXIM over read byte!
  PUSH isr                    ; RX[1] = read byte
  PUSH crc_lo                 ; RX[2] = hardware CRC-8/MAXIM
  IRQ set
done:
  JMP done
