; =============================================================================
; Open-Drain I2C Target / Slave (7-bit addr 0x50: W=0xA0, R=0xA1)
;   uio[0] = SCL (input on in1 = UIO0, never driven by target)
;   uio[1] = SDA (open-drain L0_1, input on in0 = UIO1)
;
; Clocking at 60 MHz:
;   div_int = 1, div_frac = 0 => 60 MHz edge response (clean 400 kHz target)
;
; Handles both Write and Read transactions using MOV bit-reverse ALU op to
; extract the I2C R/W bit in 2 instructions:
;   - Write (addr 0xA0): ACK -> receive 1 data byte -> ACK -> push [addr, data]
;   - Read  (addr 0xA1): ACK -> send 1 TX FIFO byte -> read ACK/NACK -> push [addr, ack]
; =============================================================================

.xbar od_mask=0x02, uio0=HIZ, uio1=L0_1

.lane 0
  .div 1, 0
  .cfg shift_out=MSB, shift_in=MSB, sync_bypass=1, irq_en=1
  .in  in0=UIO1, in1=UIO0
  SET val, 0x2, 0x2       ; release SDA (Hi-Z in open-drain)
  SET oe,  0x2, 0x2       ; enable open-drain control of SDA

wait_start:
  WAIT 0, in0, edge       ; wait for SDA falling edge
  JMP  in1, got_start     ; valid START only if SCL is high
  JMP  wait_start

got_start:
  ; Receive 8-bit address + R/W bit
  LDI X, 7
addr_loop:
  WAIT 1, in1, edge       ; sample SDA on SCL rising edge
  IN   in0, 1
  JMP  X--, addr_loop

  ; Extract R/W bit (bit 0) using 1-cycle bit-reverse ALU op -> X (0=W, 1=R)
  MOV  OSR, ISR, rev
  OUT  X, 1
  PUSH isr                ; push received address byte to RX FIFO

  ; Drive ACK (SDA low) for 9th clock
  WAIT 0, in1, edge
  SET  val, 0x2, 0x0      ; pull SDA low (ACK)
  WAIT 1, in1, edge
  WAIT 0, in1, edge
  SET  val, 0x2, 0x2      ; release SDA

  JMP  X==0, handle_write

handle_read:
  PULL blk osr            ; load slave response byte from TX FIFO
  LDI  X, 7
tx_loop:
  OUT  pin1, 1            ; drive SDA while SCL low
  WAIT 1, in1, edge       ; master samples SDA on SCL rising edge
  WAIT 0, in1, edge
  JMP  X--, tx_loop
  SET  val, 0x2, 0x2      ; release SDA for master ACK/NACK
  WAIT 1, in1, edge
  IN   in0, 1             ; sample master ACK(0) / NACK(1)
  PUSH isr
  JMP  wait_stop

handle_write:
  LDI  X, 7
rx_loop:
  WAIT 1, in1, edge       ; sample data byte on SCL rising edge
  IN   in0, 1
  JMP  X--, rx_loop
  PUSH isr                ; push written data byte to RX FIFO
  ; Drive ACK (SDA low) for 9th clock
  WAIT 0, in1, edge
  SET  val, 0x2, 0x0
  WAIT 1, in1, edge
  WAIT 0, in1, edge
  SET  val, 0x2, 0x2      ; release SDA

wait_stop:
  WAIT 1, in0, edge       ; wait for SDA rising edge
  JMP  in1, got_stop      ; valid STOP only if SCL is high
  JMP  wait_stop
got_stop:
  IRQ  set
  JMP  wait_start
