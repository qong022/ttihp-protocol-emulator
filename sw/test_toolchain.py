"""Unit tests for the v2 Protocol Engine assembler (`sw/asm.py`) and simulator (`sw/sim.py`)."""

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
# Assembler & Disassembler tests (all 14 opcodes)
# ---------------------------------------------------------------------------
def test_encode_and_disassemble_all_opcodes():
    src = """
    .lane 0
    start:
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
        JMP start
        JMP X--, start
        JMP Y--, start
        JMP X==0, start
        JMP in0, start
        JMP in1, start
        JMP !txe, start
        JMP osr, start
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
        LCODE reset, 1
        LCODE nrzi_tx, stuff, diff [6]
        LCODE nrzi_rx, stuff, in0
        LCODE manch_tx, ieee, diff [2]
        LCODE manch_tx, thomas, pin2
        LCODE manch_rx, ieee, in1
        LCODE stat
        TS cap
        TS wait_cap, 1, in0, edge
        TS push_lo blk
        TS push_hi
        TS delta
        TS mov_xy
        TS sub_xy
    """
    prog = assemble(src)
    words = prog.lanes[0].words
    assert len(words) == 51
    dis_lines = [disassemble(w) for w in words]
    re_src = ".lane 0\n" + "\n".join(dis_lines)
    re_prog = assemble(re_src)
    assert re_prog.lanes[0].words == words


