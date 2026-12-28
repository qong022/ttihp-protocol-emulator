; =============================================================================
; Low-Speed USB (1.500 Mbit/s) DATA0 Packet Transmitter
;   uio[0] = D- (L0_0)  \  With nrzi_state=1 => D-=1, D+=0 (Low-Speed J-state!)
;   uio[1] = D+ (L0_1)  /  SE0 => D-=0, D+=0 (both low for EOP)
;
; Clocking at 60 MHz:
;   div_int = 5, div_frac = 0 => 12 MHz tick
;   8 ticks / bit => exact 1.500 Mbit/s (666.67 ns / bit, zero byte-boundary drift!)
;
; Uses v2 Hardware Assists:
;   - `LCODE nrzi_tx, stuff, diff` : 1-cycle NRZI + USB bit-stuffing (6x '1' -> '0')
;                                    + differential D-/D+ drive!
;   - `CRC-16/USB` (mode 5)        : 1-cycle reflected poly 0xA001, init 0xFFFF
;
; Host pushes 4 bytes to TX FIFO: [SYNC=0x80, PID=0xC3 (DATA0), D0, D1]
; Frame emitted: SYNC -> PID -> D0 -> D1 -> ~CRC16_LO -> ~CRC16_HI -> EOP(SE0,SE0,J)
; Host RX FIFO receives [~crc16_lo, ~crc16_hi] for independent verification.
; =============================================================================

.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1

.lane 0
  .div 5, 0
  .cfg shift_out=LSB, shift_in=LSB, sync_bypass=1, crc=CRC16_USB, irq_en=1

  CRC   reset                 ; init CRC-16/USB to 0xFFFF
  LCODE reset, 1              ; idle Low-Speed J-state (nrzi_state=1)
  SET   val, 0x3, 0x1         ; preload J-state: D-=1, D+=0 glitch-free
  SET   oe,  0x3, 0x3 [7]     ; drive differential pair D-/D+ (idle J)

  ; --- Byte 0: SYNC (0x80, no CRC) ---
  PULL  blk osr
sync_loop:
  LCODE nrzi_tx, stuff, diff
  JMP   osr, sync_pad
  PULL  blk osr               ; t=2..3: preload PID (0xC3)
  NOP   [3]                   ; t=3..7
  JMP   pid_loop              ; t=7..8 exact!
sync_pad:
  NOP   [4]                   ; t=2..7
  JMP   sync_loop             ; t=7..8 exact!

  ; --- Byte 1: PID (0xC3 DATA0, no CRC) ---
pid_loop:
  LCODE nrzi_tx, stuff, diff
  JMP   osr, pid_pad
  PULL  blk osr               ; t=2..3: preload D0
  CRC   byte osr              ; t=3..4: 1-cycle HW CRC-16/USB
  NOP   [2]                   ; t=4..7
  JMP   d0_loop               ; t=7..8 exact!
pid_pad:
  NOP   [4]
  JMP   pid_loop

  ; --- Byte 2: D0 (HW CRC-16/USB updated) ---
d0_loop:
  LCODE nrzi_tx, stuff, diff
  JMP   osr, d0_pad
  PULL  blk osr               ; t=2..3: preload D1
  CRC   byte osr              ; t=3..4: 1-cycle HW CRC-16/USB
  NOP   [2]                   ; t=4..7
  JMP   d1_loop               ; t=7..8 exact!
d0_pad:
  NOP   [4]
  JMP   d0_loop

  ; --- Byte 3: D1 (HW CRC-16/USB updated) ---
d1_loop:
  LCODE nrzi_tx, stuff, diff
  JMP   osr, d1_pad
  MOV   OSR, CRC_LO, inv      ; t=2..3: preload ~CRC16_LO
  NOP   [3]                   ; t=3..7
  JMP   crc_lo_loop           ; t=7..8 exact!
d1_pad:
  NOP   [4]
  JMP   d1_loop

  ; --- Byte 4: ~CRC16_LO ---
crc_lo_loop:
  LCODE nrzi_tx, stuff, diff
  JMP   osr, crc_lo_pad
  MOV   OSR, CRC_HI, inv      ; t=2..3: preload ~CRC16_HI
  NOP   [3]                   ; t=3..7
  JMP   crc_hi_loop           ; t=7..8 exact!
crc_lo_pad:
  NOP   [4]
  JMP   crc_lo_loop

  ; --- Byte 5: ~CRC16_HI ---
crc_hi_loop:
  LCODE nrzi_tx, stuff, diff
  JMP   osr, crc_hi_pad
  NOP   [4]                   ; t=2..7
  JMP   eop                   ; t=7..8 exact!
crc_hi_pad:
  NOP   [4]
  JMP   crc_hi_loop

  ; --- EOP: SE0 (D-=0, D+=0) for 2 bit times (16 ticks), then J (1 bit time) ---
eop:
  SET   val, 0x3, 0x0 [7]     ; SE0 (8 ticks)
  NOP   [7]                   ; SE0 (+8 = 16 ticks = 2 bit times exact)
  SET   val, 0x3, 0x1 [7]     ; return to J-state (D-=1, D+=0)

  ; Push inverted CRC bytes to RX FIFO for host verification
  MOV   X, CRC_LO, inv
  PUSH  x
  MOV   X, CRC_HI, inv
  PUSH  x
  IRQ   set
done:
  JMP   done
