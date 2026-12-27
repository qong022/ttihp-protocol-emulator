; =============================================================================
; WS2812B / NeoPixel RGB LED Driver (800 kHz, cycle-exact @ 60 MHz)
;   uio[0] = DIN (L0_0, mirrored on uo_out[4])
;
; Clocking at 60 MHz:
;   div_int = 3, div_frac = 0 => 20 MHz tick (exact 50 ns / tick)
;   Bit 0: T0H =  8 ticks (400 ns), T0L = 17 ticks (850 ns) => 1250 ns (800 kHz)
;   Bit 1: T1H = 16 ticks (800 ns), T1L =  9 ticks (450 ns) => 1250 ns (800 kHz)
; =============================================================================

.xbar od_mask=0x00, uio0=L0_0

.lane 0
  .div 3, 0
  .cfg shift_out=MSB, shift_in=MSB, sync_bypass=1, irq_en=1
  SET val, 0x1, 0x0       ; preload DIN low glitch-free
  SET oe,  0x1, 0x1       ; enable DIN output

ws_byte:
  PULL blk osr            ; wait for next GRB byte from host TX FIFO
  LDI Y, 7                ; 8 bits (MSB first: 7..0)

ws_bit:
  OUT X, 1                ; 1 tick (low): pop next MSB into X (0 or 1)
  SET val, 0x1, 0x1 [6]   ; 7 ticks (high)
  JMP X==0, bit0          ; 1 tick (high) -> 8 ticks (400 ns) elapsed

bit1:
  NOP [7]                 ; + 8 ticks (high) -> 16 ticks (800 ns) EXACT
  SET val, 0x1, 0x0 [6]   ; 7 ticks (low)
  JMP Y--, ws_bit         ; + 1 tick (low) + 1 tick OUT = 9 ticks (450 ns) EXACT
  JMP ws_byte             ; frame byte complete (line stays low)

bit0:
  SET val, 0x1, 0x0 [7]   ; 8 ticks (low)
  NOP [6]                 ; + 7 ticks (low)
  JMP Y--, ws_bit         ; + 1 tick (low) + 1 tick OUT = 17 ticks (850 ns) EXACT
  JMP ws_byte             ; frame byte complete (line stays low)
