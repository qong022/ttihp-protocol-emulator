; =============================================================================
; IEEE 802.3 10BASE-T Ethernet Manchester TX (10.000 Mbit/s exact @ 60 MHz)
;   uio[0] = TX+ (L0_0)
;   uio[1] = TX- (L0_1)
;
; Clocking at 60 MHz:
;   div_int = 1, div_frac = 0 => 60 MHz tick (16.67 ns / tick)
;   Half-bit = 3 ticks (50.00 ns exact) => 100.00 ns/bit = 10.000 Mbit/s exact!
;
; Uses v2 Hardware Assist:
;   - `LCODE manch_tx, ieee, diff` : IEEE 802.3 differential Manchester
;       bit 0 => H->L (+ then -), bit 1 => L->H (- then +), LSB-first per octet
;   - `PULL ifempty blk osr` keeps byte boundaries at 0.000 ns drift forever!
; =============================================================================

.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1

.lane 0
  .div 1, 0
  .cfg shift_out=LSB, shift_in=LSB, sync_bypass=1, irq_en=1

  LCODE reset, 0                  ; manch_phase = 0
  SET   val, 0x3, 0x0             ; preload TP_IDL (0,0) glitch-free
  SET   oe,  0x3, 0x3             ; enable differential TX+/TX-
  PULL  blk osr                   ; preload first octet

bit_loop:
  LCODE manch_tx, ieee, diff [2]  ; first half-bit  (3 ticks = 50.0 ns exact)
  LCODE manch_tx, ieee, diff      ; second half-bit (1 tick)
  PULL  ifempty blk osr           ; + 1 tick = 2 (no-op mid-byte; pops next byte seamlessly!)
  JMP   bit_loop                  ; + 1 tick = 3 ticks (50.0 ns exact)
