"""Focused unit tests for all v3-peak silicon features (matching src/*.v 1:1)."""

from __future__ import annotations

import zlib

from sw.asm import CHIP_ID_V3, MAGIC_ID_V3, assemble
from sw.sim import ProtocolSim, crc_init_value, crc_matches, crc_step_bit, crc_step_byte


def test_chip_id_and_magic_constants():
    assert CHIP_ID_V3 == 0xA6
    assert MAGIC_ID_V3 == 0x50453300


def test_crc32_ieee8023_standard_vector_and_residual():
    data = b"123456789"
    expected = zlib.crc32(data) & 0xFFFFFFFF
    assert expected == 0xCBF43926

    # Byte-wise CRC-32 matches zlib
    crc = crc_init_value(6)
    for b in data:
        crc = crc_step_byte(crc, b, 6)
    assert ((~crc) & 0xFFFFFFFF) == expected

    # Bit-wise (8 x 1-bit) matches byte-wise identically
    crc_bits = crc_init_value(6)
    for b in data:
        for i in range(8):
            crc_bits = crc_step_bit(crc_bits, (b >> i) & 1, 6)
    assert crc_bits == crc

    # Feeding inverted FCS (LSB-first) yields raw IEEE 802.3 residual 0xDEBB20E3 (~0x2144DF1C)
    fcs = (~crc) & 0xFFFFFFFF
    for shift in (0, 8, 16, 24):
        crc = crc_step_byte(crc, (fcs >> shift) & 0xFF, 6)
    assert crc == 0xDEBB20E3
    assert crc_matches(crc, 6) is True
    assert crc_matches(crc ^ 1, 6) is False


def test_crc32_in_protocol_lane_with_push_b2_b3():
    prog = assemble(
        """
        .lane 0
          .div 1, 0
          .cfg crc=CRC32
          .tx 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38
          CRC reset
          LDI Y, 7
        loop:
          PULL blk osr
          CRC byte osr
          JMP Y--, loop
          LDI X, 0x39
          CRC byte x
          PUSH crc_lo
          PUSH crc_hi
          PUSH_CRC_B2
          PUSH_CRC_B3
        done:
          JMP done
        """
    )
    sim = ProtocolSim(prog)
    sim.run(120)
    raw = [sim.lanes[0].pop_rx() for _ in range(4)]
    crc_val = raw[0] | (raw[1] << 8) | (raw[2] << 16) | (raw[3] << 24)
    assert ((~crc_val) & 0xFFFFFFFF) == (zlib.crc32(b"123456789") & 0xFFFFFFFF)


def test_jmp9_reaches_upper_512_word_sram():
    # Build > 200 NOPs so target sits above PC 200 (unreachable by 6-bit JMP)
    nops = "\n".join(["  NOP"] * 210)
    prog = assemble(
        f"""
        .lane 0
          .div 1, 0
          JMP9 high_entry
        {nops}
        high_entry:
          LDI X, 0xE7
          PUSH x
        done:
          JMP9 done
        """
    )
    assert len(prog.lanes[0].words) > 210
    sim = ProtocolSim(prog)
    sim.run(40)
    assert sim.lanes[0].pop_rx() == 0xE7


def test_fjoin_tx_16_and_fjoin_rx_16():
    prog = assemble(
        """
        .lane 0
          .cfg2 fjoin_tx=1
        hold0:
          JMP hold0
        .lane 1
          .cfg2 fjoin_rx=1
        hold1:
          JMP hold1
        """
    )
    sim = ProtocolSim(prog)
    for i in range(16):
        assert sim.lanes[0].push_tx(i) is True
    assert sim.lanes[0].push_tx(0x99) is False
    assert sim.lanes[0].tx_ovf is True
    assert sim.lanes[1].push_tx(0x01) is False  # RX-joined lane rejects TX push
    for i in range(16):
        sim.lanes[1].rx_fifo.append(i + 0x20)
    assert len(sim.lanes[1].rx_fifo) == 16


def test_pin_owner_blocks_unauthorized_drive_and_sets_config_err():
    # Lane 1 tries to drive uio0, which belongs to Lane 0 (0xAA55)
    prog = assemble(
        """
        .xbar uio0=L1_0
        .lane 1
          SET oe, 0x1, 0x1
          SET val, 0x1, 0x1
        hold:
          JMP hold
        """
    )
    sim = ProtocolSim(prog)
    sim.run(15)
    uio_out, uio_oe = sim.get_uio_outputs()
    assert (uio_oe & 1) == 0
    assert (uio_out & 1) == 0
    assert (sim.config_err & (1 << 4)) != 0


