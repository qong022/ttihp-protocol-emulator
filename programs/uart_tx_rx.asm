; =============================================================================
; Full-Duplex 115200 Baud UART (8N1)
;   Lane 0: TX on uio[0] (and mirrored on uo_out[4])
;   Lane 1: RX from internal loopback L0_LOOP (set in0=UIO0 for external pin)
;
; Clocking at 50 MHz:
;   8 ticks/bit => 921.6 kHz tick rate
;   50,000,000 / 921,600 = 54.253472 => div_int = 54, div_frac = 65 (0.0008% err)
; =============================================================================

.const UART_DIV_INT   54
.const UART_DIV_FRAC  65

.xbar od_mask=0x00, uio0=L0_0, uio4=L1_0

; --- Lane 0: UART TX ---
.lane 0
  .div UART_DIV_INT, UART_DIV_FRAC
  .cfg shift_out=LSB, shift_in=LSB, sync_bypass=1, irq_en=1
  SET val, 0x1, 0x1       ; preload TX idle high glitch-free
  SET oe,  0x1, 0x1 [7]   ; enable TX output pin (1 bit idle time)
tx_start:
  PULL blk osr            ; wait for host byte in TX FIFO
  SET val, 0x1, 0x0 [6]   ; start bit (7 ticks)
  LDI X, 7                ; + 1 tick = 8 ticks exact
tx_bit:
  OUT pin0, 1 [6]         ; data bit LSB-first (7 ticks)
  JMP X--, tx_bit         ; + 1 tick = 8 ticks exact
  SET val, 0x1, 0x1 [6]   ; stop bit (7 ticks)
  JMP tx_start            ; + 1 tick = 8 ticks exact

; --- Lane 1: UART RX ---
.lane 1
  .div UART_DIV_INT, UART_DIV_FRAC
  .cfg shift_out=LSB, shift_in=LSB, sync_bypass=1, irq_en=1
  .in  in0=L0_LOOP, in1=UIO0
  WAIT 1, in0, level      ; ensure line is idle high before arming
rx_wait:
  WAIT 0, in0, edge       ; detect falling edge of start bit
  LDI X, 7                ; 1 tick
  NOP [7]                 ; + 8 ticks
  NOP [2]                 ; + 3 ticks = 12 ticks total (1.5 bit -> center of D0)
rx_bit:
  IN  in0, 1 [6]          ; sample bit LSB-first (7 ticks)
  JMP X--, rx_bit         ; + 1 tick = 8 ticks exact
  PUSH isr                ; push received byte to host RX FIFO
  WAIT 1, in0, level      ; wait for stop bit
  JMP rx_wait
