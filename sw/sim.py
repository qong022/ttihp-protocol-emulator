"""Cycle-accurate Golden Reference Simulator for Protocol Synthesis Engine v3-peak.

Matches `docs/isa.md` and `src/*.v` 1:1 cycle-for-cycle, including:
- 512 x 16-bit instruction memory SRAM backend per lane (`IMEM_DEPTH=512`)
- Registered `IR` + 3-entry prefetch queue with exact 2-clk startup & taken-branch bubble
- 1024 x 16-bit shared Tape SRAM (`HOST_RW`, `CAPTURE_RLE`, `REPLAY`)
- 7-mode single-cycle CRC engine (adds IEEE 802.3 CRC-32, poly 0xEDB88320)
- Host-loadable LCT (16-state x 2-symbol TX/RX LUT) + bounded digital CDR
- 0-cycle Reflex Crossbar from registered event sources
- `WAIT_AT` / `WAIT_AT_EDGE` / `WAIT_AT_ADD` / `JMP9`
- Joinable FIFOs (`FJOIN_TX`, `FJOIN_RX`) + sticky OVF/UVF flags
- Registered `pad_out`/`pad_oe` + raw/sync open-drain reset clamp + atomic `PIN_OWNER`
- Sticky `CONFIG_ERR` register

Epistemic notice: Software golden model for an unfabricated ASIC.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional, Tuple

from sw.asm import (
    IMEM_DEPTH,
    OP_CRC,
    OP_EXT,
    OP_IN,
    OP_IRQ,
    OP_JMP,
    OP_JMP9,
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
TAPE_DEPTH = 1024


def bit_reverse8(value: int) -> int:
    """Reverse the 8 bits of an unsigned byte."""
    out = 0
    for _ in range(8):
        out = (out << 1) | (value & 1)
        value >>= 1
    return out & 0xFF


def crc_init_value(mode: int) -> int:
    """Return the standard reset seed for each of the 7 hardware CRC modes."""
    if mode in (1, 5):
        return 0x0000FFFF
    if mode == 4:
        return 0x0000001F
    if mode == 6:
        return 0xFFFFFFFF
    return 0x00000000


def crc_step_bit(crc: int, bit: int, mode: int) -> int:
    """Update CRC state by 1 bit according to 3-bit `mode` (0..6)."""
    b = bit & 1
    if mode == 0:
        fb = ((crc >> 7) & 1) ^ b
        nxt = (crc << 1) & 0xFF
        return (nxt ^ 0x07) if fb else nxt
    if mode == 1:
        fb = ((crc >> 15) & 1) ^ b
        nxt = (crc << 1) & 0xFFFF
        return (nxt ^ 0x1021) if fb else nxt
    if mode == 2:
        fb = ((crc >> 14) & 1) ^ b
        nxt = (crc << 1) & 0x7FFF
        return (nxt ^ 0x4599) if fb else nxt
    if mode == 3:
        fb = (crc & 1) ^ b
        nxt = (crc >> 1) & 0xFF
        return (nxt ^ 0x8C) if fb else nxt
    if mode == 4:
        fb = (crc & 1) ^ b
        nxt = (crc >> 1) & 0x1F
        return (nxt ^ 0x14) if fb else nxt
    if mode == 5:
        fb = (crc & 1) ^ b
        nxt = (crc >> 1) & 0xFFFF
        return (nxt ^ 0xA001) if fb else nxt
    if mode == 6:
        fb = (crc & 1) ^ b
        nxt = (crc >> 1) & 0xFFFFFFFF
        return (nxt ^ 0xEDB88320) if fb else nxt
    fb = ((crc >> 7) & 1) ^ b
    nxt = (crc << 1) & 0xFF
    return (nxt ^ 0x07) if fb else nxt


def crc_step_byte(crc: int, byte_val: int, mode: int) -> int:
    """Single-cycle 8-bit CRC update matching `crc_unit.v`."""
    d = byte_val & 0xFF
    state = crc
    if mode in (3, 4, 5, 6):
        for i in range(8):
            state = crc_step_bit(state, (d >> i) & 1, mode)
    else:
        for i in range(7, -1, -1):
            state = crc_step_bit(state, (d >> i) & 1, mode)
    return state


def crc_matches(crc: int, mode: int) -> bool:
    """Match RTL `crc_match` residual check (raw un-inverted `crc_reg`)."""
    if mode == 6:
        # IEEE 802.3 CRC-32 raw residue = ~0x2144DF1C = 0xDEBB20E3
        return (crc & 0xFFFFFFFF) == 0xDEBB20E3
    if mode == 5:
        return (crc & 0xFFFF) == 0xB001
    if mode == 4:
        # CRC-5/USB reflected raw residue = 0x06 (bit-reverse of 0x0C, ~0x19)
        return (crc & 0x1F) == 0x06
    return (crc & 0xFFFF) == 0x0000


def _default_lct_tx() -> List[int]:
    return [((i & 1) << 3) | ((i & 1) << 2) | 1 for i in range(32)]


def _default_lct_rx() -> List[int]:
    return [((i & 1) << 3) | (1 << 2) for i in range(32)]


@dataclass
class LaneState:
    """Complete architectural state of one v3-peak protocol lane."""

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
    lct_en: bool = False
    cdr_en: bool = False
    fjoin_tx: bool = False
    fjoin_rx: bool = False
    lct_tx_lut: List[int] = field(default_factory=_default_lct_tx)
    lct_rx_lut: List[int] = field(default_factory=_default_lct_rx)

    # Fetch pipeline (mirrors protocol_lane.v + sram_subsystem.v)
    ir: int = 0
    ir_valid: bool = False
    pbuf: Deque[int] = field(default_factory=deque)
    fetch_pc: int = 0
    good_d1: bool = False
    good_d2: bool = False
    sram_ren_r: bool = False
    sram_addr_r: int = 0
    sram_dout_r: int = 0
    sram_dout_valid_r: bool = False
    sram_req_d1: bool = False
    sram_addr_d1: int = 0
    # 4-entry zero-overhead loop history buffer (mirrors protocol_lane.v)
    hist: Deque[Tuple[int, int]] = field(default_factory=deque)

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
    peer_sync_pulse: bool = False

    # Line coding / LCT / timestamp / WAIT_AT state
    nrzi_state: int = 1
    stuff_cnt: int = 0
    manch_phase: int = 0
    last_in_bit: int = 1
    lct_tx_state: int = 0
    lct_rx_state: int = 0
    lct_tx_phase: int = 0
    lct_err: bool = False
    ts_cap: int = 0
    wait_at_target: int = 0
    wait_at_active: bool = False

    # Edge history & CDR
    prev_in0: int = 0
    prev_in1: int = 0
    prev_sync: int = 0
    prev_peer_irq: int = 0
    cdr_prev_in0: int = 0

    # FIFOs & sticky fault flags
    tx_fifo: Deque[int] = field(default_factory=deque)
    rx_fifo: Deque[int] = field(default_factory=deque)
    tx_ovf: bool = False
    tx_uvf: bool = False
    rx_ovf: bool = False
    rx_uvf: bool = False
    invalid_op_err: bool = False

    # Stats
    ticks: int = 0
    inst_executed: int = 0

    @property
    def tx_cap(self) -> int:
        if self.fjoin_tx and not self.fjoin_rx:
            return 16
        if self.fjoin_rx and not self.fjoin_tx:
            return 0
        return FIFO_DEPTH

    @property
    def rx_cap(self) -> int:
        if self.fjoin_rx and not self.fjoin_tx:
            return 16
        if self.fjoin_tx and not self.fjoin_rx:
            return 0
        return FIFO_DEPTH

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
        self.lct_en = lp.lct_en
        self.cdr_en = lp.cdr_en
        self.fjoin_tx = lp.fjoin_tx
        self.fjoin_rx = lp.fjoin_rx
        self.lct_tx_lut = list(lp.lct_tx_lut)
        self.lct_rx_lut = list(lp.lct_rx_lut)
        self.crc = crc_init_value(lp.crc_mode)
        self.tx_fifo.clear()
        for b in lp.initial_tx[: self.tx_cap]:
            self.tx_fifo.append(b & 0xFF)
        self.rx_fifo.clear()

    def soft_reset(self) -> None:
        self.ir = 0
        self.ir_valid = False
        self.pbuf.clear()
        self.fetch_pc = 0
        self.good_d1 = False
        self.good_d2 = False
        self.sram_ren_r = False
        self.sram_addr_r = 0
        self.sram_dout_r = 0
        self.sram_dout_valid_r = False
        self.sram_req_d1 = False
        self.sram_addr_d1 = 0
        self.hist.clear()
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
        self.peer_sync_pulse = False
        self.nrzi_state = 1
        self.stuff_cnt = 0
        self.manch_phase = 0
        self.last_in_bit = 1
        self.lct_tx_state = 0
        self.lct_rx_state = 0
        self.lct_tx_phase = 0
        self.lct_err = False
        self.ts_cap = 0
        self.wait_at_active = False
        self.prev_in0 = 0
        self.prev_in1 = 0
        self.prev_sync = 0
        self.prev_peer_irq = 0
        self.cdr_prev_in0 = 0
        self.invalid_op_err = False
        self.ticks = 0
        self.inst_executed = 0

    def push_tx(self, value: int) -> bool:
        if len(self.tx_fifo) >= self.tx_cap:
            self.tx_ovf = True
            return False
        self.tx_fifo.append(value & 0xFF)
        return True

    def pop_rx(self) -> Optional[int]:
        if not self.rx_fifo:
            self.rx_uvf = True
            return None
        return self.rx_fifo.popleft()


class ProtocolSim:
    """Cycle-accurate simulator for the v3-peak dual-lane + 4 KB SRAM ASIC."""

    def __init__(self, program: Optional[AssembledProgram] = None) -> None:
        self.lanes: List[LaneState] = [
            LaneState(in0_sel=0, in1_sel=1),
            LaneState(in0_sel=4, in1_sel=5),
        ]
        self.od_mask: int = 0x00
        self.xbar_sel: List[int] = [0, 1, 2, 3, 4, 5, 6, 7]
        self.pin_owner: int = 0xAA55
        self.reflex_cfg0: int = 0x00
        self.reflex_cfg1: int = 0x00
        self.config_err: int = 0x00

        # Shared 1024 x 16 Tape SRAM
        self.tape_mem: List[int] = [0] * TAPE_DEPTH
        self.tape_ctrl: int = 0x00
        self.tape_div: int = 0
        self.tape_div_cnt: int = 0
        self.tape_ptr: int = 0
        self.tape_last_addr: int = 0
        self.tape_full: bool = False
        self.tape_active: bool = False
        self.tape_out_val: int = 0
        self.tape_out_oe: bool = False
        self._cap_prev: int = 0
        self._cap_run: int = 0
        self._cap_have: bool = False
        self._rep_state: int = 0
        self._rep_dur: int = 0
        self._rep_ptr: int = 0
        self._rep_word: int = 0

        # External environment
        self.ext_in: int = 0
        self.ext_uio_in: int = 0
        self.ext_uio_drive_mask: int = 0
        self.uio_pullup: int = 0xFF
        self.rst_n: int = 1
        self.rst_sync1: int = 1
        self.rst_sync2: int = 1

        # Registered pad outputs (match pin_crossbar.v)
        self.pad_out: int = 0
        self.pad_oe: int = 0
        self._uio_sync1: int = 0
        self._uio_sync2: int = 0
        self._ext_sync1: int = 0
        self._ext_sync2: int = 0
        self._prev_uio0_s: int = 0
        self.ext_rise_evt: bool = False
        self.ext_fall_evt: bool = False

        self.cycle: int = 0
        self.sys_timer: int = 0

        if program is not None:
            self.load(program)

    def load(self, program: AssembledProgram) -> None:
        self.od_mask = program.od_mask & 0xFF
        self.xbar_sel = [s & 0xF for s in program.xbar_sel[:8]]
        self.pin_owner = program.pin_owner & 0xFFFF
        self.reflex_cfg0 = program.reflex_cfg0 & 0xFF
        self.reflex_cfg1 = program.reflex_cfg1 & 0xFF
        self.tape_ctrl = program.tape_ctrl & 0xFF
        self.tape_div = program.tape_div & 0xFF
        self.config_err = 0
        self.pad_out = 0
        self.pad_oe = 0
        for idx in (0, 1):
            self.lanes[idx].load_program(program.lanes[idx])
            self.lanes[idx].soft_reset()
            self.lanes[idx].en = True

    def get_uio_outputs(self) -> Tuple[int, int]:
        """Return currently driven `(uio_out, uio_oe)` from registered pad flops + reset clamp."""
        clamp = 0xFF if (self.rst_n and self.rst_sync2) else 0x00
        return self.pad_out, (self.pad_oe & clamp)

    def _compute_next_pads(self) -> Tuple[int, int, bool]:
        next_out = 0
        next_oe = 0
        clash = False
        for i in range(8):
            sel = self.xbar_sel[i]
            owner = (self.pin_owner >> (i * 2)) & 0x3
            if sel < 4:
                val = (self.lanes[0].out_val >> sel) & 1
                oe = (self.lanes[0].out_oe >> sel) & 1
                src_owner = 1
            elif sel < 8:
                bit = sel - 4
                val = (self.lanes[1].out_val >> bit) & 1
                oe = (self.lanes[1].out_oe >> bit) & 1
                src_owner = 2
            elif sel == 8:
                val, oe, src_owner = 0, 1, owner
            elif sel == 9:
                val, oe, src_owner = 1, 1, owner
            elif sel == 10:
                val = (self.tape_out_val >> i) & 1
                oe = 1 if self.tape_out_oe else 0
                src_owner = 3
            else:
                val, oe, src_owner = 0, 0, owner

            if (sel <= 7 or sel == 10) and owner != src_owner:
                if oe:
                    clash = True
                oe = 0
                val = 0

            if (self.od_mask >> i) & 1:
                final_oe = 1 if (oe and not val) else 0
                final_val = 0
            else:
                final_oe = oe
                final_val = val

            next_out |= final_val << i
            next_oe |= final_oe << i
        return next_out, next_oe, clash

    def resolve_uio_bus(self) -> int:
        asic_out, asic_oe = self.get_uio_outputs()
        bus = 0
        for i in range(8):
            a_oe = (asic_oe >> i) & 1
            a_val = (asic_out >> i) & 1
            e_oe = (self.ext_uio_drive_mask >> i) & 1
            e_val = (self.ext_uio_in >> i) & 1
            if a_oe and e_oe:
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
        return (src_ext >> 2) & 1

    def _eval_reflex(self, sel: int, peer_sync_evt: bool) -> bool:
        if sel == 1:
            return self.lanes[0].irq
        if sel == 2:
            return self.lanes[1].irq
        if sel == 3:
            return crc_matches(self.lanes[0].crc, self.lanes[0].crc_mode)
        if sel == 4:
            return crc_matches(self.lanes[1].crc, self.lanes[1].crc_mode)
        if sel == 5:
            return self.ext_rise_evt
        if sel == 6:
            return self.ext_fall_evt
        if sel == 7:
            return peer_sync_evt
        return False

    def _step_tape(self, start_trig: bool, stop_trig: bool) -> None:
        mode = self.tape_ctrl & 0x3
        arm = bool((self.tape_ctrl >> 2) & 1)
        wrap = bool((self.tape_ctrl >> 3) & 1)
        div_tick = self.tape_div_cnt == 0
        self.tape_div_cnt = self.tape_div if div_tick else (self.tape_div_cnt - 1)

        if mode == 0:
            self.tape_active = False
            self.tape_out_oe = False
            return
        if mode == 1:
            self.tape_out_oe = False
            if not arm:
                self.tape_active = False
                self._cap_have = False
            elif stop_trig and self.tape_active:
                self.tape_active = False
                if self._cap_have and (not self.tape_full or wrap):
                    self.tape_mem[self.tape_ptr] = ((self._cap_prev & 0xFF) << 8) | (self._cap_run & 0xFF)
                    self.tape_last_addr = self.tape_ptr
                    self.tape_ptr = (self.tape_ptr + 1) % TAPE_DEPTH
                    if self.tape_ptr == 0 and not wrap:
                        self.tape_full = True
                self._cap_have = False
            elif not self.tape_full or wrap:
                if not self.tape_active and start_trig:
                    self.tape_active = True
                if self.tape_active and div_tick:
                    cur_bus = self._uio_sync2
                    if not self._cap_have:
                        self._cap_prev = cur_bus
                        self._cap_run = 1
                        self._cap_have = True
                    elif cur_bus == self._cap_prev and self._cap_run < 255:
                        self._cap_run += 1
                    else:
                        self.tape_mem[self.tape_ptr] = ((self._cap_prev & 0xFF) << 8) | (self._cap_run & 0xFF)
                        self.tape_last_addr = self.tape_ptr
                        self._cap_prev = cur_bus
                        self._cap_run = 1
                        if self.tape_ptr == TAPE_DEPTH - 1:
                            if wrap:
                                self.tape_ptr = 0
                            else:
                                self.tape_full = True
                                self.tape_active = False
                        else:
                            self.tape_ptr += 1
        elif mode == 2:
            if not arm:
                self.tape_active = False
                self.tape_out_oe = False
                self._rep_state = 0
            else:
                self.tape_active = True
                self.tape_out_oe = True
                if self._rep_state == 0:
                    self._rep_word = self.tape_mem[self._rep_ptr]
                    self._rep_state = 1
                elif self._rep_state == 1:
                    self._rep_state = 2
                elif self._rep_state == 2:
                    self.tape_out_val = (self._rep_word >> 8) & 0xFF
                    dur = self._rep_word & 0xFF
                    self._rep_dur = 0 if dur == 0 else (dur - 1)
                    self._rep_state = 3
                else:
                    if div_tick:
                        if self._rep_dur == 0:
                            if self._rep_ptr >= self.tape_last_addr:
                                if wrap:
                                    self._rep_ptr = 0
                                    self._rep_state = 0
                                else:
                                    self.tape_active = False
                                    self.tape_out_oe = False
                                    self._rep_state = 0
                            else:
                                self._rep_ptr += 1
                                self._rep_state = 0
                        else:
                            self._rep_dur -= 1
        else:
            self.tape_active = False
            self.tape_out_oe = False
            self.config_err |= 1 << 2

    def _step_lane(self, idx: int, uio_raw: int, reflex_trig: bool, reflex_to_ts: bool) -> None:
        lane = self.lanes[idx]
        peer = self.lanes[1 - idx]

        # Snapshot combinational signals BEFORE edge update
        in0 = self._select_input(idx, lane.in0_sel, uio_raw)
        in1 = self._select_input(idx, lane.in1_sel, uio_raw)
        sync_in = self._get_sync_in(idx)
        peer_irq = 1 if peer.irq else 0
        peer_sync_in = peer.peer_sync_pulse

        div_fast = lane.div_int == 0 and lane.div_frac == 0
        tick = lane.en and (div_fast or lane.int_cnt == 0)
        eff_int = 1 if lane.div_int == 0 else lane.div_int
        can_exec = tick and lane.ir_valid and lane.delay_cnt == 0

        # Execute stage combinational evaluation
        stalled = False
        take_jmp = False
        next_pc = (lane.pc + 1) & 0x1FF
        next_delay = 0
        pulse_out = False
        rx_push_val: Optional[int] = None
        tx_pop = False

        # Working copies for commit
        nxt_osr, nxt_osr_cnt = lane.osr, lane.osr_cnt
        nxt_isr, nxt_isr_cnt = lane.isr, lane.isr_cnt
        nxt_x, nxt_y = lane.x, lane.y
        nxt_out_val, nxt_out_oe = lane.out_val, lane.out_oe
        nxt_crc = lane.crc
        nxt_irq = lane.irq
        nxt_sync_latch = lane.peer_sync_latch
        nxt_nrzi = lane.nrzi_state
        nxt_stuff = lane.stuff_cnt
        nxt_manch = lane.manch_phase
        nxt_last_in = lane.last_in_bit
        nxt_lct_tx_s, nxt_lct_rx_s = lane.lct_tx_state, lane.lct_rx_state
        nxt_lct_tx_p, nxt_lct_err = lane.lct_tx_phase, lane.lct_err
        nxt_ts = lane.ts_cap
        nxt_wat = lane.wait_at_target
        nxt_wat_act = False
        nxt_inv_op = False

        if can_exec:
            word = lane.ir
            opcode = (word >> 12) & 0xF
            delay = (word >> 9) & 0x7
            op = word & 0x1FF
            next_delay = delay
            timer_diff = (self.sys_timer - lane.wait_at_target) & 0xFFFF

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
                    nxt_out_val = (nxt_out_val & ~mask) | (val & mask)
                else:
                    nxt_out_oe = (nxt_out_oe & ~mask) | (val & mask)
            elif opcode == OP_OUT:
                dst = (op >> 7) & 3
                pin = (op >> 5) & 3
                cnt = op & 0x1F
                cnt = 8 if cnt == 0 else min(cnt, 8)
                shifted_val = 0
                last_bit = 0
                for _ in range(cnt):
                    if lane.shift_out_msb:
                        bit = (nxt_osr >> 7) & 1
                        nxt_osr = (nxt_osr << 1) & 0xFF
                    else:
                        bit = nxt_osr & 1
                        nxt_osr = (nxt_osr >> 1) & 0xFF
                    shifted_val = ((shifted_val << 1) | bit) & 0xFF
                    last_bit = bit
                nxt_osr_cnt = max(0, nxt_osr_cnt - cnt)
                if dst == 0:
                    nxt_out_val = (nxt_out_val & ~(1 << pin)) | (last_bit << pin)
                elif dst == 1:
                    nxt_x = shifted_val
                elif dst == 2:
                    nxt_y = shifted_val
                else:
                    nxt_out_oe = (nxt_out_oe & ~(1 << pin)) | (last_bit << pin)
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
                        nxt_isr = ((nxt_isr << 1) | bit) & 0xFF
                    else:
                        nxt_isr = ((nxt_isr >> 1) | (bit << 7)) & 0xFF
                nxt_isr_cnt = min(8, nxt_isr_cnt + cnt)
            elif opcode == OP_PUSH:
                iffull = (op >> 8) & 1
                blk = (op >> 7) & 1
                src = (op >> 5) & 3
                if not (iffull and lane.isr_cnt < 8):
                    if len(lane.rx_fifo) >= lane.rx_cap:
                        if blk:
                            stalled = True
                        else:
                            lane.rx_ovf = True
                    else:
                        rx_push_val = (lane.isr, lane.crc & 0xFF, (lane.crc >> 8) & 0xFF, lane.x)[src]
                        if src == 0:
                            nxt_isr = 0
                            nxt_isr_cnt = 0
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
                                nxt_osr = lane.x
                                if dst == 0:
                                    nxt_osr_cnt = 8
                            elif dst == 1:
                                nxt_x = lane.x
                            else:
                                nxt_y = lane.x
                    else:
                        tx_pop = True
                        val = lane.tx_fifo[0]
                        if dst == 0:
                            nxt_osr = val
                            nxt_osr_cnt = 8
                        elif dst == 1:
                            nxt_x = val
                        elif dst == 2:
                            nxt_y = val
                        else:
                            nxt_osr = val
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
                    nxt_x = (lane.x - 1) & 0xFF
                elif cond == 3:
                    take = lane.y != 0
                    nxt_y = (lane.y - 1) & 0xFF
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
                    take_jmp = True
            elif opcode == OP_MOV:
                dst = (op >> 6) & 7
                src = (op >> 3) & 7
                alu = op & 7
                status = (
                    ((1 if len(lane.tx_fifo) == 0 else 0) << 7)
                    | ((1 if len(lane.tx_fifo) >= lane.tx_cap else 0) << 6)
                    | ((1 if len(lane.rx_fifo) == 0 else 0) << 5)
                    | ((1 if len(lane.rx_fifo) >= lane.rx_cap else 0) << 4)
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
                    nxt_x = res
                elif dst == 1:
                    nxt_y = res
                elif dst == 2:
                    nxt_osr = res
                    nxt_osr_cnt = 8
                elif dst == 3:
                    nxt_isr = res
                    nxt_isr_cnt = 0
                elif dst == 4:
                    nxt_out_val = res & 0xF
                elif dst == 5:
                    nxt_out_oe = res & 0xF
                elif dst == 6:
                    nxt_osr_cnt = min(8, res & 0xF)
                else:
                    nxt_isr_cnt = min(8, res & 0xF)
            elif opcode == OP_LDI:
                if (op >> 8) & 1:
                    nxt_y = op & 0xFF
                else:
                    nxt_x = op & 0xFF
            elif opcode == OP_CRC:
                c_op = (op >> 7) & 3
                c_src = (op >> 5) & 3
                if c_op == 0:
                    nxt_crc = crc_init_value(lane.crc_mode)
                elif c_op == 1:
                    if c_src == 0:
                        bit = ((lane.osr >> 7) & 1) if lane.shift_out_msb else (lane.osr & 1)
                    elif c_src == 1:
                        bit = ((lane.isr >> 7) & 1) if lane.shift_in_msb else (lane.isr & 1)
                    elif c_src == 2:
                        bit = in0
                    else:
                        bit = in1
                    nxt_crc = crc_step_bit(lane.crc, bit, lane.crc_mode)
                elif c_op == 2:
                    byte_val = (lane.osr, lane.isr, lane.x, lane.y)[c_src]
                    nxt_crc = crc_step_byte(lane.crc, byte_val, lane.crc_mode)
                else:
                    nxt_crc = 0
            elif opcode == OP_IRQ:
                i_op = (op >> 7) & 3
                if i_op == 0:
                    nxt_irq = True
                elif i_op == 1:
                    nxt_irq = False
                elif i_op == 2:
                    pulse_out = True
                else:
                    if lane.peer_sync_latch:
                        nxt_sync_latch = False
                    else:
                        stalled = True
            elif opcode == OP_LCODE:
                l_mode = (op >> 6) & 7
                lc_bit = ((lane.osr >> 7) & 1) if lane.shift_out_msb else (lane.osr & 1)
                lc_in = in1 if (op & 1) else in0
                if l_mode == 0:
                    pol = op & 1
                    nxt_nrzi = pol
                    nxt_last_in = pol
                    nxt_stuff = 0
                    nxt_manch = 0
                    nxt_lct_tx_s = 0
                    nxt_lct_rx_s = 0
                    nxt_lct_tx_p = 0
                    nxt_lct_err = False
                elif l_mode == 6 or (l_mode == 1 and lane.lct_en):
                    ent = lane.lct_tx_lut[((lane.lct_tx_state & 0xF) << 1) | lc_bit]
                    out_b = ((ent >> 3) & 1) if lane.lct_tx_phase else ((ent >> 2) & 1)
                    if (op >> 4) & 1:
                        nxt_out_val = (nxt_out_val & ~0x3) | ((out_b ^ 1) << 1) | out_b
                    else:
                        pin = op & 3
                        nxt_out_val = (nxt_out_val & ~(1 << pin)) | (out_b << pin)
                    if ((ent >> 1) & 1) and not lane.lct_tx_phase:
                        nxt_lct_tx_p = 1
                    else:
                        nxt_lct_tx_p = 0
                        nxt_lct_tx_s = (ent >> 4) & 0xF
                        if ent & 1:
                            nxt_osr = ((lane.osr << 1) & 0xFF) if lane.shift_out_msb else (lane.osr >> 1)
                            nxt_osr_cnt = max(0, lane.osr_cnt - 1)
                elif l_mode == 7 or (l_mode == 2 and lane.lct_en):
                    ent = lane.lct_rx_lut[((lane.lct_rx_state & 0xF) << 1) | lc_in]
                    nxt_lct_rx_s = (ent >> 4) & 0xF
                    if (ent >> 1) & 1:
                        nxt_lct_err = True
                    if (ent >> 2) & 1:
                        db = (ent >> 3) & 1
                        if lane.shift_in_msb:
                            nxt_isr = ((lane.isr << 1) | db) & 0xFF
                        else:
                            nxt_isr = ((lane.isr >> 1) | (db << 7)) & 0xFF
                        nxt_isr_cnt = min(8, lane.isr_cnt + 1)
                elif l_mode == 1:
                    if ((op >> 5) & 1) and lane.stuff_cnt == 6:
                        lc_out = lane.nrzi_state ^ 1
                        nxt_stuff = 0
                    else:
                        lc_out = lane.nrzi_state if lc_bit else (lane.nrzi_state ^ 1)
                        nxt_osr = ((lane.osr << 1) & 0xFF) if lane.shift_out_msb else (lane.osr >> 1)
                        nxt_osr_cnt = max(0, lane.osr_cnt - 1)
                        nxt_stuff = min(7, lane.stuff_cnt + 1) if lc_bit else 0
                    nxt_nrzi = lc_out
                    if (op >> 4) & 1:
                        nxt_out_val = (nxt_out_val & ~0x3) | ((lc_out ^ 1) << 1) | lc_out
                    else:
                        pin = op & 3
                        nxt_out_val = (nxt_out_val & ~(1 << pin)) | (lc_out << pin)
                elif l_mode == 2:
                    lc_dec = 1 if lc_in == lane.last_in_bit else 0
                    nxt_last_in = lc_in
                    if ((op >> 5) & 1) and lane.stuff_cnt == 6:
                        nxt_stuff = 0
                    else:
                        if lane.shift_in_msb:
                            nxt_isr = ((lane.isr << 1) | lc_dec) & 0xFF
                        else:
                            nxt_isr = ((lane.isr >> 1) | (lc_dec << 7)) & 0xFF
                        nxt_isr_cnt = min(8, lane.isr_cnt + 1)
                        nxt_stuff = min(7, lane.stuff_cnt + 1) if lc_dec else 0
                elif l_mode == 3:
                    thomas = (op >> 5) & 1
                    if lane.manch_phase == 0:
                        lc_out = lc_bit if thomas else (lc_bit ^ 1)
                        nxt_manch = 1
                    else:
                        lc_out = (lc_bit ^ 1) if thomas else lc_bit
                        nxt_osr = ((lane.osr << 1) & 0xFF) if lane.shift_out_msb else (lane.osr >> 1)
                        nxt_osr_cnt = max(0, lane.osr_cnt - 1)
                        nxt_manch = 0
                    if (op >> 4) & 1:
                        nxt_out_val = (nxt_out_val & ~0x3) | ((lc_out ^ 1) << 1) | lc_out
                    else:
                        pin = op & 3
                        nxt_out_val = (nxt_out_val & ~(1 << pin)) | (lc_out << pin)
                elif l_mode == 4:
                    thomas = (op >> 5) & 1
                    if lane.manch_phase == 0:
                        nxt_last_in = lc_in
                        nxt_manch = 1
                    else:
                        lc_dec = lane.last_in_bit if thomas else lc_in
                        if lane.shift_in_msb:
                            nxt_isr = ((lane.isr << 1) | lc_dec) & 0xFF
                        else:
                            nxt_isr = ((lane.isr >> 1) | (lc_dec << 7)) & 0xFF
                        nxt_isr_cnt = min(8, lane.isr_cnt + 1)
                        nxt_manch = 0
                elif l_mode == 5:
                    nxt_x = (
                        (lane.manch_phase << 7)
                        | (lane.nrzi_state << 6)
                        | (lane.last_in_bit << 5)
                        | ((1 if lane.lct_err else 0) << 4)
                        | (lane.lct_tx_phase << 3)
                        | (lane.stuff_cnt & 0x7)
                    )
            elif opcode == OP_TS:
                t_mode = (op >> 6) & 7
                delta = (self.sys_timer - lane.ts_cap) & 0xFFFF
                if t_mode == 0:
                    nxt_ts = self.sys_timer & 0xFFFF
                elif t_mode == 1:
                    edge = (op >> 5) & 1
                    pol = (op >> 4) & 1
                    src = (op >> 2) & 3
                    cur = (in0, in1, sync_in, peer_irq)[src]
                    prv = (lane.prev_in0, lane.prev_in1, lane.prev_sync, lane.prev_peer_irq)[src]
                    cond = (prv != pol and cur == pol) if edge else (cur == pol)
                    if cond:
                        nxt_ts = self.sys_timer & 0xFFFF
                    else:
                        stalled = True
                elif t_mode in (2, 3):
                    if len(lane.rx_fifo) >= lane.rx_cap:
                        if (op >> 5) & 1:
                            stalled = True
                        else:
                            lane.rx_ovf = True
                    else:
                        rx_push_val = (lane.ts_cap & 0xFF) if t_mode == 2 else ((lane.ts_cap >> 8) & 0xFF)
                elif t_mode == 4:
                    nxt_ts = delta
                elif t_mode == 5:
                    nxt_x = lane.ts_cap & 0xFF
                    nxt_y = (lane.ts_cap >> 8) & 0xFF
                elif t_mode == 6:
                    nxt_x = delta & 0xFF
                    nxt_y = (delta >> 8) & 0xFF
                else:
                    nxt_wat = ((lane.y & 0xFF) << 8) | (lane.x & 0xFF)
            elif opcode == OP_JMP9:
                next_pc = op & 0x1FF
                take_jmp = True
            elif opcode == OP_EXT:
                e_mode = (op >> 6) & 7
                if e_mode == 0:
                    nxt_wat_act = True
                    if (timer_diff >> 15) & 1:
                        stalled = True
                    else:
                        nxt_wat_act = False
                elif e_mode == 1:
                    nxt_wat_act = True
                    edge = (op >> 5) & 1
                    pol = (op >> 4) & 1
                    src = (op >> 2) & 3
                    cur = (in0, in1, sync_in, peer_irq)[src]
                    prv = (lane.prev_in0, lane.prev_in1, lane.prev_sync, lane.prev_peer_irq)[src]
                    cond = (prv != pol and cur == pol) if edge else (cur == pol)
                    if cond:
                        nxt_x = 1
                        nxt_ts = self.sys_timer & 0xFFFF
                        nxt_wat_act = False
                    elif not ((timer_diff >> 15) & 1):
                        nxt_x = 0
                        nxt_wat_act = False
                    else:
                        stalled = True
                elif e_mode == 2:
                    if not reflex_trig:
                        stalled = True
                    elif reflex_to_ts:
                        nxt_ts = self.sys_timer & 0xFFFF
                elif e_mode == 3:
                    nxt_lct_tx_s = 0
                    nxt_lct_rx_s = 0
                    nxt_lct_tx_p = 0
                    nxt_lct_err = False
                elif e_mode == 4:
                    nxt_wat = (self.sys_timer + (op & 0x3F)) & 0xFFFF
                elif e_mode in (5, 6):
                    if len(lane.rx_fifo) >= lane.rx_cap:
                        if (op >> 5) & 1:
                            stalled = True
                        else:
                            lane.rx_ovf = True
                    else:
                        rx_push_val = ((lane.crc >> 16) & 0xFF) if e_mode == 5 else ((lane.crc >> 24) & 0xFF)
                else:
                    nxt_x = (
                        ((1 if lane.lct_err else 0) << 7) | (lane.lct_rx_state & 0xF)
                        if (op & 1)
                        else ((1 if lane.lct_err else 0) << 7) | (lane.lct_tx_phase << 6) | (lane.lct_tx_state & 0xF)
                    )
            else:
                nxt_inv_op = True

        # Fetch pipeline combinational signals + 4-entry zero-overhead loop history
        exec_advance = can_exec and (not stalled) and (not take_jmp)
        exec_take_jmp = can_exec and (not stalled) and take_jmp
        tgt_p1 = (next_pc + 1) & 0x1FF
        h_list = list(lane.hist)  # newest at index 0
        loop_hit = False
        hit_w0 = 0
        hit_w1 = 0
        hit_has_w1 = False
        if exec_take_jmp:
            if next_pc == lane.pc:
                loop_hit = True
                hit_w0 = lane.ir
                hit_has_w1 = False
            elif len(h_list) >= 1 and h_list[0][0] == next_pc and lane.pc == tgt_p1:
                loop_hit = True
                hit_w0, hit_w1, hit_has_w1 = h_list[0][1], lane.ir, True
            elif len(h_list) >= 2 and h_list[1][0] == next_pc and h_list[0][0] == tgt_p1:
                loop_hit = True
                hit_w0, hit_w1, hit_has_w1 = h_list[1][1], h_list[0][1], True
            elif len(h_list) >= 3 and h_list[2][0] == next_pc and h_list[1][0] == tgt_p1:
                loop_hit = True
                hit_w0, hit_w1, hit_has_w1 = h_list[2][1], h_list[1][1], True
            elif len(h_list) >= 4 and h_list[3][0] == next_pc and h_list[2][0] == tgt_p1:
                loop_hit = True
                hit_w0, hit_w1, hit_has_w1 = h_list[3][1], h_list[2][1], True

        occ_now = len(lane.pbuf) + (1 if lane.good_d1 else 0) + (1 if lane.good_d2 else 0)
        want_seq = lane.en and (occ_now < 3)
        fetch_ren = True if exec_take_jmp else want_seq
        if exec_take_jmp:
            fetch_addr = ((next_pc + 2) if hit_has_w1 else tgt_p1) & 0x1FF if loop_hit else next_pc
        else:
            fetch_addr = lane.fetch_pc
        incoming_valid = lane.good_d2 and lane.sram_dout_valid_r
        incoming_word = lane.sram_dout_r

        # Snapshot pre-edge flags so Python mutations never leak into execute commit
        was_ir_valid = lane.ir_valid
        was_pc = lane.pc
        was_ir = lane.ir

        # === COMMIT ALL SEQUENTIAL UPDATES FOR THIS CLOCK EDGE ===
        # 1. SRAM macro + sram_subsystem registered stage
        new_dout = lane.imem[lane.sram_addr_r] if lane.sram_ren_r else lane.sram_dout_r
        new_dout_valid = lane.sram_ren_r
        new_sram_ren = lane.en and fetch_ren
        new_sram_addr = fetch_addr if new_sram_ren else lane.sram_addr_r
        lane.sram_dout_r = new_dout
        lane.sram_dout_valid_r = new_dout_valid
        lane.sram_ren_r = new_sram_ren
        lane.sram_addr_r = new_sram_addr

        # 2. Lane fetch pipeline update
        if not lane.en:
            lane.good_d1 = False
            lane.good_d2 = False
            lane.hist.clear()
            if not lane.ir_valid and not lane.pbuf:
                lane.fetch_pc = lane.pc
        elif exec_take_jmp:
            lane.pbuf.clear()
            if loop_hit:
                lane.ir = hit_w0
                lane.ir_valid = True
                if hit_has_w1:
                    lane.pbuf.append(hit_w1)
                    lane.fetch_pc = (next_pc + 3) & 0x1FF
                else:
                    lane.fetch_pc = (next_pc + 2) & 0x1FF
            else:
                lane.ir_valid = False
                lane.fetch_pc = (next_pc + 1) & 0x1FF
            lane.good_d1 = True
            lane.good_d2 = False
        else:
            lane.good_d2 = lane.good_d1
            lane.good_d1 = want_seq
            if want_seq:
                lane.fetch_pc = (lane.fetch_pc + 1) & 0x1FF

            consume = exec_advance or (not lane.ir_valid)
            if consume and incoming_valid:
                if lane.pbuf:
                    lane.ir = lane.pbuf.popleft()
                    lane.pbuf.append(incoming_word)
                else:
                    lane.ir = incoming_word
                lane.ir_valid = True
            elif incoming_valid and not consume:
                if len(lane.pbuf) < 3:
                    lane.pbuf.append(incoming_word)
            elif consume and not incoming_valid:
                if lane.pbuf:
                    lane.ir = lane.pbuf.popleft()
                    lane.ir_valid = True
                elif exec_advance:
                    lane.ir_valid = False

        # 3. Divider + bounded CDR
        cdr_edge = in0 != lane.cdr_prev_in0
        lane.cdr_prev_in0 = in0
        if lane.en:
            if lane.cdr_en and cdr_edge and eff_int >= 4:
                lane.int_cnt = eff_int >> 1
                lane.frac_acc = 0
            elif div_fast:
                lane.int_cnt = 0
                lane.frac_acc = 0
            elif lane.int_cnt == 0:
                s = lane.frac_acc + lane.div_frac
                lane.frac_acc = s & 0xFF
                lane.int_cnt = eff_int - 1 + ((s >> 8) & 1)
            else:
                lane.int_cnt -= 1

        # 4. Commit execute stage (uses pre-edge was_ir_valid to match Verilog <=)
        lane.peer_sync_pulse = False
        lane.invalid_op_err = False
        if tick and was_ir_valid:
            lane.ticks += 1
            if lane.delay_cnt > 0:
                lane.delay_cnt -= 1
            else:
                lane.osr, lane.osr_cnt = nxt_osr, nxt_osr_cnt
                lane.isr, lane.isr_cnt = nxt_isr, nxt_isr_cnt
                lane.x, lane.y = nxt_x, nxt_y
                lane.out_val, lane.out_oe = nxt_out_val, nxt_out_oe
                lane.crc = nxt_crc
                lane.irq = nxt_irq
                lane.peer_sync_latch = nxt_sync_latch
                lane.peer_sync_pulse = pulse_out
                lane.nrzi_state = nxt_nrzi
                lane.stuff_cnt = nxt_stuff
                lane.manch_phase = nxt_manch
                lane.last_in_bit = nxt_last_in
                lane.lct_tx_state, lane.lct_rx_state = nxt_lct_tx_s, nxt_lct_rx_s
                lane.lct_tx_phase, lane.lct_err = nxt_lct_tx_p, nxt_lct_err
                lane.ts_cap = nxt_ts
                lane.wait_at_target = nxt_wat
                lane.wait_at_active = nxt_wat_act
                lane.invalid_op_err = nxt_inv_op
                if tx_pop and lane.tx_fifo:
                    lane.tx_fifo.popleft()
                if rx_push_val is not None and len(lane.rx_fifo) < lane.rx_cap:
                    lane.rx_fifo.append(rx_push_val & 0xFF)
                if not stalled:
                    lane.hist.appendleft((was_pc, was_ir))
                    while len(lane.hist) > 4:
                        lane.hist.pop()
                    lane.pc = next_pc
                    lane.delay_cnt = next_delay
                    lane.inst_executed += 1
            lane.prev_in0 = in0
            lane.prev_in1 = in1
            lane.prev_sync = sync_in
            lane.prev_peer_irq = peer_irq
        elif reflex_trig and reflex_to_ts:
            lane.ts_cap = self.sys_timer & 0xFFFF

        if peer_sync_in or (reflex_trig and not reflex_to_ts):
            lane.peer_sync_latch = True

    def step(self, hook: Optional[Callable[["ProtocolSim"], None]] = None) -> None:
        """Advance the entire v3-peak ASIC by exactly 1 system clock cycle."""
        if not self.rst_n:
            self.rst_sync1 = 0
            self.rst_sync2 = 0
            self.pad_out = 0
            self.pad_oe = 0
            self.sys_timer = 0
            for ln in self.lanes:
                ln.soft_reset()
            self.cycle += 1
            if hook is not None:
                hook(self)
            return

        uio_raw = self.resolve_uio_bus()

        # Reflex crossbar (from registered sources)
        l0_trig = self._eval_reflex(self.reflex_cfg0 & 0x7, self.lanes[1].peer_sync_pulse)
        l0_ts = bool((self.reflex_cfg0 >> 3) & 1)
        l1_trig = self._eval_reflex((self.reflex_cfg0 >> 4) & 0x7, self.lanes[0].peer_sync_pulse)
        l1_ts = bool((self.reflex_cfg0 >> 7) & 1)
        any_sync = self.lanes[0].peer_sync_pulse or self.lanes[1].peer_sync_pulse
        tape_start = True if (self.reflex_cfg1 & 0x7) == 0 else self._eval_reflex(self.reflex_cfg1 & 0x7, any_sync)
        tape_stop = self._eval_reflex((self.reflex_cfg1 >> 4) & 0x7, any_sync)

        # Next registered pad outputs computed from current lane outputs (before edge commit)
        nxt_pad_out, nxt_pad_oe, clash = self._compute_next_pads()

        # Advance both lanes simultaneously against same cycle snapshot
        # (Snapshot peer flags to prevent execution-order leakage)
        p0_irq, p1_irq = self.lanes[0].irq, self.lanes[1].irq
        p0_sync, p1_sync = self.lanes[0].peer_sync_pulse, self.lanes[1].peer_sync_pulse
        # Temporarily hold peer snapshots while stepping Lane 0 then Lane 1
        saved_l0_irq, saved_l0_sync = self.lanes[0].irq, self.lanes[0].peer_sync_pulse
        self._step_lane(0, uio_raw, l0_trig, l0_ts)
        new_l0_irq, new_l0_sync = self.lanes[0].irq, self.lanes[0].peer_sync_pulse
        self.lanes[0].irq, self.lanes[0].peer_sync_pulse = p0_irq, p0_sync
        self._step_lane(1, uio_raw, l1_trig, l1_ts)
        self.lanes[0].irq, self.lanes[0].peer_sync_pulse = new_l0_irq, new_l0_sync
        _ = (p1_irq, p1_sync, saved_l0_irq, saved_l0_sync)

        self._step_tape(tape_start, tape_stop)

        if clash:
            self.config_err |= 1 << 4
        if self.lanes[0].invalid_op_err:
            self.config_err |= 1 << 6
        if self.lanes[1].invalid_op_err:
            self.config_err |= 1 << 7
        if any((ln.tx_ovf or ln.tx_uvf or ln.rx_ovf or ln.rx_uvf) for ln in self.lanes):
            self.config_err |= 1 << 5

        self.pad_out = nxt_pad_out
        self.pad_oe = nxt_pad_oe
        self.rst_sync2 = self.rst_sync1
        self.rst_sync1 = 1

        self.ext_rise_evt = (not self._prev_uio0_s) and bool(self._uio_sync2 & 1)
        self.ext_fall_evt = bool(self._prev_uio0_s) and (not (self._uio_sync2 & 1))
        self._prev_uio0_s = self._uio_sync2 & 1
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
