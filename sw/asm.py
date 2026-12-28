"""Assembler & Disassembler for the Dual-Lane Deterministic Protocol Engine.

Compiles human-readable `.asm` protocol programs into 16-bit machine code words,
plus per-lane configuration metadata (divider, shift direction, CRC mode, input
mapping, and global pin crossbar settings).

Instruction encoding (16 bits):
    [15:12] OPCODE  (4 bits: 0x0..0xB)
    [11:9]  DELAY   (3 bits: 0..7 extra ticks after execution)
    [8:0]   OPERAND (9 bits, instruction-specific)
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

IMEM_DEPTH = 512
CHIP_ID_V3 = 0xA6
MAGIC_ID_V3 = 0x50453300

# ---------------------------------------------------------------------------
# Opcode constants (match docs/isa.md v3-peak)
# ---------------------------------------------------------------------------
OP_NOP = 0x0
OP_WAIT = 0x1
OP_SET = 0x2
OP_OUT = 0x3
OP_IN = 0x4
OP_PUSH = 0x5
OP_PULL = 0x6
OP_JMP = 0x7
OP_MOV = 0x8
OP_LDI = 0x9
OP_CRC = 0xA
OP_IRQ = 0xB
OP_LCODE = 0xC
OP_TS = 0xD
OP_JMP9 = 0xE
OP_EXT = 0xF

OPCODE_NAMES = {
    OP_NOP: "NOP",
    OP_WAIT: "WAIT",
    OP_SET: "SET",
    OP_OUT: "OUT",
    OP_IN: "IN",
    OP_PUSH: "PUSH",
    OP_PULL: "PULL",
    OP_JMP: "JMP",
    OP_MOV: "MOV",
    OP_LDI: "LDI",
    OP_CRC: "CRC",
    OP_IRQ: "IRQ",
    OP_LCODE: "LCODE",
    OP_TS: "TS",
    OP_JMP9: "JMP9",
    OP_EXT: "EXT",
}

# WAIT sources
WAIT_SRC = {
    "IN0": 0,
    "PIN0": 0,
    "IN1": 1,
    "PIN1": 1,
    "SYNC": 2,
    "SYNC_IN": 2,
    "PEER_IRQ": 3,
    "PEER": 3,
}

# OUT destinations
OUT_DST = {
    "PIN0": (0, 0),
    "PIN1": (0, 1),
    "PIN2": (0, 2),
    "PIN3": (0, 3),
    "X": (1, 0),
    "Y": (2, 0),
    "OE0": (3, 0),
    "OE1": (3, 1),
    "OE2": (3, 2),
    "OE3": (3, 3),
    "PIN0_OE": (3, 0),
    "PIN1_OE": (3, 1),
    "PIN2_OE": (3, 2),
    "PIN3_OE": (3, 3),
}

# IN sources
IN_SRC = {
    "IN0": 0,
    "PIN0": 0,
    "IN1": 1,
    "PIN1": 1,
    "X": 2,
    "Y": 3,
}

# PUSH sources
PUSH_SRC = {
    "ISR": 0,
    "CRC_LO": 1,
    "CRC_HI": 2,
    "X": 3,
}

# PULL destinations
PULL_DST = {
    "OSR": 0,
    "X": 1,
    "Y": 2,
    "OSR_RAW": 3,
}

# JMP conditions
JMP_COND = {
    "ALWAYS": 0,
    "X==0": 1,
    "!X": 1,
    "X--": 2,
    "X--!=0": 2,
    "Y--": 3,
    "Y--!=0": 3,
    "IN0": 4,
    "PIN0": 4,
    "IN1": 5,
    "PIN1": 5,
    "!TXE": 6,
    "TX_NE": 6,
    "OSR": 7,
    "OSR_NE": 7,
}

# MOV registers and ALU ops
MOV_DST = {
    "X": 0,
    "Y": 1,
    "OSR": 2,
    "ISR": 3,
    "OUT": 4,
    "OUT_VAL": 4,
    "OE": 5,
    "OUT_OE": 5,
    "OSR_CNT": 6,
    "ISR_CNT": 7,
}

MOV_SRC = {
    "X": 0,
    "Y": 1,
    "OSR": 2,
    "ISR": 3,
    "CRC_LO": 4,
    "CRC_HI": 5,
    "STATUS": 6,
    "ZERO": 7,
    "0": 7,
}

MOV_OP = {
    "": 0,
    "COPY": 0,
    "INV": 1,
    "~": 1,
    "REV": 2,
    "BITREV": 2,
    "DEC": 3,
    "INC": 4,
}

# CRC ops and sources (3-bit mode: {cfg[7], cfg[5:4]})
CRC_MODE = {
    "CRC8": 0,
    "CRC8_SMBUS": 0,
    "CRC16": 1,
    "CRC16_CCITT": 1,
    "CRC15": 2,
    "CRC15_CAN": 2,
    "CRC8_MAXIM": 3,
    "CRC8_1WIRE": 3,
    "CRC5": 4,
    "CRC5_USB": 4,
    "CRC16_USB": 5,
    "CRC32": 6,
    "CRC32_IEEE": 6,
}

CRC_OP = {
    "RESET": 0,
    "INIT": 0,
    "BIT": 1,
    "FEED1": 1,
    "BYTE": 2,
    "FEED8": 2,
    "ZERO": 3,
    "RESET_ZERO": 3,
}

CRC_SRC_1BIT = {"OSR": 0, "ISR": 1, "IN0": 2, "PIN0": 2, "IN1": 3, "PIN1": 3}
CRC_SRC_8BIT = {"OSR": 0, "ISR": 1, "X": 2, "Y": 3}

# IRQ ops
IRQ_OP = {
    "SET": 0,
    "CLR": 1,
    "CLEAR": 1,
    "SYNC": 2,
    "PULSE": 2,
    "WAIT": 3,
    "WAIT_SYNC": 3,
}

# Crossbar input / output selectors
IN_PIN_SEL = {
    **{f"UIO{i}": i for i in range(8)},
    **{f"EXT{i}": 8 + i for i in range(5)},
    **{f"UI{3 + i}": 8 + i for i in range(5)},
    "L0_LOOP": 13,
    "L1_LOOP": 14,
    "ZERO": 15,
    "0": 15,
}

OUT_PIN_SEL = {
    **{f"L0_{i}": i for i in range(4)},
    **{f"L1_{i}": 4 + i for i in range(4)},
    "ZERO": 8,
    "0": 8,
    "ONE": 9,
    "1": 9,
    "HIZ": 10,
    "Z": 10,
}


class AssemblyError(ValueError):
    """Raised when an assembly program contains a syntax or semantic error."""


@dataclass
class LaneProgram:
    """Assembled program and hardware configuration for a single lane."""

    words: List[int] = field(default_factory=list)
    labels: Dict[str, int] = field(default_factory=dict)
    div_int: int = 1
    div_frac: int = 0
    shift_out_msb: bool = False
    shift_in_msb: bool = False
    sync_bypass: bool = False
    crc_mode: int = 0
    irq_en: bool = True
    in0_sel: int = 0
    in1_sel: int = 1
    initial_tx: List[int] = field(default_factory=list)
    source_lines: List[Tuple[int, str]] = field(default_factory=list)
    lct_en: bool = False
    cdr_en: bool = False
    fjoin_tx: bool = False
    fjoin_rx: bool = False
    lct_tx_lut: List[int] = field(default_factory=lambda: [((i & 1) << 3) | ((i & 1) << 2) | 1 for i in range(32)])
    lct_rx_lut: List[int] = field(default_factory=lambda: [((i & 1) << 3) | (1 << 2) for i in range(32)])

    @property
    def cfg_byte(self) -> int:
        """Pack LANE_CFG register (bit 0 EN left 0 until started; bit 7 = CRC_MODE[2])."""
        return (
            ((1 if self.shift_out_msb else 0) << 1)
            | ((1 if self.shift_in_msb else 0) << 2)
            | ((1 if self.sync_bypass else 0) << 3)
            | ((self.crc_mode & 0x3) << 4)
            | ((1 if self.irq_en else 0) << 6)
            | (((self.crc_mode >> 2) & 0x1) << 7)
        )

    @property
    def cfg2_byte(self) -> int:
        """Pack L*_CFG2 register: [0]=lct_en, [1]=cdr_en, [2]=fjoin_tx, [3]=fjoin_rx."""
        return (
            (1 if self.lct_en else 0)
            | ((1 if self.cdr_en else 0) << 1)
            | ((1 if self.fjoin_tx else 0) << 2)
            | ((1 if self.fjoin_rx else 0) << 3)
        )

    @property
    def in_sel_byte(self) -> int:
        """Pack IN_SEL register: [3:0]=in0, [7:4]=in1."""
        return (self.in0_sel & 0xF) | ((self.in1_sel & 0xF) << 4)


@dataclass
class AssembledProgram:
    """Complete assembled configuration for both lanes and the crossbar."""

    lanes: Dict[int, LaneProgram] = field(
        default_factory=lambda: {0: LaneProgram(in0_sel=0, in1_sel=1), 1: LaneProgram(in0_sel=4, in1_sel=5)}
    )
    od_mask: int = 0x00
    xbar_sel: List[int] = field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6, 7])
    pin_owner: int = 0xAA55  # uio[3:0]=L0 (01), uio[7:4]=L1 (10)
    reflex_cfg0: int = 0x00
    reflex_cfg1: int = 0x00
    tape_ctrl: int = 0x00
    tape_div: int = 0

    def xbar_sel_bytes(self) -> List[int]:
        """Return 4 packed bytes for XBAR_SEL_1_0 .. XBAR_SEL_7_6."""
        return [
            (self.xbar_sel[0] & 0xF) | ((self.xbar_sel[1] & 0xF) << 4),
            (self.xbar_sel[2] & 0xF) | ((self.xbar_sel[3] & 0xF) << 4),
            (self.xbar_sel[4] & 0xF) | ((self.xbar_sel[5] & 0xF) << 4),
            (self.xbar_sel[6] & 0xF) | ((self.xbar_sel[7] & 0xF) << 4),
        ]

    def to_dict(self) -> dict:
        """Serialize program and configs to a JSON-compatible dictionary."""
        return {
            "chip_id": f"0x{CHIP_ID_V3:02X}",
            "magic_id": f"0x{MAGIC_ID_V3:08X}",
            "od_mask": self.od_mask,
            "xbar_sel": self.xbar_sel,
            "pin_owner": self.pin_owner,
            "reflex_cfg0": self.reflex_cfg0,
            "reflex_cfg1": self.reflex_cfg1,
            "tape_ctrl": self.tape_ctrl,
            "tape_div": self.tape_div,
            "lanes": {
                str(idx): {
                    "words": [f"0x{w:04X}" for w in lane.words],
                    "labels": lane.labels,
                    "div_int": lane.div_int,
                    "div_frac": lane.div_frac,
                    "cfg_byte": lane.cfg_byte,
                    "cfg2_byte": lane.cfg2_byte,
                    "in_sel_byte": lane.in_sel_byte,
                    "in0_sel": lane.in0_sel,
                    "in1_sel": lane.in1_sel,
                    "shift_out_msb": lane.shift_out_msb,
                    "shift_in_msb": lane.shift_in_msb,
                    "sync_bypass": lane.sync_bypass,
                    "crc_mode": lane.crc_mode,
                    "irq_en": lane.irq_en,
                    "lct_en": lane.lct_en,
                    "cdr_en": lane.cdr_en,
                    "fjoin_tx": lane.fjoin_tx,
                    "fjoin_rx": lane.fjoin_rx,
                    "initial_tx": lane.initial_tx,
                }
                for idx, lane in self.lanes.items()
            },
        }


# ---------------------------------------------------------------------------
# Encoding helpers
# ---------------------------------------------------------------------------
def encode_inst(opcode: int, delay: int, operand: int) -> int:
    """Pack opcode [15:12], delay [11:9], operand [8:0] into a 16-bit word."""
    if not (0 <= opcode <= 0xF):
        raise AssemblyError(f"Opcode out of range: {opcode}")
    if not (0 <= delay <= 7):
        raise AssemblyError(f"Delay [{delay}] out of range (must be 0..7)")
    if not (0 <= operand <= 0x1FF):
        raise AssemblyError(f"Operand out of range: 0x{operand:X}")
    return ((opcode & 0xF) << 12) | ((delay & 0x7) << 9) | (operand & 0x1FF)


def _parse_int(token: str, consts: Dict[str, int], lineno: int) -> int:
    tok = token.strip()
    if tok in consts:
        return consts[tok]
    if tok.upper() in consts:
        return consts[tok.upper()]
    try:
        return int(tok, 0)
    except ValueError as exc:
        raise AssemblyError(f"Line {lineno}: invalid integer or constant '{token}'") from exc


def _split_args(arg_str: str) -> List[str]:
    if not arg_str.strip():
        return []
    return [part.strip() for part in arg_str.split(",") if part.strip()]


def _parse_kv(arg_str: str) -> Dict[str, str]:
    pairs: Dict[str, str] = {}
    for item in _split_args(arg_str):
        if "=" not in item:
            raise AssemblyError(f"Expected key=value in directive argument '{item}'")
        k, v = item.split("=", 1)
        pairs[k.strip().lower()] = v.strip()
    return pairs


def _extract_delay(line: str, lineno: int) -> Tuple[str, int]:
    """Strip optional trailing `[N]` delay specifier (0..7)."""
    match = re.search(r"\[(\d+)\]\s*$", line)
    if not match:
        return line.strip(), 0
    delay = int(match.group(1))
    if not (0 <= delay <= 7):
        raise AssemblyError(f"Line {lineno}: delay [{delay}] out of range (0..7)")
    return line[: match.start()].strip(), delay


def _strip_comment(raw_line: str) -> str:
    # Support `;` and `#` comments
    for marker in (";", "#"):
        idx = raw_line.find(marker)
        if idx != -1:
            raw_line = raw_line[:idx]
    return raw_line.strip()


def _parse_bool(val: str, lineno: int) -> bool:
    up = val.upper()
    if up in ("1", "TRUE", "YES", "ON"):
        return True
    if up in ("0", "FALSE", "NO", "OFF"):
        return False
    raise AssemblyError(f"Line {lineno}: invalid boolean '{val}'")


# ---------------------------------------------------------------------------
# Instruction parser
# ---------------------------------------------------------------------------
def _assemble_instruction(
    text: str,
    delay: int,
    labels: Dict[str, int],
    consts: Dict[str, int],
    lineno: int,
) -> int:
    parts = text.split(None, 1)
    mnemonic = parts[0].upper()
    args = _split_args(parts[1]) if len(parts) > 1 else []

    if mnemonic == "NOP":
        return encode_inst(OP_NOP, delay, 0)

    if mnemonic == "WAIT":
        # WAIT <pol 0|1>, <src: in0|in1|sync|peer> [, edge|level]
        if len(args) < 2 or len(args) > 3:
            raise AssemblyError(f"Line {lineno}: WAIT expects (pol, src[, level|edge])")
        pol = _parse_int(args[0], consts, lineno)
        if pol not in (0, 1):
            raise AssemblyError(f"Line {lineno}: WAIT polarity must be 0 or 1")
        src_name = args[1].upper()
        if src_name not in WAIT_SRC:
            raise AssemblyError(f"Line {lineno}: unknown WAIT source '{args[1]}'")
        edge = 0
        if len(args) == 3:
            mode = args[2].upper()
            if mode == "EDGE":
                edge = 1
            elif mode == "LEVEL":
                edge = 0
            else:
                raise AssemblyError(f"Line {lineno}: WAIT mode must be 'level' or 'edge'")
        operand = (pol << 8) | (WAIT_SRC[src_name] << 6) | (edge << 5)
        return encode_inst(OP_WAIT, delay, operand)

    if mnemonic == "SET":
        # SET val|oe, mask, value
        if len(args) != 3:
            raise AssemblyError(f"Line {lineno}: SET expects (val|oe, mask, value)")
        tgt_name = args[0].upper()
        if tgt_name in ("VAL", "PINS", "OUT"):
            tgt = 0
        elif tgt_name in ("OE", "DIR", "PINDIRS"):
            tgt = 1
        else:
            raise AssemblyError(f"Line {lineno}: SET target must be 'val' or 'oe'")
        mask = _parse_int(args[1], consts, lineno)
        val = _parse_int(args[2], consts, lineno)
        if not (0 <= mask <= 0xF) or not (0 <= val <= 0xF):
            raise AssemblyError(f"Line {lineno}: SET mask/value must fit in 4 bits (0..0xF)")
        operand = (tgt << 8) | (mask << 4) | val
        return encode_inst(OP_SET, delay, operand)

    if mnemonic == "OUT":
        # OUT <dst: pin0..pin3|oe0..oe3|X|Y>, <cnt 1..8>
        if len(args) != 2:
            raise AssemblyError(f"Line {lineno}: OUT expects (dst, bit_count)")
        dst_name = args[0].upper()
        if dst_name not in OUT_DST:
            raise AssemblyError(f"Line {lineno}: unknown OUT destination '{args[0]}'")
        cnt = _parse_int(args[1], consts, lineno)
        if not (1 <= cnt <= 8):
            raise AssemblyError(f"Line {lineno}: OUT bit_count must be 1..8")
        dst_code, pin_idx = OUT_DST[dst_name]
        cnt_field = 0 if cnt == 8 else cnt
        operand = (dst_code << 7) | (pin_idx << 5) | cnt_field
        return encode_inst(OP_OUT, delay, operand)

    if mnemonic == "IN":
        # IN <src: in0|in1|X|Y>, <cnt 1..8>
        if len(args) != 2:
            raise AssemblyError(f"Line {lineno}: IN expects (src, bit_count)")
        src_name = args[0].upper()
        if src_name not in IN_SRC:
            raise AssemblyError(f"Line {lineno}: unknown IN source '{args[0]}'")
        cnt = _parse_int(args[1], consts, lineno)
        if not (1 <= cnt <= 8):
            raise AssemblyError(f"Line {lineno}: IN bit_count must be 1..8")
        cnt_field = 0 if cnt == 8 else cnt
        operand = (IN_SRC[src_name] << 7) | cnt_field
        return encode_inst(OP_IN, delay, operand)

    if mnemonic == "PUSH":
        # PUSH [iffull] [blk|noblk] [src: isr|crc_lo|crc_hi|x]
        tokens = [t.upper() for t in re.split(r"[\s,]+", parts[1].strip())] if len(parts) > 1 else []
        iffull = 0
        blk = 0
        src = 0
        for tok in tokens:
            if tok == "IFFULL":
                iffull = 1
            elif tok == "BLK":
                blk = 1
            elif tok == "NOBLK":
                blk = 0
            elif tok in PUSH_SRC:
                src = PUSH_SRC[tok]
            else:
                raise AssemblyError(f"Line {lineno}: unknown PUSH modifier '{tok}'")
        operand = (iffull << 8) | (blk << 7) | (src << 5)
        return encode_inst(OP_PUSH, delay, operand)

    if mnemonic == "PULL":
        # PULL [ifempty] [blk|noblk] [dst: osr|x|y|osr_raw]
        tokens = [t.upper() for t in re.split(r"[\s,]+", parts[1].strip())] if len(parts) > 1 else []
        ifempty = 0
        blk = 0
        dst = 0
        for tok in tokens:
            if tok == "IFEMPTY":
                ifempty = 1
            elif tok == "BLK":
                blk = 1
            elif tok == "NOBLK":
                blk = 0
            elif tok in PULL_DST:
                dst = PULL_DST[tok]
            else:
                raise AssemblyError(f"Line {lineno}: unknown PULL modifier '{tok}'")
        operand = (ifempty << 8) | (blk << 7) | (dst << 5)
        return encode_inst(OP_PULL, delay, operand)

    if mnemonic == "JMP":
        # JMP <target>  OR  JMP <cond>, <target>
        if len(args) == 1:
            cond_name = "ALWAYS"
            target_tok = args[0]
        elif len(args) == 2:
            cond_name = args[0].upper()
            target_tok = args[1]
        else:
            raise AssemblyError(f"Line {lineno}: JMP expects ([cond,] target)")
        if cond_name not in JMP_COND:
            raise AssemblyError(f"Line {lineno}: unknown JMP condition '{cond_name}'")
        if target_tok in labels:
            target = labels[target_tok]
        else:
            target = _parse_int(target_tok, consts, lineno)
        if cond_name == "ALWAYS" and target > 63:
            if target >= IMEM_DEPTH:
                raise AssemblyError(f"Line {lineno}: JMP target {target} out of range (0..{IMEM_DEPTH - 1})")
            return encode_inst(OP_JMP9, delay, target)
        if not (0 <= target <= 63):
            raise AssemblyError(f"Line {lineno}: conditional JMP target {target} out of range (0..63)")
        operand = (JMP_COND[cond_name] << 6) | target
        return encode_inst(OP_JMP, delay, operand)

    if mnemonic == "JMP9":
        if len(args) != 1:
            raise AssemblyError(f"Line {lineno}: JMP9 expects (target)")
        target = labels[args[0]] if args[0] in labels else _parse_int(args[0], consts, lineno)
        if not (0 <= target < IMEM_DEPTH):
            raise AssemblyError(f"Line {lineno}: JMP9 target {target} out of range (0..{IMEM_DEPTH - 1})")
        return encode_inst(OP_JMP9, delay, target)

    if mnemonic == "MOV":
        # MOV <dst>, <src> [, op: copy|inv|rev|dec|inc]
        if len(args) not in (2, 3):
            raise AssemblyError(f"Line {lineno}: MOV expects (dst, src[, op])")
        dst_name = args[0].upper()
        src_name = args[1].upper()
        op_name = args[2].upper() if len(args) == 3 else ""
        if dst_name not in MOV_DST:
            raise AssemblyError(f"Line {lineno}: unknown MOV destination '{args[0]}'")
        if src_name not in MOV_SRC:
            raise AssemblyError(f"Line {lineno}: unknown MOV source '{args[1]}'")
        if op_name not in MOV_OP:
            raise AssemblyError(f"Line {lineno}: unknown MOV op '{op_name}'")
        operand = (MOV_DST[dst_name] << 6) | (MOV_SRC[src_name] << 3) | MOV_OP[op_name]
        return encode_inst(OP_MOV, delay, operand)

    if mnemonic == "LDI":
        # LDI X|Y, <imm8>
        if len(args) != 2:
            raise AssemblyError(f"Line {lineno}: LDI expects (X|Y, imm8)")
        dst_name = args[0].upper()
        if dst_name == "X":
            dst = 0
        elif dst_name == "Y":
            dst = 1
        else:
            raise AssemblyError(f"Line {lineno}: LDI destination must be X or Y")
        imm = _parse_int(args[1], consts, lineno)
        if not (0 <= imm <= 0xFF):
            raise AssemblyError(f"Line {lineno}: LDI immediate {imm} out of range (0..255)")
        operand = (dst << 8) | imm
        return encode_inst(OP_LDI, delay, operand)

    if mnemonic == "CRC":
        # CRC reset | zero | bit <src> | byte <src>
        tokens = [t.upper() for t in re.split(r"[\s,]+", parts[1].strip())] if len(parts) > 1 else []
        if not tokens:
            raise AssemblyError(f"Line {lineno}: CRC expects (reset|zero|bit src|byte src)")
        op_name = tokens[0]
        if op_name not in CRC_OP:
            raise AssemblyError(f"Line {lineno}: unknown CRC op '{tokens[0]}'")
        op = CRC_OP[op_name]
        src = 0
        if op == 1:
            if len(tokens) != 2 or tokens[1] not in CRC_SRC_1BIT:
                raise AssemblyError(f"Line {lineno}: CRC bit expects src in {sorted(CRC_SRC_1BIT)}")
            src = CRC_SRC_1BIT[tokens[1]]
        elif op == 2:
            if len(tokens) != 2 or tokens[1] not in CRC_SRC_8BIT:
                raise AssemblyError(f"Line {lineno}: CRC byte expects src in {sorted(CRC_SRC_8BIT)}")
            src = CRC_SRC_8BIT[tokens[1]]
        operand = (op << 7) | (src << 5)
        return encode_inst(OP_CRC, delay, operand)

    if mnemonic == "IRQ":
        # IRQ set | clr | sync | wait
        if len(args) != 1 or args[0].upper() not in IRQ_OP:
            raise AssemblyError(f"Line {lineno}: IRQ expects (set|clr|sync|wait)")
        operand = IRQ_OP[args[0].upper()] << 7
        return encode_inst(OP_IRQ, delay, operand)

    if mnemonic == "LCODE":
        # LCODE reset [, 0|1]
        # LCODE nrzi_tx [, stuff] [, diff | pin0..pin3]
        # LCODE nrzi_rx [, stuff] [, in0|in1]
        # LCODE manch_tx [, ieee|thomas] [, diff | pin0..pin3]
        # LCODE manch_rx [, ieee|thomas] [, in0|in1]
        # LCODE stat
        tokens = [t.upper() for t in re.split(r"[\s,]+", parts[1].strip())] if len(parts) > 1 else []
        if not tokens:
            raise AssemblyError(f"Line {lineno}: LCODE expects a sub-op")
        sub = tokens[0]
        if sub == "RESET":
            init_val = 1
            if len(tokens) > 2:
                raise AssemblyError(f"Line {lineno}: LCODE reset takes at most 1 polarity arg")
            if len(tokens) == 2:
                init_val = _parse_int(tokens[1], consts, lineno)
                if init_val not in (0, 1):
                    raise AssemblyError(f"Line {lineno}: LCODE reset polarity must be 0 or 1")
            return encode_inst(OP_LCODE, delay, init_val)
        if sub == "STAT":
            return encode_inst(OP_LCODE, delay, 5 << 6)
        if sub == "NRZI_TX":
            stuff = 0
            diff = 0
            pin = 0
            for tok in tokens[1:]:
                if tok in ("STUFF", "USB"):
                    stuff = 1
                elif tok == "DIFF":
                    diff = 1
                elif tok in ("PIN0", "PIN1", "PIN2", "PIN3"):
                    pin = int(tok[3])
                else:
                    raise AssemblyError(f"Line {lineno}: unknown LCODE nrzi_tx flag '{tok}'")
            return encode_inst(OP_LCODE, delay, (1 << 6) | (stuff << 5) | (diff << 4) | pin)
        if sub == "NRZI_RX":
            unstuff = 0
            in_sel = 0
            for tok in tokens[1:]:
                if tok in ("STUFF", "UNSTUFF", "USB"):
                    unstuff = 1
                elif tok in ("IN0", "PIN0"):
                    in_sel = 0
                elif tok in ("IN1", "PIN1"):
                    in_sel = 1
                else:
                    raise AssemblyError(f"Line {lineno}: unknown LCODE nrzi_rx flag '{tok}'")
            return encode_inst(OP_LCODE, delay, (2 << 6) | (unstuff << 5) | in_sel)
        if sub == "MANCH_TX":
            thomas = 0
            diff = 0
            pin = 0
            for tok in tokens[1:]:
                if tok == "THOMAS":
                    thomas = 1
                elif tok == "IEEE":
                    thomas = 0
                elif tok == "DIFF":
                    diff = 1
                elif tok in ("PIN0", "PIN1", "PIN2", "PIN3"):
                    pin = int(tok[3])
                else:
                    raise AssemblyError(f"Line {lineno}: unknown LCODE manch_tx flag '{tok}'")
            return encode_inst(OP_LCODE, delay, (3 << 6) | (thomas << 5) | (diff << 4) | pin)
        if sub == "MANCH_RX":
            thomas = 0
            in_sel = 0
            for tok in tokens[1:]:
                if tok == "THOMAS":
                    thomas = 1
                elif tok == "IEEE":
                    thomas = 0
                elif tok in ("IN0", "PIN0"):
                    in_sel = 0
                elif tok in ("IN1", "PIN1"):
                    in_sel = 1
                else:
                    raise AssemblyError(f"Line {lineno}: unknown LCODE manch_rx flag '{tok}'")
            return encode_inst(OP_LCODE, delay, (4 << 6) | (thomas << 5) | in_sel)
        if sub == "LCT_TX":
            diff = 0
            pin = 0
            for tok in tokens[1:]:
                if tok == "DIFF":
                    diff = 1
                elif tok in ("PIN0", "PIN1", "PIN2", "PIN3"):
                    pin = int(tok[3])
                else:
                    raise AssemblyError(f"Line {lineno}: unknown LCODE lct_tx flag '{tok}'")
            return encode_inst(OP_LCODE, delay, (6 << 6) | (diff << 4) | pin)
        if sub == "LCT_RX":
            in_sel = 0
            for tok in tokens[1:]:
                if tok in ("IN0", "PIN0"):
                    in_sel = 0
                elif tok in ("IN1", "PIN1"):
                    in_sel = 1
                else:
                    raise AssemblyError(f"Line {lineno}: unknown LCODE lct_rx flag '{tok}'")
            return encode_inst(OP_LCODE, delay, (7 << 6) | in_sel)
        raise AssemblyError(f"Line {lineno}: unknown LCODE sub-op '{tokens[0]}'")

    if mnemonic == "TS":
        # TS cap | delta | mov_xy | sub_xy
        # TS wait_cap, pol, src [, level|edge]
        # TS push_lo [, blk|noblk]
        # TS push_hi [, blk|noblk]
        tokens = [t.upper() for t in re.split(r"[\s,]+", parts[1].strip())] if len(parts) > 1 else []
        if not tokens:
            raise AssemblyError(f"Line {lineno}: TS expects a sub-op")
        sub = tokens[0]
        if sub == "CAP":
            return encode_inst(OP_TS, delay, 0 << 6)
        if sub == "DELTA":
            return encode_inst(OP_TS, delay, 4 << 6)
        if sub == "MOV_XY":
            return encode_inst(OP_TS, delay, 5 << 6)
        if sub == "SUB_XY":
            return encode_inst(OP_TS, delay, 6 << 6)
        if sub == "LOAD_WAIT_AT":
            return encode_inst(OP_TS, delay, 7 << 6)
        if sub in ("PUSH_LO", "PUSH_HI"):
            blk = 0
            for tok in tokens[1:]:
                if tok == "BLK":
                    blk = 1
                elif tok == "NOBLK":
                    blk = 0
                else:
                    raise AssemblyError(f"Line {lineno}: unknown TS push flag '{tok}'")
            mode = 2 if sub == "PUSH_LO" else 3
            return encode_inst(OP_TS, delay, (mode << 6) | (blk << 5))
        if sub == "WAIT_CAP":
            if len(tokens) < 3 or len(tokens) > 4:
                raise AssemblyError(f"Line {lineno}: TS wait_cap expects (pol, src[, level|edge])")
            pol = _parse_int(tokens[1], consts, lineno)
            if pol not in (0, 1):
                raise AssemblyError(f"Line {lineno}: TS wait_cap polarity must be 0 or 1")
            if tokens[2] not in WAIT_SRC:
                raise AssemblyError(f"Line {lineno}: unknown TS wait_cap source '{tokens[2]}'")
            edge = 0
            if len(tokens) == 4:
                if tokens[3] == "EDGE":
                    edge = 1
                elif tokens[3] == "LEVEL":
                    edge = 0
                else:
                    raise AssemblyError(f"Line {lineno}: TS wait_cap mode must be 'level' or 'edge'")
            return encode_inst(OP_TS, delay, (1 << 6) | (edge << 5) | (pol << 4) | (WAIT_SRC[tokens[2]] << 2))
        raise AssemblyError(f"Line {lineno}: unknown TS sub-op '{tokens[0]}'")

    if mnemonic == "WAIT_AT":
        return encode_inst(OP_EXT, delay, 0 << 6)
    if mnemonic == "WAIT_AT_EDGE":
        if len(args) < 2 or len(args) > 3:
            raise AssemblyError(f"Line {lineno}: WAIT_AT_EDGE expects (pol, src[, level|edge])")
        pol = _parse_int(args[0], consts, lineno)
        src_name = args[1].upper()
        edge = 1 if (len(args) == 3 and args[2].upper() == "EDGE") else 0
        if pol not in (0, 1) or src_name not in WAIT_SRC:
            raise AssemblyError(f"Line {lineno}: invalid WAIT_AT_EDGE args")
        return encode_inst(OP_EXT, delay, (1 << 6) | (edge << 5) | (pol << 4) | (WAIT_SRC[src_name] << 2))
    if mnemonic == "WAIT_REFLEX":
        return encode_inst(OP_EXT, delay, 2 << 6)
    if mnemonic == "LCT_RST":
        return encode_inst(OP_EXT, delay, 3 << 6)
    if mnemonic == "WAIT_AT_ADD":
        if len(args) != 1:
            raise AssemblyError(f"Line {lineno}: WAIT_AT_ADD expects (delta 0..63)")
        delta = _parse_int(args[0], consts, lineno)
        if not (0 <= delta <= 63):
            raise AssemblyError(f"Line {lineno}: WAIT_AT_ADD delta out of range (0..63)")
        return encode_inst(OP_EXT, delay, (4 << 6) | delta)
    if mnemonic == "PUSH_CRC_B2":
        blk = 1 if (args and args[0].upper() == "BLK") else 0
        return encode_inst(OP_EXT, delay, (5 << 6) | (blk << 5))
    if mnemonic == "PUSH_CRC_B3":
        blk = 1 if (args and args[0].upper() == "BLK") else 0
        return encode_inst(OP_EXT, delay, (6 << 6) | (blk << 5))
    if mnemonic == "LCT_STAT":
        rx = 1 if (args and args[0].upper() == "RX") else 0
        return encode_inst(OP_EXT, delay, (7 << 6) | rx)

    raise AssemblyError(f"Line {lineno}: unknown mnemonic '{mnemonic}'")


# ---------------------------------------------------------------------------
# Two-pass assembler
# ---------------------------------------------------------------------------
def assemble(source: str) -> AssembledProgram:
    """Assemble a dual-lane protocol `.asm` source string."""
    program = AssembledProgram()
    consts: Dict[str, int] = {}
    current_lane = 0

    # Pass 1: parse directives, collect labels & instruction lines per lane
    for lineno, raw_line in enumerate(source.splitlines(), start=1):
        line = _strip_comment(raw_line)
        if not line:
            continue

        # Handle labels (may be followed by an instruction on the same line)
        while ":" in line and not line.startswith("."):
            label_part, rest = line.split(":", 1)
            label = label_part.strip()
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", label):
                break
            lane = program.lanes[current_lane]
            if label in lane.labels:
                raise AssemblyError(f"Line {lineno}: duplicate label '{label}' in lane {current_lane}")
            lane.labels[label] = len(lane.source_lines)
            line = rest.strip()
            if not line:
                break
        if not line:
            continue

        # Directives
        if line.startswith("."):
            parts = line.split(None, 1)
            directive = parts[0].lower()
            rest = parts[1].strip() if len(parts) > 1 else ""

            if directive == ".const":
                toks = rest.split(None, 1)
                if len(toks) != 2:
                    raise AssemblyError(f"Line {lineno}: .const expects NAME VALUE")
                consts[toks[0]] = _parse_int(toks[1], consts, lineno)
            elif directive == ".lane":
                lane_idx = _parse_int(rest, consts, lineno)
                if lane_idx not in (0, 1):
                    raise AssemblyError(f"Line {lineno}: .lane must be 0 or 1")
                current_lane = lane_idx
            elif directive == ".div":
                args = _split_args(rest)
                if len(args) not in (1, 2):
                    raise AssemblyError(f"Line {lineno}: .div expects int[, frac]")
                div_int = _parse_int(args[0], consts, lineno)
                div_frac = _parse_int(args[1], consts, lineno) if len(args) == 2 else 0
                if not (0 <= div_int <= 0xFFFF) or not (0 <= div_frac <= 0xFF):
                    raise AssemblyError(f"Line {lineno}: .div out of range (int 0..65535, frac 0..255)")
                program.lanes[current_lane].div_int = div_int
                program.lanes[current_lane].div_frac = div_frac
            elif directive == ".cfg":
                lane = program.lanes[current_lane]
                for k, v in _parse_kv(rest).items():
                    if k == "shift_out":
                        uv = v.upper()
                        if uv not in ("LSB", "MSB"):
                            raise AssemblyError(f"Line {lineno}: shift_out must be LSB or MSB")
                        lane.shift_out_msb = uv == "MSB"
                    elif k == "shift_in":
                        uv = v.upper()
                        if uv not in ("LSB", "MSB"):
                            raise AssemblyError(f"Line {lineno}: shift_in must be LSB or MSB")
                        lane.shift_in_msb = uv == "MSB"
                    elif k == "sync_bypass":
                        lane.sync_bypass = _parse_bool(v, lineno)
                    elif k == "crc":
                        uv = v.upper()
                        if uv not in CRC_MODE:
                            raise AssemblyError(f"Line {lineno}: unknown CRC mode '{v}'")
                        lane.crc_mode = CRC_MODE[uv]
                    elif k == "irq_en":
                        lane.irq_en = _parse_bool(v, lineno)
                    else:
                        raise AssemblyError(f"Line {lineno}: unknown .cfg key '{k}'")
            elif directive == ".in":
                lane = program.lanes[current_lane]
                for k, v in _parse_kv(rest).items():
                    uv = v.upper()
                    sel = IN_PIN_SEL[uv] if uv in IN_PIN_SEL else _parse_int(v, consts, lineno)
                    if not (0 <= sel <= 15):
                        raise AssemblyError(f"Line {lineno}: input selector out of range (0..15)")
                    if k == "in0":
                        lane.in0_sel = sel
                    elif k == "in1":
                        lane.in1_sel = sel
                    else:
                        raise AssemblyError(f"Line {lineno}: unknown .in key '{k}'")
            elif directive == ".xbar":
                for k, v in _parse_kv(rest).items():
                    if k == "od_mask":
                        mask = _parse_int(v, consts, lineno)
                        if not (0 <= mask <= 0xFF):
                            raise AssemblyError(f"Line {lineno}: od_mask out of range (0..0xFF)")
                        program.od_mask = mask
                    elif re.match(r"^uio[0-7]$", k):
                        pin_i = int(k[3])
                        uv = v.upper()
                        sel = OUT_PIN_SEL[uv] if uv in OUT_PIN_SEL else _parse_int(v, consts, lineno)
                        if not (0 <= sel <= 15):
                            raise AssemblyError(f"Line {lineno}: xbar output selector out of range (0..15)")
                        program.xbar_sel[pin_i] = sel
                    else:
                        raise AssemblyError(f"Line {lineno}: unknown .xbar key '{k}'")
            elif directive == ".tx":
                lane = program.lanes[current_lane]
                for item in _split_args(rest):
                    val = _parse_int(item, consts, lineno)
                    if not (0 <= val <= 0xFF):
                        raise AssemblyError(f"Line {lineno}: .tx byte {val} out of range (0..255)")
                    lane.initial_tx.append(val)
            elif directive == ".cfg2":
                lane = program.lanes[current_lane]
                for k, v in _parse_kv(rest).items():
                    if k == "lct":
                        lane.lct_en = _parse_bool(v, lineno)
                    elif k == "cdr":
                        lane.cdr_en = _parse_bool(v, lineno)
                    elif k == "fjoin_tx":
                        lane.fjoin_tx = _parse_bool(v, lineno)
                    elif k == "fjoin_rx":
                        lane.fjoin_rx = _parse_bool(v, lineno)
                    else:
                        raise AssemblyError(f"Line {lineno}: unknown .cfg2 key '{k}'")
            elif directive == ".owner":
                owner_map = {"NONE": 0, "FREE": 0, "L0": 1, "LANE0": 1, "L1": 2, "LANE1": 2, "TAPE": 3, "HOST": 3}
                for k, v in _parse_kv(rest).items():
                    if not re.match(r"^uio[0-7]$", k):
                        raise AssemblyError(f"Line {lineno}: unknown .owner key '{k}'")
                    pin_i = int(k[3])
                    uv = v.upper()
                    ov = owner_map[uv] if uv in owner_map else _parse_int(v, consts, lineno)
                    if not (0 <= ov <= 3):
                        raise AssemblyError(f"Line {lineno}: owner value out of range (0..3)")
                    program.pin_owner = (program.pin_owner & ~(0x3 << (pin_i * 2))) | (ov << (pin_i * 2))
            elif directive == ".reflex":
                rsrc_map = {"OFF": 0, "L0_IRQ": 1, "L1_IRQ": 2, "L0_CRC": 3, "L1_CRC": 4, "RISE": 5, "FALL": 6, "SYNC": 7}
                for k, v in _parse_kv(rest).items():
                    uv = v.upper()
                    sv = rsrc_map[uv] if uv in rsrc_map else _parse_int(v, consts, lineno)
                    if k == "l0_src":
                        program.reflex_cfg0 = (program.reflex_cfg0 & ~0x7) | (sv & 0x7)
                    elif k == "l0_ts":
                        program.reflex_cfg0 = (program.reflex_cfg0 & ~0x8) | ((1 if _parse_bool(v, lineno) else 0) << 3)
                    elif k == "l1_src":
                        program.reflex_cfg0 = (program.reflex_cfg0 & ~0x70) | ((sv & 0x7) << 4)
                    elif k == "l1_ts":
                        program.reflex_cfg0 = (program.reflex_cfg0 & ~0x80) | ((1 if _parse_bool(v, lineno) else 0) << 7)
                    elif k == "tape_start":
                        program.reflex_cfg1 = (program.reflex_cfg1 & ~0x7) | (sv & 0x7)
                    elif k == "tape_stop":
                        program.reflex_cfg1 = (program.reflex_cfg1 & ~0x70) | ((sv & 0x7) << 4)
                    elif k == "tape_wrap":
                        program.reflex_cfg1 = (program.reflex_cfg1 & ~0x80) | ((1 if _parse_bool(v, lineno) else 0) << 7)
                    else:
                        raise AssemblyError(f"Line {lineno}: unknown .reflex key '{k}'")
            elif directive == ".tape":
                mode_map = {"HOST": 0, "CAPTURE": 1, "CAPTURE_RLE": 1, "REPLAY": 2}
                for k, v in _parse_kv(rest).items():
                    if k == "mode":
                        mv = mode_map[v.upper()] if v.upper() in mode_map else _parse_int(v, consts, lineno)
                        program.tape_ctrl = (program.tape_ctrl & ~0x3) | (mv & 0x3)
                    elif k == "arm":
                        program.tape_ctrl = (program.tape_ctrl & ~0x4) | ((1 if _parse_bool(v, lineno) else 0) << 2)
                    elif k == "wrap":
                        program.tape_ctrl = (program.tape_ctrl & ~0x8) | ((1 if _parse_bool(v, lineno) else 0) << 3)
                    elif k == "div":
                        program.tape_div = _parse_int(v, consts, lineno) & 0xFF
                    else:
                        raise AssemblyError(f"Line {lineno}: unknown .tape key '{k}'")
            elif directive == ".lct_tx":
                lane = program.lanes[current_lane]
                vals = [_parse_int(x, consts, lineno) & 0xFF for x in _split_args(rest)]
                if len(vals) > 32:
                    raise AssemblyError(f"Line {lineno}: .lct_tx exceeds 32 entries")
                for idx_v, val_v in enumerate(vals):
                    lane.lct_tx_lut[idx_v] = val_v
            elif directive == ".lct_rx":
                lane = program.lanes[current_lane]
                vals = [_parse_int(x, consts, lineno) & 0xFF for x in _split_args(rest)]
                if len(vals) > 32:
                    raise AssemblyError(f"Line {lineno}: .lct_rx exceeds 32 entries")
                for idx_v, val_v in enumerate(vals):
                    lane.lct_rx_lut[idx_v] = val_v
            elif directive == ".lct":
                from sw.lct import get_lct_preset
                preset = get_lct_preset(rest.strip())
                lane = program.lanes[current_lane]
                lane.lct_tx_lut = list(preset.tx_bytes())
                lane.lct_rx_lut = list(preset.rx_bytes())
                lane.lct_en = True
            else:
                raise AssemblyError(f"Line {lineno}: unknown directive '{directive}'")
            continue

        # Instruction
        lane = program.lanes[current_lane]
        if len(lane.source_lines) >= IMEM_DEPTH:
            raise AssemblyError(
                f"Line {lineno}: lane {current_lane} exceeds IMEM depth ({IMEM_DEPTH} instructions)"
            )
        lane.source_lines.append((lineno, line))

    # Pass 2: encode all instructions with resolved labels
    for lane in program.lanes.values():
        lane.words = []
        for lineno, inst_line in lane.source_lines:
            body, delay = _extract_delay(inst_line, lineno)
            lane.words.append(_assemble_instruction(body, delay, lane.labels, consts, lineno))

    return program


def assemble_file(path: Path | str) -> AssembledProgram:
    """Read and assemble an `.asm` file from disk."""
    return assemble(Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Disassembler (for debugging & verification)
# ---------------------------------------------------------------------------
def disassemble(word: int) -> str:
    """Convert a 16-bit instruction word back into readable assembly text."""
    opcode = (word >> 12) & 0xF
    delay = (word >> 9) & 0x7
    op = word & 0x1FF
    suffix = f" [{delay}]" if delay else ""

    if opcode == OP_NOP:
        return f"NOP{suffix}"
    if opcode == OP_WAIT:
        pol = (op >> 8) & 1
        src = {0: "in0", 1: "in1", 2: "sync", 3: "peer"}[(op >> 6) & 3]
        edge = "edge" if ((op >> 5) & 1) else "level"
        return f"WAIT {pol}, {src}, {edge}{suffix}"
    if opcode == OP_SET:
        tgt = "oe" if ((op >> 8) & 1) else "val"
        mask = (op >> 4) & 0xF
        val = op & 0xF
        return f"SET {tgt}, 0x{mask:X}, 0x{val:X}{suffix}"
    if opcode == OP_OUT:
        dst_code = (op >> 7) & 3
        pin = (op >> 5) & 3
        cnt = op & 0x1F
        cnt = 8 if cnt == 0 else cnt
        dst_map = {0: f"pin{pin}", 1: "X", 2: "Y", 3: f"oe{pin}"}
        return f"OUT {dst_map[dst_code]}, {cnt}{suffix}"
    if opcode == OP_IN:
        src = {0: "in0", 1: "in1", 2: "X", 3: "Y"}[(op >> 7) & 3]
        cnt = op & 0x1F
        cnt = 8 if cnt == 0 else cnt
        return f"IN {src}, {cnt}{suffix}"
    if opcode == OP_PUSH:
        parts = ["PUSH"]
        if (op >> 8) & 1:
            parts.append("iffull")
        if (op >> 7) & 1:
            parts.append("blk")
        src = {0: "isr", 1: "crc_lo", 2: "crc_hi", 3: "x"}[(op >> 5) & 3]
        if src != "isr":
            parts.append(src)
        return " ".join(parts) + suffix
    if opcode == OP_PULL:
        parts = ["PULL"]
        if (op >> 8) & 1:
            parts.append("ifempty")
        if (op >> 7) & 1:
            parts.append("blk")
        dst = {0: "osr", 1: "x", 2: "y", 3: "osr_raw"}[(op >> 5) & 3]
        if dst != "osr":
            parts.append(dst)
        return " ".join(parts) + suffix
    if opcode == OP_JMP:
        cond_map = {0: "", 1: "X==0, ", 2: "X--, ", 3: "Y--, ", 4: "in0, ", 5: "in1, ", 6: "!txe, ", 7: "osr, "}
        return f"JMP {cond_map[(op >> 6) & 7]}{op & 0x3F}{suffix}"
    if opcode == OP_MOV:
        dst = {0: "X", 1: "Y", 2: "OSR", 3: "ISR", 4: "OUT", 5: "OE", 6: "OSR_CNT", 7: "ISR_CNT"}[(op >> 6) & 7]
        src = {0: "X", 1: "Y", 2: "OSR", 3: "ISR", 4: "CRC_LO", 5: "CRC_HI", 6: "STATUS", 7: "0"}[(op >> 3) & 7]
        alu = {0: "", 1: ", inv", 2: ", rev", 3: ", dec", 4: ", inc"}.get(op & 7, "")
        return f"MOV {dst}, {src}{alu}{suffix}"
    if opcode == OP_LDI:
        dst = "Y" if ((op >> 8) & 1) else "X"
        return f"LDI {dst}, 0x{op & 0xFF:02X}{suffix}"
    if opcode == OP_CRC:
        op_code = (op >> 7) & 3
        src_code = (op >> 5) & 3
        if op_code == 0:
            return f"CRC reset{suffix}"
        if op_code == 3:
            return f"CRC zero{suffix}"
        if op_code == 1:
            src = {0: "osr", 1: "isr", 2: "in0", 3: "in1"}[src_code]
            return f"CRC bit {src}{suffix}"
        src = {0: "osr", 1: "isr", 2: "x", 3: "y"}[src_code]
        return f"CRC byte {src}{suffix}"
    if opcode == OP_IRQ:
        action = {0: "set", 1: "clr", 2: "sync", 3: "wait"}[(op >> 7) & 3]
        return f"IRQ {action}{suffix}"
    if opcode == OP_LCODE:
        mode = (op >> 6) & 7
        if mode == 0:
            return f"LCODE reset, {op & 1}{suffix}"
        if mode == 1:
            flags = []
            if (op >> 5) & 1:
                flags.append("stuff")
            flags.append("diff" if ((op >> 4) & 1) else f"pin{op & 3}")
            return f"LCODE nrzi_tx, {', '.join(flags)}{suffix}"
        if mode == 2:
            flags = []
            if (op >> 5) & 1:
                flags.append("stuff")
            flags.append("in1" if (op & 1) else "in0")
            return f"LCODE nrzi_rx, {', '.join(flags)}{suffix}"
        if mode == 3:
            flags = ["thomas" if ((op >> 5) & 1) else "ieee"]
            flags.append("diff" if ((op >> 4) & 1) else f"pin{op & 3}")
            return f"LCODE manch_tx, {', '.join(flags)}{suffix}"
        if mode == 4:
            flags = ["thomas" if ((op >> 5) & 1) else "ieee", "in1" if (op & 1) else "in0"]
            return f"LCODE manch_rx, {', '.join(flags)}{suffix}"
        if mode == 5:
            return f"LCODE stat{suffix}"
        if mode == 6:
            flag = "diff" if ((op >> 4) & 1) else f"pin{op & 3}"
            return f"LCODE lct_tx, {flag}{suffix}"
        if mode == 7:
            return f"LCODE lct_rx, {'in1' if (op & 1) else 'in0'}{suffix}"
        return f"NOP{suffix}"
    if opcode == OP_TS:
        mode = (op >> 6) & 7
        if mode == 0:
            return f"TS cap{suffix}"
        if mode == 1:
            edge = "edge" if ((op >> 5) & 1) else "level"
            pol = (op >> 4) & 1
            src = {0: "in0", 1: "in1", 2: "sync", 3: "peer"}[(op >> 2) & 3]
            return f"TS wait_cap, {pol}, {src}, {edge}{suffix}"
        if mode == 2:
            blk = " blk" if ((op >> 5) & 1) else ""
            return f"TS push_lo{blk}{suffix}"
        if mode == 3:
            blk = " blk" if ((op >> 5) & 1) else ""
            return f"TS push_hi{blk}{suffix}"
        if mode == 4:
            return f"TS delta{suffix}"
        if mode == 5:
            return f"TS mov_xy{suffix}"
        if mode == 6:
            return f"TS sub_xy{suffix}"
        if mode == 7:
            return f"TS load_wait_at{suffix}"
        return f"NOP{suffix}"
    if opcode == OP_JMP9:
        return f"JMP9 {op}{suffix}"
    if opcode == OP_EXT:
        mode = (op >> 6) & 7
        if mode == 0:
            return f"WAIT_AT{suffix}"
        if mode == 1:
            edge = "edge" if ((op >> 5) & 1) else "level"
            pol = (op >> 4) & 1
            src = {0: "in0", 1: "in1", 2: "sync", 3: "peer"}[(op >> 2) & 3]
            return f"WAIT_AT_EDGE {pol}, {src}, {edge}{suffix}"
        if mode == 2:
            return f"WAIT_REFLEX{suffix}"
        if mode == 3:
            return f"LCT_RST{suffix}"
        if mode == 4:
            return f"WAIT_AT_ADD {op & 0x3F}{suffix}"
        if mode == 5:
            return f"PUSH_CRC_B2{' blk' if ((op >> 5) & 1) else ''}{suffix}"
        if mode == 6:
            return f"PUSH_CRC_B3{' blk' if ((op >> 5) & 1) else ''}{suffix}"
        return f"LCT_STAT{' rx' if (op & 1) else ''}{suffix}"
    return f"NOP{suffix}"


def _write_outputs(prog: AssembledProgram, out_prefix: Path, write_json: bool) -> None:
    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    for idx in (0, 1):
        hex_path = out_prefix.with_name(f"{out_prefix.name}_lane{idx}.hex")
        words = prog.lanes[idx].words
        padded = words + [0] * (IMEM_DEPTH - len(words))
        hex_path.write_text("\n".join(f"{w:04X}" for w in padded) + "\n", encoding="utf-8")
    if write_json:
        json_path = out_prefix.with_suffix(".json")
        json_path.write_text(json.dumps(prog.to_dict(), indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Assemble a dual-lane protocol program.")
    parser.add_argument("input", type=Path, help="Input .asm file")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Output prefix path")
    parser.add_argument("--json", action="store_true", help="Also emit JSON metadata bundle")
    args = parser.parse_args()

    prog = assemble_file(args.input)
    if args.output is not None:
        _write_outputs(prog, args.output, args.json)
    else:
        print(json.dumps(prog.to_dict(), indent=2))


if __name__ == "__main__":
    main()
