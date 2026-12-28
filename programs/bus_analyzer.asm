; =============================================================================
; Cycle-Exact Bus Analyzer & Edge Timestamp Capture (16.67 ns res @ 60 MHz)
;   ui_in[3] (EXT0) = signal under test (in0 = EXT0)
;
; Uses v2 Hardware Timestamping (`TS` opcode, shared 16-bit 60 MHz timer):
;   1. Captures rising edge t0, falling edge t1, and next rising edge t2
;   2. Pushes [t0_lo, t0_hi, t1_lo, t1_hi, t2_lo, t2_hi] into RX FIFO
;      => Host computes exact pulse width (t1 - t0) & period (t2 - t0)
;   3. Also verifies `TS cap` + `TS delta` self-timed interval -> [d_lo, d_hi]
; =============================================================================

.xbar od_mask=0x00

.lane 0
  .div 1, 0                   ; full 60 MHz = 16.67 ns timestamp resolution
  .cfg sync_bypass=1, irq_en=1
  .in  in0=EXT0, in1=EXT1

  ; Wait for initial low so rising edge #1 is cleanly caught
  WAIT 0, in0, level

  ; Capture rising edge t0
  TS   wait_cap, 1, in0, edge
  TS   push_lo
  TS   push_hi

  ; Capture falling edge t1
  TS   wait_cap, 0, in0, edge
  TS   push_lo
  TS   push_hi

  ; Capture rising edge t2
  TS   wait_cap, 1, in0, edge
  TS   push_lo
  TS   push_hi

  ; Self-timed hardware delta measurement (exact 10 clk cycles: 1 + 8 + 1)
  TS   cap                    ; t_a
  NOP  [7]                    ; + 8 cycles
  TS   delta                  ; ts_cap = sys_timer - t_a (expected: 10 cycles!)
  TS   push_lo
  TS   push_hi

  IRQ  set
done:
  JMP  done