def test_open_drain_reset_clamp_invariant():
    prog = assemble(
        """
        .xbar od_mask=0xFF
        .lane 0
          SET oe, 0xF, 0xF
          SET val, 0xF, 0x0
        hold:
          JMP hold
        """
    )
    sim = ProtocolSim(prog)
    sim.run(10)
    out, oe = sim.get_uio_outputs()
    assert oe == 0x0F and out == 0x00
    # Assert async reset -> immediate clamp on uio_oe
    sim.rst_n = 0
    out_r, oe_r = sim.get_uio_outputs()
    assert oe_r == 0x00
    sim.step()
    assert sim.rst_sync2 == 0 and sim.get_uio_outputs()[1] == 0x00
    # Release reset -> stays clamped until 2-FF sync finishes even with non-zero pad_oe
    sim.rst_n = 1
    sim.pad_oe = 0x0F
    assert sim.rst_sync2 == 0 and sim.get_uio_outputs()[1] == 0x00
    sim.pad_oe = 0x00
    sim.step()
    assert sim.get_uio_outputs()[1] == 0x00


def test_wait_at_add_and_wait_at_time_and_timeout_edge():
    prog = assemble(
        """
        .lane 0
          .div 1, 0
          TS cap
          WAIT_AT_ADD 20
          WAIT_AT
          TS sub_xy
          PUSH x
          WAIT_AT_ADD 10
          WAIT_AT_EDGE 1, in0, edge
          PUSH x
        done:
          JMP done
        """
    )
    sim = ProtocolSim(prog)
    sim.ext_uio_drive_mask = 0x01
    sim.ext_uio_in = 0x00
    sim.run(80)
    dt = sim.lanes[0].pop_rx()
    edge_result = sim.lanes[0].pop_rx()
    assert 20 <= dt <= 24
    assert edge_result == 0  # timed out cleanly with X=0


def test_reflex_crossbar_zero_cycle_lane_wake():
    prog = assemble(
        """
        .reflex l1_src=L0_IRQ, l1_ts=0
        .lane 0
          .div 1, 0
          NOP [5]
          IRQ set
        done0:
          JMP done0

        .lane 1
          .div 1, 0
          WAIT_REFLEX
          LDI X, 0xC3
          PUSH x
        done1:
          JMP done1
        """
    )
    sim = ProtocolSim(prog)
    sim.run(40)
    assert sim.lanes[1].pop_rx() == 0xC3


def test_tape_sram_capture_rle_and_replay():
    prog = assemble(
        """
        .xbar uio0=L0_0
        .owner uio0=L0, uio1=TAPE
        .tape mode=CAPTURE_RLE, arm=1, div=0
        .lane 0
          .div 1, 0
          SET oe, 0x1, 0x1
          SET val, 0x1, 0x0 [5]
          SET val, 0x1, 0x1 [5]
          SET val, 0x1, 0x0 [5]
          SET val, 0x1, 0x1 [5]
        done:
          JMP done
        """
    )
    sim = ProtocolSim(prog)
    sim.run(80)
    # RLE capture should have recorded multiple transitions in 1024x16 Tape SRAM
    assert sim.tape_last_addr >= 2
    assert any(((sim.tape_mem[i] >> 8) & 1) == 0 for i in range(sim.tape_last_addr + 1))
    assert any(((sim.tape_mem[i] >> 8) & 1) == 1 for i in range(sim.tape_last_addr + 1))

    # Replay those recorded entries onto uio[1] (owned by TAPE)
    sim.xbar_sel[1] = 10  # TAPE output
    sim.tape_ctrl = 2 | 4  # REPLAY | arm
    sim._rep_ptr = 0
    sim._rep_state = 0
    seen = set()
    for _ in range(100):
        sim.step()
        out, oe = sim.get_uio_outputs()
        if (oe >> 1) & 1:
            seen.add((out >> 1) & 1)
    assert 0 in seen or 1 in seen


def test_lct_loaded_table_invokes_custom_encoding():
    # Program TX LUT as inverted NRZ (sym 0->1, sym 1->0) and RX LUT as inverted NRZ
    inv_tx = [((0 << 4) | (3 << 2) | 0 | 1) if (i & 1) == 0 else ((0 << 4) | (0 << 2) | 0 | 1) for i in range(32)]
    inv_rx = [((0 << 4) | (1 << 3) | (1 << 2)) if (i & 1) == 0 else ((0 << 4) | (0 << 3) | (1 << 2)) for i in range(32)]
    prog = assemble(
        f"""
        .lane 0
          .div 4, 0
          .cfg shift_out=LSB, sync_bypass=1
          .cfg2 lct=1
          .lct_tx {', '.join(str(x) for x in inv_tx)}
          .tx 0xA5
          SET oe, 0x1, 0x1
          PULL blk osr
          IRQ sync
          LDI X, 7
        txl:
          LCODE lct_tx, pin0
          JMP X--, txl
        done0:
          JMP done0
        .lane 1
          .div 4, 0
          .cfg shift_in=LSB, sync_bypass=1
          .cfg2 lct=1
          .lct_rx {', '.join(str(x) for x in inv_rx)}
          .in in0=L0_LOOP
          IRQ wait
          LDI X, 7
        rxl:
          LCODE lct_rx, in0
          JMP X--, rxl
          PUSH isr
        done1:
          JMP done1
        """
    )
    sim = ProtocolSim(prog)
    sim.run(120)
    # Inverted TX inverted back by RX recovers 0xA5!
    assert sim.lanes[1].pop_rx() == 0xA5
