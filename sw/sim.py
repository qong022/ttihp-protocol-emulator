"""Cycle-accurate Golden Reference Simulator for the Dual-Lane Protocol Engine.

Matches `docs/isa.md` and the Phase 3 synthesizable Verilog RTL bit-for-bit and
cycle-for-cycle, including:
- 24-bit (16.8) fractional clock divider per lane
- Inline 3-bit instruction delay (1..8 ticks)
- 8-entry TX/RX FIFOs per lane
- Hardware CRC engine (CRC-8, CRC-16-CCITT, CRC-15/CAN, CRC-8/MAXIM)
- Pin crossbar with per-pin open-drain mask and optional 2-FF input sync
- Inter-lane sticky SYNC latch
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional, Tuple

from sw.asm import (
    IMEM_DEPTH,
    OP_CRC,
    OP_IN,
    OP_IRQ,
    OP_JMP,
    OP_LCODE,
    OP_LDI,
    OP_MOV,
    OP_NOP,
    OP_OUT,
    OP_PULL,
    OP_PUSH,
    OP_SET,
    OP_TS,
    OP_WAIT,
    AssembledProgram,
    LaneProgram,
)

FIFO_DEPTH = 8


def bit_reverse8(value: int) -> int:
    """Reverse the 8 bits of an unsigned byte."""
    out = 0
    for _ in range(8):
        out = (out << 1) | (value & 1)
        value >>= 1
    return out & 0xFF


def crc_init_value(mode: int) -> int:
    """Return the standard reset seed for each hardware CRC mode."""
    if mode in (1, 5):
        return 0xFFFF
    if mode == 4:
        return 0x001F
    return 0x0000


def crc_step_bit(crc: int, bit: int, mode: int) -> int:
    """Update CRC state by 1 bit according to 3-bit `mode`."""
    b = bit & 1
    if mode == 0:
        # CRC-8 (SMBus/ATM): poly 0x07, MSB-first
        fb = ((crc >> 7) & 1) ^ b
        nxt = (crc << 1) & 0xFF
        return (nxt ^ 0x07) if fb else nxt
    if mode == 1:
        # CRC-16-CCITT: poly 0x1021, MSB-first
        fb = ((crc >> 15) & 1) ^ b
        nxt = (crc << 1) & 0xFFFF
        return (nxt ^ 0x1021) if fb else nxt
    if mode == 2:
        # CRC-15/CAN: poly 0x4599, MSB-first, 15-bit result in [14:0]
        fb = ((crc >> 14) & 1) ^ b
        nxt = (crc << 1) & 0x7FFF
        return (nxt ^ 0x4599) if fb else nxt
    if mode == 3:
        # CRC-8/MAXIM (1-Wire): poly 0x31 reflected -> 0x8C, LSB-first
        fb = (crc & 1) ^ b
        nxt = (crc >> 1) & 0xFF
        return (nxt ^ 0x8C) if fb else nxt
    if mode == 4:
        # CRC-5/USB: poly 0x05 reflected -> 0x14, init 0x1F, LSB-first
        fb = (crc & 1) ^ b
        nxt = (crc >> 1) & 0x1F
        return (nxt ^ 0x14) if fb else nxt
    if mode == 5:
        # CRC-16/USB: poly 0x8005 reflected -> 0xA001, init 0xFFFF, LSB-first
        fb = (crc & 1) ^ b
        nxt = (crc >> 1) & 0xFFFF
        return (nxt ^ 0xA001) if fb else nxt
    # Default mirrors RTL fallback (CRC-8)
    fb = ((crc >> 7) & 1) ^ b
    nxt = (crc << 1) & 0xFF
    return (nxt ^ 0x07) if fb else nxt


def crc_step_byte(crc: int, byte_val: int, mode: int) -> int:
    """Single-cycle 8-bit CRC update matching `crc_unit.v`."""
    d = byte_val & 0xFF
    state = crc
    if mode in (3, 4, 5):
        # Reflected LSB-first
        for i in range(8):
            state = crc_step_bit(state, (d >> i) & 1, mode)
    else:
        # MSB-first
        for i in range(7, -1, -1):
            state = crc_step_bit(state, (d >> i) & 1, mode)
    return state


@dataclass
class LaneState:
    """Complete architectural state of one protocol lane."""

    imem: List[int] = field(default_factory=lambda: [0] * IMEM_DEPTH)
    en: bool = False
    div_int: int = 1
    div_frac: int = 0
    shift_out_msb: bool = False
    shift_in_msb: bool = False
    sync_bypass: bool = False
    crc_mode: int = 0
    irq_en: bool = True
    in0_sel: int = 0
    in1_sel: int = 1

    # Execution state
    pc: int = 0
    delay_cnt: int = 0
    int_cnt: int = 0
    frac_acc: int = 0
    osr: int = 0
    osr_cnt: int = 0
    isr: int = 0
    isr_cnt: int = 0
    x: int = 0
    y: int = 0
    out_val: int = 0
    out_oe: int = 0
    crc: int = 0
    irq: bool = False
    peer_sync_latch: bool = False

    # v2 line-coding / bit-stuffing & timestamp capture state
    nrzi_state: int = 1
    stuff_cnt: int = 0
    manch_phase: int = 0
    last_in_bit: int = 1
    ts_cap: int = 0

    # Edge history updated on each lane tick
    prev_in0: int = 0
    prev_in1: int = 0
    prev_sync: int = 0
    prev_peer_irq: int = 0

    # FIFOs
    tx_fifo: Deque[int] = field(default_factory=deque)
    rx_fifo: Deque[int] = field(default_factory=deque)

    # Stats
    ticks: int = 0
    inst_executed: int = 0

    def load_program(self, lp: LaneProgram) -> None:
        self.imem = list(lp.words) + [0] * (IMEM_DEPTH - len(lp.words))
        self.div_int = lp.div_int
        self.div_frac = lp.div_frac
        self.shift_out_msb = lp.shift_out_msb
        self.shift_in_msb = lp.shift_in_msb
        self.sync_bypass = lp.sync_bypass
        self.crc_mode = lp.crc_mode
        self.irq_en = lp.irq_en
        self.in0_sel = lp.in0_sel
        self.in1_sel = lp.in1_sel
        self.crc = crc_init_value(lp.crc_mode)
        self.tx_fifo.clear()
        for b in lp.initial_tx[:FIFO_DEPTH]:
            self.tx_fifo.append(b & 0xFF)
        self.rx_fifo.clear()

    def soft_reset(self) -> None:
        self.pc = 0
        self.delay_cnt = 0
        self.int_cnt = 0
        self.frac_acc = 0
        self.osr = 0
        self.osr_cnt = 0
        self.isr = 0
        self.isr_cnt = 0
        self.x = 0
        self.y = 0
        self.out_val = 0
        self.out_oe = 0
        self.crc = crc_init_value(self.crc_mode)
        self.irq = False
        self.peer_sync_latch = False
        self.nrzi_state = 1
        self.stuff_cnt = 0
        self.manch_phase = 0
        self.last_in_bit = 1
        self.ts_cap = 0
        self.prev_in0 = 0
        self.prev_in1 = 0
        self.prev_sync = 0
        self.prev_peer_irq = 0
        self.ticks = 0
        self.inst_executed = 0

    def push_tx(self, value: int) -> bool:
        if len(self.tx_fifo) >= FIFO_DEPTH:
            return False
        self.tx_fifo.append(value & 0xFF)
        return True

    def pop_rx(self) -> Optional[int]:
        if not self.rx_fifo:
            return None
        return self.rx_fifo.popleft()


class ProtocolSim:
    """Cycle-accurate simulator for the dual-lane ASIC."""

    def __init__(self, program: Optional[AssembledProgram] = None) -> None:
        self.lanes: List[LaneState] = [LaneState(in0_sel=0, in1_sel=1), LaneState(in0_sel=4, in1_sel=5)]
        self.od_mask: int = 0x00
        self.xbar_sel: List[int] = [0, 1, 2, 3, 4, 5, 6, 7]
        self.ext_in: int = 0  # ui_in[7:3] (5 bits)
        self.ext_uio_in: int = 0  # external driver onto uio[7:0]
        self.ext_uio_drive_mask: int = 0  # bits driven by external device
        self.uio_pullup: int = 0xFF  # pull-up default level when line Hi-Z
        self.cycle: int = 0
        self.sys_timer: int = 0

        # 2-FF input synchronizer pipelines for uio_in (8 bits) and ext_in (5 bits)
        self._uio_sync1: int = 0
        self._uio_sync2: int = 0
        self._ext_sync1: int = 0
        self._ext_sync2: int = 0

        if program is not None:
            self.load(program)

    def load(self, program: AssembledProgram) -> None:
        self.od_mask = program.od_mask & 0xFF
        self.xbar_sel = [s & 0xF for s in program.xbar_sel[:8]]
        for idx in (0, 1):
            self.lanes[idx].load_program(program.lanes[idx])
            self.lanes[idx].soft_reset()
            self.lanes[idx].en = True

    def get_uio_outputs(self) -> Tuple[int, int]:
        """Compute `(uio_out, uio_oe)` bytes from the crossbar and open-drain mask."""
        uio_out = 0
        uio_oe = 0
        for i in range(8):
            sel = self.xbar_sel[i]
            if sel < 4:
                val = (self.lanes[0].out_val >> sel) & 1
                oe = (self.lanes[0].out_oe >> sel) & 1
            elif sel < 8:
                bit = sel - 4
                val = (self.lanes[1].out_val >> bit) & 1
                oe = (self.lanes[1].out_oe >> bit) & 1
            elif sel == 8:
                val, oe = 0, 1
            elif sel == 9:
                val, oe = 1, 1
            else:
                val, oe = 0, 0

            if (self.od_mask >> i) & 1:
                # Hardware open-drain: pull low only when oe=1 and val=0; else Hi-Z
                final_oe = 1 if (oe and not val) else 0
                final_val = 0
            else:
                final_oe = oe
                final_val = val

            uio_out |= final_val << i
            uio_oe |= final_oe << i
        return uio_out, uio_oe

    def resolve_uio_bus(self) -> int:
        """Resolve effective logic levels on `uio[7:0]` (ASIC + external + pull-up)."""
        asic_out, asic_oe = self.get_uio_outputs()
        bus = 0
        for i in range(8):
            a_oe = (asic_oe >> i) & 1
            a_val = (asic_out >> i) & 1
            e_oe = (self.ext_uio_drive_mask >> i) & 1
            e_val = (self.ext_uio_in >> i) & 1
            if a_oe and e_oe:
                # Wired-AND for open-drain contention safety
                bit = a_val & e_val
            elif a_oe:
                bit = a_val
            elif e_oe:
                bit = e_val
            else:
                bit = (self.uio_pullup >> i) & 1
            bus |= bit << i
        return bus

    def _select_input(self, lane_idx: int, sel: int, uio_raw: int) -> int:
        lane = self.lanes[lane_idx]
        if sel < 8:
            src_bus = uio_raw if lane.sync_bypass else self._uio_sync2
            return (src_bus >> sel) & 1
        if sel < 13:
            ext_bit = sel - 8
            src_ext = self.ext_in if lane.sync_bypass else self._ext_sync2
            return (src_ext >> ext_bit) & 1
        if sel == 13:
            return self.lanes[0].out_val & 1
        if sel == 14:
            return self.lanes[1].out_val & 1
        return 0

    def _get_sync_in(self, lane_idx: int) -> int:
        lane = self.lanes[lane_idx]
        src_ext = self.ext_in if lane.sync_bypass else self._ext_sync2
        # SYNC_IN is ui_in[5] -> EXT_IN[2]
        return (src_ext >> 2) & 1

    def _advance_divider(self, lane: LaneState) -> bool:
        if lane.div_int == 0 and lane.div_frac == 0:
            return True
        if lane.int_cnt == 0:
            s = lane.frac_acc + lane.div_frac
            lane.frac_acc = s & 0xFF
            carry = (s >> 8) & 1
            eff_int = 1 if lane.div_int == 0 else lane.div_int
            lane.int_cnt = eff_int - 1 + carry
            return True
        lane.int_cnt -= 1
        return False

    def _execute_lane(self, idx: int, uio_raw: int) -> bool:
        """Execute one tick for lane `idx`. Returns True if `IRQ PULSE` fired."""
        lane = self.lanes[idx]
        peer = self.lanes[1 - idx]
        lane.ticks += 1

        in0 = self._select_input(idx, lane.in0_sel, uio_raw)
        in1 = self._select_input(idx, lane.in1_sel, uio_raw)
        sync_in = self._get_sync_in(idx)
        peer_irq = 1 if peer.irq else 0

        pulse_peer = False

        if lane.delay_cnt > 0:
            lane.delay_cnt -= 1
        else:
            word = lane.imem[lane.pc]
            opcode = (word >> 12) & 0xF
            delay = (word >> 9) & 0x7
            op = word & 0x1FF

            stalled = False
            next_pc = (lane.pc + 1) % IMEM_DEPTH

            if opcode == OP_NOP:
                pass

            elif opcode == OP_WAIT:
                pol = (op >> 8) & 1
                src = (op >> 6) & 3
                edge = (op >> 5) & 1
                cur = (in0, in1, sync_in, peer_irq)[src]
                prv = (lane.prev_in0, lane.prev_in1, lane.prev_sync, lane.prev_peer_irq)[src]
                cond = (prv != pol and cur == pol) if edge else (cur == pol)
                if not cond:
                    stalled = True

            elif opcode == OP_SET:
                tgt = (op >> 8) & 1
                mask = (op >> 4) & 0xF
                val = op & 0xF
                if tgt == 0:
                    lane.out_val = (lane.out_val & ~mask) | (val & mask)
                else:
                    lane.out_oe = (lane.out_oe & ~mask) | (val & mask)

            elif opcode == OP_OUT:
                dst = (op >> 7) & 3
                pin = (op >> 5) & 3
                cnt = op & 0x1F
                cnt = 8 if cnt == 0 else min(cnt, 8)
                shifted_val = 0
                last_bit = 0
                for _ in range(cnt):
                    if lane.shift_out_msb:
                        bit = (lane.osr >> 7) & 1
                        lane.osr = (lane.osr << 1) & 0xFF
                    else:
                        bit = lane.osr & 1
                        lane.osr = (lane.osr >> 1) & 0xFF
                    shifted_val = ((shifted_val << 1) | bit) & 0xFF
                    last_bit = bit
                lane.osr_cnt = max(0, lane.osr_cnt - cnt)
                if dst == 0:
                    lane.out_val = (lane.out_val & ~(1 << pin)) | (last_bit << pin)
                elif dst == 1:
                    lane.x = shifted_val
                elif dst == 2:
                    lane.y = shifted_val
                else:
                    lane.out_oe = (lane.out_oe & ~(1 << pin)) | (last_bit << pin)

            elif opcode == OP_IN:
                src = (op >> 7) & 3
                cnt = op & 0x1F
                cnt = 8 if cnt == 0 else min(cnt, 8)
                for b_i in range(cnt):
                    if src == 0:
                        bit = in0
                    elif src == 1:
                        bit = in1
                    elif src == 2:
                        bit = (lane.x >> (b_i if not lane.shift_in_msb else (cnt - 1 - b_i))) & 1
                    else:
                        bit = (lane.y >> (b_i if not lane.shift_in_msb else (cnt - 1 - b_i))) & 1
                    if lane.shift_in_msb:
                        lane.isr = ((lane.isr << 1) | bit) & 0xFF
                    else:
                        lane.isr = ((lane.isr >> 1) | (bit << 7)) & 0xFF
                lane.isr_cnt = min(8, lane.isr_cnt + cnt)

            elif opcode == OP_PUSH:
                iffull = (op >> 8) & 1
                blk = (op >> 7) & 1
                src = (op >> 5) & 3
                if not (iffull and lane.isr_cnt < 8):
                    if len(lane.rx_fifo) >= FIFO_DEPTH:
                        if blk:
                            stalled = True
                    else:
                        val = (lane.isr, lane.crc & 0xFF, (lane.crc >> 8) & 0xFF, lane.x)[src]
                        lane.rx_fifo.append(val)
                        if src == 0:
                            lane.isr = 0
                            lane.isr_cnt = 0

            elif opcode == OP_PULL:
                ifempty = (op >> 8) & 1
                blk = (op >> 7) & 1
                dst = (op >> 5) & 3
                if not (ifempty and lane.osr_cnt != 0):
                    if not lane.tx_fifo:
                        if blk:
                            stalled = True
                        else:
                            if dst in (0, 3):
                                lane.osr = lane.x
                                if dst == 0:
                                    lane.osr_cnt = 8
                            elif dst == 1:
                                lane.x = lane.x
                            else:
                                lane.y = lane.x
                    else:
                        val = lane.tx_fifo.popleft()
                        if dst == 0:
                            lane.osr = val
                            lane.osr_cnt = 8
                        elif dst == 1:
                            lane.x = val
                        elif dst == 2:
                            lane.y = val
                        else:
                            lane.osr = val

            elif opcode == OP_JMP:
                cond = (op >> 6) & 7
                target = op & 0x3F
                take = False
                if cond == 0:
                    take = True
                elif cond == 1:
                    take = lane.x == 0
                elif cond == 2:
                    take = lane.x != 0
                    lane.x = (lane.x - 1) & 0xFF
                elif cond == 3:
                    take = lane.y != 0
                    lane.y = (lane.y - 1) & 0xFF
                elif cond == 4:
                    take = in0 == 1
                elif cond == 5:
                    take = in1 == 1
                elif cond == 6:
                    take = len(lane.tx_fifo) > 0
                elif cond == 7:
                    take = lane.osr_cnt != 0
                if take:
                    next_pc = target

            elif opcode == OP_MOV:
                dst = (op >> 6) & 7
                src = (op >> 3) & 7
                alu = op & 7
                status = (
                    ((1 if len(lane.tx_fifo) == 0 else 0) << 7)
                    | ((1 if len(lane.tx_fifo) >= FIFO_DEPTH else 0) << 6)
                    | ((1 if len(lane.rx_fifo) == 0 else 0) << 5)
                    | ((1 if len(lane.rx_fifo) >= FIFO_DEPTH else 0) << 4)
                    | (in1 << 3)
                    | (in0 << 2)
                    | (sync_in << 1)
                    | (1 if lane.peer_sync_latch else 0)
                )
                src_val = (
                    lane.x,
                    lane.y,
                    lane.osr,
                    lane.isr,
                    lane.crc & 0xFF,
                    (lane.crc >> 8) & 0xFF,
                    status,
                    0,
                )[src]
                if alu == 1:
                    res = (~src_val) & 0xFF
                elif alu == 2:
                    res = bit_reverse8(src_val)
                elif alu == 3:
                    res = (src_val - 1) & 0xFF
                elif alu == 4:
                    res = (src_val + 1) & 0xFF
                else:
                    res = src_val & 0xFF

                if dst == 0:
                    lane.x = res
                elif dst == 1:
                    lane.y = res
                elif dst == 2:
                    lane.osr = res
                    lane.osr_cnt = 8
                elif dst == 3:
                    lane.isr = res
                    lane.isr_cnt = 0
                elif dst == 4:
                    lane.out_val = res & 0xF
                elif dst == 5:
                    lane.out_oe = res & 0xF
                elif dst == 6:
                    lane.osr_cnt = min(8, res & 0xF)
                elif dst == 7:
                    lane.isr_cnt = min(8, res & 0xF)

            elif opcode == OP_LDI:
                dst = (op >> 8) & 1
                imm = op & 0xFF
                if dst == 0:
                    lane.x = imm
                else:
                    lane.y = imm

            elif opcode == OP_CRC:
                c_op = (op >> 7) & 3
                c_src = (op >> 5) & 3
                if c_op == 0:
                    lane.crc = crc_init_value(lane.crc_mode)
                elif c_op == 1:
                    if c_src == 0:
                        bit = ((lane.osr >> 7) & 1) if lane.shift_out_msb else (lane.osr & 1)
                    elif c_src == 1:
                        bit = ((lane.isr >> 7) & 1) if lane.shift_in_msb else (lane.isr & 1)
                    elif c_src == 2:
                        bit = in0
                    else:
                        bit = in1
                    lane.crc = crc_step_bit(lane.crc, bit, lane.crc_mode)
                elif c_op == 2:
                    byte_val = (lane.osr, lane.isr, lane.x, lane.y)[c_src]
                    lane.crc = crc_step_byte(lane.crc, byte_val, lane.crc_mode)
                else:
                    lane.crc = 0

            elif opcode == OP_IRQ:
                i_op = (op >> 7) & 3
                if i_op == 0:
                    lane.irq = True
                elif i_op == 1:
                    lane.irq = False
                elif i_op == 2:
                    pulse_peer = True
                elif i_op == 3:
                    if lane.peer_sync_latch:
                        lane.peer_sync_latch = False
                    else:
                        stalled = True

            elif opcode == OP_LCODE:
                l_mode = (op >> 6) & 7
                lc_bit = ((lane.osr >> 7) & 1) if lane.shift_out_msb else (lane.osr & 1)
                lc_in = in1 if (op & 1) else in0
                if l_mode == 0:  # RESET
                    pol = op & 1
                    lane.nrzi_state = pol
                    lane.last_in_bit = pol
                    lane.stuff_cnt = 0
                    lane.manch_phase = 0
                elif l_mode == 1:  # NRZI_TX
                    if ((op >> 5) & 1) and lane.stuff_cnt == 6:
                        lc_out = lane.nrzi_state ^ 1
                        lane.stuff_cnt = 0
                    else:
                        lc_out = lane.nrzi_state if lc_bit else (lane.nrzi_state ^ 1)
                        lane.osr = ((lane.osr << 1) & 0xFF) if lane.shift_out_msb else (lane.osr >> 1)
                        lane.osr_cnt = max(0, lane.osr_cnt - 1)
                        lane.stuff_cnt = min(7, lane.stuff_cnt + 1) if lc_bit else 0
                    lane.nrzi_state = lc_out
                    if (op >> 4) & 1:
                        lane.out_val = (lane.out_val & ~0x3) | ((lc_out ^ 1) << 1) | lc_out
                    else:
                        pin = op & 3
                        lane.out_val = (lane.out_val & ~(1 << pin)) | (lc_out << pin)
                elif l_mode == 2:  # NRZI_RX
                    lc_dec = 1 if lc_in == lane.last_in_bit else 0
                    lane.last_in_bit = lc_in
                    if ((op >> 5) & 1) and lane.stuff_cnt == 6:
                        lane.stuff_cnt = 0
                    else:
                        if lane.shift_in_msb:
                            lane.isr = ((lane.isr << 1) | lc_dec) & 0xFF
                        else:
                            lane.isr = ((lane.isr >> 1) | (lc_dec << 7)) & 0xFF
                        lane.isr_cnt = min(8, lane.isr_cnt + 1)
                        lane.stuff_cnt = min(7, lane.stuff_cnt + 1) if lc_dec else 0
                elif l_mode == 3:  # MANCH_TX
                    thomas = (op >> 5) & 1
                    if lane.manch_phase == 0:
                        lc_out = lc_bit if thomas else (lc_bit ^ 1)
                        lane.manch_phase = 1
                    else:
                        lc_out = (lc_bit ^ 1) if thomas else lc_bit
                        lane.osr = ((lane.osr << 1) & 0xFF) if lane.shift_out_msb else (lane.osr >> 1)
                        lane.osr_cnt = max(0, lane.osr_cnt - 1)
                        lane.manch_phase = 0
                    if (op >> 4) & 1:
                        lane.out_val = (lane.out_val & ~0x3) | ((lc_out ^ 1) << 1) | lc_out
                    else:
                        pin = op & 3
                        lane.out_val = (lane.out_val & ~(1 << pin)) | (lc_out << pin)
                elif l_mode == 4:  # MANCH_RX
                    thomas = (op >> 5) & 1
                    if lane.manch_phase == 0:
                        lane.last_in_bit = lc_in
                        lane.manch_phase = 1
                    else:
                        lc_dec = lane.last_in_bit if thomas else lc_in
                        if lane.shift_in_msb:
                            lane.isr = ((lane.isr << 1) | lc_dec) & 0xFF
                        else:
                            lane.isr = ((lane.isr >> 1) | (lc_dec << 7)) & 0xFF
                        lane.isr_cnt = min(8, lane.isr_cnt + 1)
                        lane.manch_phase = 0
                elif l_mode == 5:  # STAT -> X
                    lane.x = (
                        (lane.manch_phase << 7)
                        | (lane.nrzi_state << 6)
                        | (lane.last_in_bit << 5)
                        | (lane.stuff_cnt & 0x7)
                    )

            elif opcode == OP_TS:
                t_mode = (op >> 6) & 7
                delta = (self.sys_timer - lane.ts_cap) & 0xFFFF
                if t_mode == 0:  # CAP
                    lane.ts_cap = self.sys_timer & 0xFFFF
                elif t_mode == 1:  # WAIT_CAP
                    edge = (op >> 5) & 1
                    pol = (op >> 4) & 1
                    src = (op >> 2) & 3
                    cur = (in0, in1, sync_in, peer_irq)[src]
                    prv = (lane.prev_in0, lane.prev_in1, lane.prev_sync, lane.prev_peer_irq)[src]
                    cond = (prv != pol and cur == pol) if edge else (cur == pol)
                    if cond:
                        lane.ts_cap = self.sys_timer & 0xFFFF
                    else:
                        stalled = True
                elif t_mode == 2:  # PUSH_LO
                    if len(lane.rx_fifo) >= FIFO_DEPTH:
                        if (op >> 5) & 1:
                            stalled = True
                    else:
                        lane.rx_fifo.append(lane.ts_cap & 0xFF)
                elif t_mode == 3:  # PUSH_HI
                    if len(lane.rx_fifo) >= FIFO_DEPTH:
                        if (op >> 5) & 1:
                            stalled = True
                    else:
                        lane.rx_fifo.append((lane.ts_cap >> 8) & 0xFF)
                elif t_mode == 4:  # DELTA
                    lane.ts_cap = delta
                elif t_mode == 5:  # MOV_XY
                    lane.x = lane.ts_cap & 0xFF
                    lane.y = (lane.ts_cap >> 8) & 0xFF
                elif t_mode == 6:  # SUB_XY
                    lane.x = delta & 0xFF
                    lane.y = (delta >> 8) & 0xFF

            if not stalled:
                lane.pc = next_pc
                lane.delay_cnt = delay
                lane.inst_executed += 1

        # Update edge-history latches at end of tick
        lane.prev_in0 = in0
        lane.prev_in1 = in1
        lane.prev_sync = sync_in
        lane.prev_peer_irq = peer_irq
        return pulse_peer

    def step(self, hook: Optional[Callable[["ProtocolSim"], None]] = None) -> None:
        """Advance the entire dual-lane ASIC by exactly 1 system clock cycle."""
        uio_raw = self.resolve_uio_bus()

        # Evaluate ticks & execute both lanes simultaneously on the same cycle snapshot
        pulses = [False, False]
        for idx in (0, 1):
            lane = self.lanes[idx]
            if lane.en and self._advance_divider(lane):
                pulses[idx] = self._execute_lane(idx, uio_raw)

        # Apply cross-lane sync pulses after both lanes finish the cycle
        if pulses[0]:
            self.lanes[1].peer_sync_latch = True
        if pulses[1]:
            self.lanes[0].peer_sync_latch = True

        # Advance 2-FF input synchronizers
        self._uio_sync2 = self._uio_sync1
        self._uio_sync1 = uio_raw
        self._ext_sync2 = self._ext_sync1
        self._ext_sync1 = self.ext_in & 0x1F

        self.cycle += 1
        self.sys_timer = (self.sys_timer + 1) & 0xFFFF
        if hook is not None:
            hook(self)

    def run(
        self,
        cycles: int,
        hook: Optional[Callable[["ProtocolSim"], None]] = None,
    ) -> None:
        """Run the simulation for `cycles` system clock cycles."""
        for _ in range(cycles):
            self.step(hook=hook)
