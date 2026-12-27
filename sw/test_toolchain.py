"""Unit tests for the Protocol Engine assembler (`sw/asm.py`) and simulator (`sw/sim.py`)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from sw.asm import (
    IMEM_DEPTH,
    AssemblyError,
    assemble,
    disassemble,
)
from sw.sim import (
    FIFO_DEPTH,
    ProtocolSim,
    bit_reverse8,
    crc_init_value,
    crc_step_bit,
    crc_step_byte,
)


# ---------------------------------------------------------------------------
# Assembler & Disassembler tests
# ---------------------------------------------------------------------------
def test_encode_and_disassemble_all_opcodes():
    src = """
    .lane 0
    start0:
        NOP
        NOP [7]
        WAIT 0, in0, edge [3]
        WAIT 1, sync, level
        SET val, 0x5, 0x1 [2]
        SET oe, 0xF, 0xA
        OUT pin0, 1 [6]
        OUT oe2, 1
        OUT X, 8
        IN in0, 1 [4]
        IN in1, 8
        PUSH iffull blk isr
        PUSH crc_hi [1]
        PULL ifempty blk osr
        PULL y
        JMP start0
        JMP X--, start0
        JMP Y--, start0
        JMP X==0, start0
        JMP in0, start0
    .lane 1
    start1:
        JMP in1, start1
        JMP !txe, start1
        JMP osr, start1
        MOV X, Y, inv [5]
        MOV OSR, ISR, rev
        MOV Y, CRC_LO, inc
        MOV OUT, STATUS, dec
        LDI X, 0x42 [2]
        LDI Y, 255
        CRC reset
        CRC zero
        CRC bit osr
        CRC byte isr
        IRQ set
        IRQ clr
        IRQ sync
        IRQ wait
    """
    prog = assemble(src)
    assert len(prog.lanes[0].words) == 20
    assert len(prog.lanes[1].words) == 17
    for lane_idx in (0, 1):
        words = prog.lanes[lane_idx].words
        dis_lines = [disassemble(w) for w in words]
        re_src = f".lane {lane_idx}\n" + "\n".join(dis_lines)
        re_prog = assemble(re_src)
        assert re_prog.lanes[lane_idx].words == words


def test_assembler_constants_labels_and_metadata():
    src = """
    .const DIV_I 65
    .const DIV_F 27
    .xbar od_mask=0x03, uio0=L0_0, uio1=L0_1, uio4=L1_0, uio7=HIZ

    .lane 0
      .div DIV_I, DIV_F
      .cfg shift_out=MSB, shift_in=MSB, sync_bypass=1, crc=CRC16_CCITT, irq_en=0
      .in in0=L0_LOOP, in1=EXT2
      .tx 0x12, 0x34, 0xAB
      top: NOP
           JMP top
    """
    prog = assemble(src)
    assert prog.od_mask == 0x03
    assert prog.xbar_sel[:2] == [0, 1]
    assert prog.xbar_sel[4] == 4
    assert prog.xbar_sel[7] == 10
    assert prog.xbar_sel_bytes() == [0x10, 0x32, 0x54, 0xA6]
    l0 = prog.lanes[0]
    assert (l0.div_int, l0.div_frac) == (65, 27)
    assert l0.shift_out_msb is True
    assert l0.shift_in_msb is True
    assert l0.sync_bypass is True
    assert l0.crc_mode == 1
    assert l0.irq_en is False
    assert (l0.in0_sel, l0.in1_sel) == (13, 10)
    assert l0.initial_tx == [0x12, 0x34, 0xAB]
    assert l0.cfg_byte == 0b0001_1110
    assert l0.in_sel_byte == 0xAD


@pytest.mark.parametrize(
    "bad_src",
    [
        "FOOBAR 1, 2",
        "NOP [8]",
        "SET bad, 1, 1",
        "OUT pin0, 9",
        "LDI X, 256",
        "JMP 32",
        "dup:\nNOP\ndup:\nNOP",
        ".div 70000, 0",
        ".lane 2\nNOP",
        "\n".join(["NOP"] * (IMEM_DEPTH + 1)),
    ],
)
def test_assembler_rejects_invalid_programs(bad_src: str):
    with pytest.raises(AssemblyError):
        assemble(bad_src)


# ---------------------------------------------------------------------------
# Hardware CRC unit golden checks ("123456789")
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "mode,expected",
    [
        (0, 0xF4),    # CRC-8 (SMBus/ATM, poly 0x07)
        (1, 0x29B1),  # CRC-16-CCITT (poly 0x1021, init 0xFFFF)
        (2, 0x059E),  # CRC-15/CAN (poly 0x4599, init 0x0000)
        (3, 0xA1),    # CRC-8/MAXIM (1-Wire, reflected poly 0x8C)
    ],
)
def test_crc_standard_vectors(mode: int, expected: int):
    msg = b"123456789"
    # Byte-wise
    crc_b = crc_init_value(mode)
    for byte in msg:
        crc_b = crc_step_byte(crc_b, byte, mode)
    assert crc_b == expected

    # Bit-wise matches byte-wise identically
    crc_bit = crc_init_value(mode)
    for byte in msg:
        if mode == 3:
            for i in range(8):
                crc_bit = crc_step_bit(crc_bit, (byte >> i) & 1, mode)
        else:
            for i in range(7, -1, -1):
                crc_bit = crc_step_bit(crc_bit, (byte >> i) & 1, mode)
    assert crc_bit == expected


def test_crc_instruction_in_simulator():
    prog = assemble(
        """
        .lane 0
          .cfg crc=CRC16_CCITT
          .tx 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38
          CRC reset
          LDI X, 8
        loop:
          PULL blk osr
          CRC byte osr
          JMP X--, loop
          PUSH crc_lo
          PUSH crc_hi
        done:
          JMP done
        """
    )
    sim = ProtocolSim(prog)
    sim.run(10)
    assert sim.lanes[0].push_tx(0x39) is True  # stream 9th byte once FIFO has space
    sim.run(200)
    assert list(sim.lanes[0].rx_fifo) == [0xB1, 0x29]
    assert sim.lanes[0].crc == 0x29B1


# ---------------------------------------------------------------------------
# Divider, timing, ALU, FIFO, SYNC, crossbar tests
# ---------------------------------------------------------------------------
def test_fractional_divider_accuracy():
    for div_int, div_frac, expected_period in [
        (0, 0, 1.0),
        (1, 0, 1.0),
        (3, 0, 3.0),
        (37, 128, 37.5),
        (65, 27, 65 + 27 / 256),
        (781, 64, 781.25),
    ]:
        prog = assemble(f".lane 0\n.div {div_int}, {div_frac}\nNOP\n")
        sim = ProtocolSim(prog)
        total_cycles = int(expected_period * 256)
        sim.run(total_cycles)
        assert sim.lanes[0].ticks == 256


def test_inline_delay_and_loop_counter():
    prog = assemble(
        """
        .lane 0
          LDI X, 4
        loop:
          SET val, 0x1, 0x1 [3]
          SET val, 0x1, 0x0 [1]
          JMP X--, loop
        done:
          JMP done
        """
    )
    sim = ProtocolSim(prog)
    # 1 (LDI) + 5 * (4 + 2 + 1) = 36 ticks to reach `done`
    sim.run(36)
    assert sim.lanes[0].pc == 4
    assert sim.lanes[0].x == 0xFF


def test_mov_alu_and_bit_reverse():
    assert bit_reverse8(0b10110001) == 0b10001101
    prog = assemble(
        """
        .lane 0
          LDI X, 0xB1
          MOV Y, X, rev
          MOV X, Y, inv
          MOV Y, X, inc
          MOV X, Y, dec
          PUSH x
        done:
          JMP done
        """
    )
    sim = ProtocolSim(prog)
    sim.run(20)
    assert sim.lanes[0].pop_rx() == (~0x8D) & 0xFF


def test_fifo_blocking_and_overflow():
    prog = assemble(
        """
        .lane 0
        loop:
          LDI X, 0x55
          PUSH blk x
          JMP loop
        """
    )
    sim = ProtocolSim(prog)
    sim.run(100)
    # FIFO saturates cleanly at FIFO_DEPTH and blocks PC on PUSH
    assert len(sim.lanes[0].rx_fifo) == FIFO_DEPTH
    assert sim.lanes[0].pc == 1


def test_dual_lane_sync_different_dividers():
    prog = assemble(
        """
        .lane 0
          .div 3, 0
          NOP [2]
          IRQ sync
          IRQ wait
          IRQ set
        done0:
          JMP done0

        .lane 1
          .div 7, 0
          IRQ wait
          LDI X, 0x77
          PUSH x
          IRQ sync
        done1:
          JMP done1
        """
    )
    sim = ProtocolSim(prog)
    sim.run(200)
    assert sim.lanes[0].irq is True
    assert sim.lanes[1].pop_rx() == 0x77


def test_open_drain_crossbar_and_external_pull_low():
    prog = assemble(
        """
        .xbar od_mask=0x03, uio0=L0_0, uio1=L0_1
        .lane 0
          SET oe, 0x3, 0x3
          SET val, 0x3, 0x1   ; uio0 released (val=1 -> Hi-Z), uio1 pulled low (val=0)
        hold:
          JMP hold
        """
    )
    sim = ProtocolSim(prog)
    sim.run(5)
    uio_out, uio_oe = sim.get_uio_outputs()
    # Open-drain outputs always drive 0 when enabled; oe=0 releases pin
    assert uio_out == 0x00
    assert uio_oe == 0x02
    assert sim.resolve_uio_bus() & 0x03 == 0x01  # uio0 pulled high, uio1 pulled low

    # External slave pulls uio0 low (e.g., I2C ACK)
    sim.ext_uio_drive_mask = 0x01
    sim.ext_uio_in = 0x00
    assert sim.resolve_uio_bus() & 0x03 == 0x00


# ---------------------------------------------------------------------------
# End-to-end protocol smoke test: Full-duplex 115200 baud UART loopback
# ---------------------------------------------------------------------------
def test_uart_115200_dual_lane_loopback():
    payload = [0x55, 0xA3, 0x00, 0xFF, 0x42]
    tx_bytes = ", ".join(f"0x{b:02X}" for b in payload)
    prog = assemble(
        f"""
        .lane 0
          .div 65, 27
          .cfg shift_out=LSB, sync_bypass=1
          .tx {tx_bytes}
          SET oe, 0x1, 0x1
          SET val, 0x1, 0x1 [7]   ; idle high
        tx_start:
          PULL blk osr
          SET val, 0x1, 0x0 [6]   ; start bit (7 ticks)
          LDI X, 7                ; + 1 tick = 8 ticks exact
        tx_bit:
          OUT pin0, 1 [6]         ; 7 ticks
          JMP X--, tx_bit         ; + 1 tick = 8 ticks exact
          SET val, 0x1, 0x1 [6]   ; stop bit (7 ticks)
          JMP tx_start            ; + 1 tick = 8 ticks exact

        .lane 1
          .div 65, 27
          .cfg shift_in=LSB, sync_bypass=1
          .in in0=L0_LOOP
          WAIT 1, in0, level
        rx_wait:
          WAIT 0, in0, edge       ; falling edge of start bit
          LDI X, 7                ; 1 tick
          NOP [7]                 ; 8 ticks
          NOP [2]                 ; + 3 = 12 ticks (1.5 bit times to center of D0)
        rx_bit:
          IN in0, 1 [6]           ; 7 ticks
          JMP X--, rx_bit         ; + 1 tick = 8 ticks exact
          PUSH isr
          WAIT 1, in0, level      ; wait for stop bit
          JMP rx_wait
        """
    )
    sim = ProtocolSim(prog)
    # 5 bytes * 10 bits/byte * 8 ticks/bit * 65.11 cycles/tick ~= 26,044 cycles
    sim.run(30_000)
    assert list(sim.lanes[1].rx_fifo) == payload


def test_cli_outputs_hex_and_json(tmp_path: Path):
    asm_file = tmp_path / "mini.asm"
    asm_file.write_text(".lane 0\nNOP\nLDI X, 0x33\n", encoding="utf-8")
    out_prefix = tmp_path / "out" / "mini"
    res = subprocess.run(
        [sys.executable, "-m", "sw.asm", str(asm_file), "-o", str(out_prefix), "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert res.returncode == 0
    lane0_lines = (tmp_path / "out" / "mini_lane0.hex").read_text().strip().splitlines()
    assert len(lane0_lines) == IMEM_DEPTH
    assert lane0_lines[0] == "0000"
    assert lane0_lines[1] == "9033"
    meta = json.loads((tmp_path / "out" / "mini.json").read_text())
    assert meta["lanes"]["0"]["words"] == ["0x0000", "0x9033"]