def test_assembler_constants_labels_and_metadata():
    src = """
    .const DIV_I 65
    .const DIV_F 27
    .xbar od_mask=0x03, uio0=L0_0, uio1=L0_1, uio4=L1_0, uio7=HIZ

    .lane 0
      .div DIV_I, DIV_F
      .cfg shift_out=MSB, shift_in=MSB, sync_bypass=1, crc=CRC16_USB, irq_en=0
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
    assert l0.crc_mode == 5
    assert l0.irq_en is False
    assert (l0.in0_sel, l0.in1_sel) == (13, 10)
    assert l0.initial_tx == [0x12, 0x34, 0xAB]
    # bit7=crc_mode[2]=1, bit6=irq_en=0, bits[5:4]=01, bit3=1, bit2=1, bit1=1, bit0=0
    assert l0.cfg_byte == 0b1001_1110
    assert l0.in_sel_byte == 0xAD


@pytest.mark.parametrize(
    "bad_src",
    [
        "FOOBAR 1, 2",
        "NOP [8]",
        "SET bad, 1, 1",
        "OUT pin0, 9",
        "LDI X, 256",
        "JMP 512",
        "JMP X--, 64",
        "dup:\nNOP\ndup:\nNOP",
        ".div 70000, 0",
        ".lane 2\nNOP",
        "LCODE bad_op",
        "TS bad_op",
        "\n".join(["NOP"] * (IMEM_DEPTH + 1)),
    ],
)
def test_assembler_rejects_invalid_programs(bad_src: str):
    with pytest.raises(AssemblyError):
        assemble(bad_src)


# ---------------------------------------------------------------------------
# Hardware CRC unit golden checks (all 6 modes)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "mode,expected",
    [
        (0, 0xF4),    # CRC-8 (SMBus/ATM, poly 0x07)
        (1, 0x29B1),  # CRC-16-CCITT (poly 0x1021, init 0xFFFF)
        (2, 0x059E),  # CRC-15/CAN (poly 0x4599, init 0x0000)
        (3, 0xA1),    # CRC-8/MAXIM (1-Wire, reflected poly 0x8C)
        (5, 0x4B37),  # CRC-16/USB raw (~0x4B37 == 0xB4C8 check value)
    ],
)
def test_crc_standard_vectors(mode: int, expected: int):
    msg = b"123456789"
    crc_b = crc_init_value(mode)
    for byte in msg:
        crc_b = crc_step_byte(crc_b, byte, mode)
    assert crc_b == expected

    crc_bit = crc_init_value(mode)
    for byte in msg:
        if mode in (3, 4, 5):
            for i in range(8):
                crc_bit = crc_step_bit(crc_bit, (byte >> i) & 1, mode)
        else:
            for i in range(7, -1, -1):
                crc_bit = crc_step_bit(crc_bit, (byte >> i) & 1, mode)
    assert crc_bit == expected


def test_crc5_and_crc16_usb_residuals():
    # Exact USB 1.1 spec token vectors pin the 0x1F init seed (not just residual invariance)
    expected_crc5 = {0x000: 0x02, 0x001: 0x1D, 0x105: 0x1F, 0x547: 0x17, 0x7FF: 0x08}
    assert crc_init_value(4) == 0x1F
    for tok, exp_c5 in expected_crc5.items():
        c = crc_init_value(4)
        for i in range(11):
            c = crc_step_bit(c, (tok >> i) & 1, 4)
        crc5 = (~c) & 0x1F
        assert crc5 == exp_c5
        r = crc_init_value(4)
        for i in range(11):
            r = crc_step_bit(r, (tok >> i) & 1, 4)
        for i in range(5):
            r = crc_step_bit(r, (crc5 >> i) & 1, 4)
        assert r == 0x06

    raw = crc_init_value(5)
    for b in b"123456789":
        raw = crc_step_byte(raw, b, 5)
    final = (~raw) & 0xFFFF
    assert final == 0xB4C8
    r16 = crc_init_value(5)
    for b in b"123456789" + bytes([final & 0xFF, (final >> 8) & 0xFF]):
        r16 = crc_step_byte(r16, b, 5)
    assert r16 == 0xB001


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
    assert sim.lanes[0].push_tx(0x39) is True
    sim.run(200)
    assert list(sim.lanes[0].rx_fifo) == [0xB1, 0x29]
    assert sim.lanes[0].crc == 0x29B1


# ---------------------------------------------------------------------------
# v2 LCODE (NRZI + bit-stuffing + Manchester) and TS (timestamp) unit tests
# ---------------------------------------------------------------------------
def test_lcode_nrzi_bit_stuff_loopback():
    # Payload with >6 consecutive 1s forces multiple hardware bit-stuffs & unstuffs
    payload = [0xFF, 0x7E, 0xFF, 0x00]
    tx_str = ", ".join(f"0x{b:02X}" for b in payload)
    prog = assemble(
        f"""
        .lane 0
          .div 2, 0
          .cfg shift_out=LSB, sync_bypass=1
          .tx {tx_str}
          LCODE reset, 1
          SET val, 0x3, 0x1
          SET oe,  0x3, 0x3
          PULL blk osr
          IRQ sync
        tx_bit:
          LCODE nrzi_tx, stuff, diff
          PULL ifempty blk osr
          JMP tx_bit

        .lane 1
          .div 2, 0
          .cfg shift_in=LSB, sync_bypass=1
          .in in0=L0_LOOP
          LCODE reset, 1
          IRQ wait
          NOP                       ; align right after lane 0 drives bit 0
        rx_bit:
          LCODE nrzi_rx, stuff, in0
          PUSH iffull isr
          JMP rx_bit
        """
    )
    sim = ProtocolSim(prog)
    sim.run(400)
    assert list(sim.lanes[1].rx_fifo)[: len(payload)] == payload


def test_lcode_manchester_ieee_and_thomas_loopback():
    for conv in ("ieee", "thomas"):
        payload = [0x55, 0xA3, 0x0F, 0xF0]
        tx_str = ", ".join(f"0x{b:02X}" for b in payload)
        prog = assemble(
            f"""
            .lane 0
              .div 1, 0
              .cfg shift_out=LSB, sync_bypass=1
              .tx {tx_str}
              LCODE reset, 0
              SET val, 0x3, 0x0
              SET oe,  0x3, 0x3
              PULL blk osr
              IRQ sync
            tx_bit:
              LCODE manch_tx, {conv}, diff [2]
              LCODE manch_tx, {conv}, diff
              PULL ifempty blk osr
              JMP tx_bit

            .lane 1
              .div 1, 0
              .cfg shift_in=LSB, sync_bypass=1
              .in in0=L0_LOOP
              LCODE reset, 0
              IRQ wait
            rx_bit:
              LCODE manch_rx, {conv}, in0
              PUSH iffull isr
              JMP rx_bit
            """
        )
        sim = ProtocolSim(prog)
        sim.run(400)
        assert list(sim.lanes[1].rx_fifo)[: len(payload)] == payload


def test_ts_delta_mov_sub_and_wraparound():
    prog = assemble(
        """
        .lane 0
          .div 1, 0
          TS cap          ; t0
          NOP [7]         ; +8 cycles
          TS sub_xy       ; X:Y = (t0 + 9) - t0 = 9 (non-destructive)
          PUSH x
          TS delta        ; ts_cap = (t0 + 11) - t0 = 11
          TS mov_xy       ; X:Y = 11
          TS push_lo
          TS push_hi
        done:
          JMP done
        """
    )
    sim = ProtocolSim(prog)
    # Seed sys_timer near 16-bit rollover to verify unsigned wraparound!
    sim.sys_timer = 0xFFFC
    sim.run(30)
    assert list(sim.lanes[0].rx_fifo) == [9, 11, 0]
    assert sim.lanes[0].x == 11
    assert sim.lanes[0].y == 0


# ---------------------------------------------------------------------------
# Divider, timing, ALU, FIFO, SYNC, crossbar, UART tests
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
        # Account for 3-cycle registered-SRAM prefetch on startup when div_int <= 1
        sim.run(total_cycles + 3)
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
    sim.run(39)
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
          SET val, 0x3, 0x1
        hold:
          JMP hold
        """
    )
    sim = ProtocolSim(prog)
    sim.run(6)
    uio_out, uio_oe = sim.get_uio_outputs()
    assert uio_out == 0x00
    assert uio_oe == 0x02
    assert sim.resolve_uio_bus() & 0x03 == 0x01

    sim.ext_uio_drive_mask = 0x01
    sim.ext_uio_in = 0x00
    assert sim.resolve_uio_bus() & 0x03 == 0x00


def test_uart_115200_dual_lane_loopback():
    payload = [0x55, 0xA3, 0x00, 0xFF, 0x42]
    tx_bytes = ", ".join(f"0x{b:02X}" for b in payload)
    prog = assemble(
        f"""
        .lane 0
          .div 65, 27
          .cfg shift_out=LSB, sync_bypass=1
          .tx {tx_bytes}
          SET val, 0x1, 0x1
          SET oe, 0x1, 0x1 [7]
        tx_start:
          PULL blk osr
          SET val, 0x1, 0x0 [6]
          LDI X, 7
        tx_bit:
          OUT pin0, 1 [6]
          JMP X--, tx_bit
          SET val, 0x1, 0x1 [6]
          JMP tx_start

        .lane 1
          .div 65, 27
          .cfg shift_in=LSB, sync_bypass=1
          .in in0=L0_LOOP
          WAIT 1, in0, level
        rx_wait:
          WAIT 0, in0, edge
          LDI X, 7
          NOP [7]
          NOP [2]
        rx_bit:
          IN in0, 1 [6]
          JMP X--, rx_bit
          PUSH isr
          WAIT 1, in0, level
          JMP rx_wait
        """
    )
    sim = ProtocolSim(prog)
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
