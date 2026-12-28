"""End-to-end golden-model verification for all 11 protocol programs + torture tests."""

from __future__ import annotations

from pathlib import Path
from typing import List

from sw.asm import AssembledProgram, assemble_file
from sw.sim import FIFO_DEPTH, ProtocolSim, crc_init_value, crc_step_byte

PROGRAMS_DIR = Path(__file__).resolve().parent.parent / "programs"


# ---------------------------------------------------------------------------
# Mandatory core protocols (at 60 MHz)
# ---------------------------------------------------------------------------
def test_uart_tx_rx_program():
    prog = assemble_file(PROGRAMS_DIR / "uart_tx_rx.asm")
    payload = [0x55, 0xA3, 0x00, 0xFF, 0x42, 0xC9]
    sim = ProtocolSim(prog)
    for b in payload:
        assert sim.lanes[0].push_tx(b)
    sim.run(38_000)
    assert list(sim.lanes[1].rx_fifo) == payload


def test_spi_controller_program():
    prog = assemble_file(PROGRAMS_DIR / "spi_controller.asm")
    tx_bytes = [0x9F, 0xA5, 0x3C]
    slave_tx_bytes = [0x5A, 0xC3, 0x7E]

    sim = ProtocolSim(prog)
    for b in tx_bytes:
        assert sim.lanes[0].push_tx(b)

    prev_sclk, prev_cs_n, slave_idx, bit_idx, rx_shift = 0, 1, 0, 0, 0
    slave_rx: List[int] = []
    sim.ext_uio_drive_mask = 0x08
    sim.ext_uio_in = 0x00

    def spi_slave_hook(s: ProtocolSim) -> None:
        nonlocal prev_sclk, prev_cs_n, slave_idx, bit_idx, rx_shift
        bus = s.resolve_uio_bus()
        sclk, mosi, cs_n = (bus >> 0) & 1, (bus >> 1) & 1, (bus >> 2) & 1
        if prev_cs_n == 1 and cs_n == 0:
            bit_idx, rx_shift = 0, 0
            s.ext_uio_in = ((slave_tx_bytes[slave_idx] >> 7) & 1) << 3
        elif cs_n == 0:
            if prev_sclk == 0 and sclk == 1:
                rx_shift = ((rx_shift << 1) | mosi) & 0xFF
            elif prev_sclk == 1 and sclk == 0:
                bit_idx += 1
                if bit_idx < 8:
                    s.ext_uio_in = ((slave_tx_bytes[slave_idx] >> (7 - bit_idx)) & 1) << 3
        elif prev_cs_n == 0 and cs_n == 1:
            slave_rx.append(rx_shift)
            slave_idx = min(slave_idx + 1, len(slave_tx_bytes) - 1)
            s.ext_uio_in = 0x00
        prev_sclk, prev_cs_n = sclk, cs_n

    sim.run(1_200, hook=spi_slave_hook)
    assert slave_rx == tx_bytes
    assert list(sim.lanes[0].rx_fifo) == slave_tx_bytes
    assert sim.lanes[0].irq is True


def _run_i2c_controller_scenario(stretch_cycles: int = 0, nack_data: bool = False):
    prog = assemble_file(PROGRAMS_DIR / "i2c_controller.asm")
    addr_w, data_w, addr_r, slave_read_byte = 0xA0, 0x5A, 0xA1, 0xC7

    sim = ProtocolSim(prog)
    for b in (addr_w, data_w, addr_r, 0xFF):
        assert sim.lanes[0].push_tx(b)

    prev_scl, prev_sda = 1, 1
    phase, bit_cnt, shreg = "IDLE", 0, 0
    rx_bytes: List[int] = []
    events: List[str] = []
    pull_sda_low = False
    stretch_rem = 0
    did_stretch = False

    def update_ext() -> None:
        mask = (0x02 if pull_sda_low else 0) | (0x01 if stretch_rem > 0 else 0)
        sim.ext_uio_drive_mask = mask
        sim.ext_uio_in = 0x00

    def hook(s: ProtocolSim) -> None:
        nonlocal prev_scl, prev_sda, phase, bit_cnt, shreg, pull_sda_low, stretch_rem, did_stretch
        asic_out, asic_oe = s.get_uio_outputs()
        scl_m = 0 if ((asic_oe & 0x01) and not (asic_out & 0x01)) else 1
        sda_m = 0 if ((asic_oe & 0x02) and not (asic_out & 0x02)) else 1

        if stretch_rem > 0:
            stretch_rem -= 1
            if stretch_rem == 0:
                update_ext()

        scl = 0 if (scl_m == 0 or stretch_rem > 0) else 1
        sda = 0 if (sda_m == 0 or pull_sda_low) else 1

        if prev_scl == 1 and scl == 1:
            if prev_sda == 1 and sda == 0:
                events.append("START")
                phase, bit_cnt, shreg, pull_sda_low = "RX_BYTE", 0, 0, False
                update_ext()
            elif prev_sda == 0 and sda == 1:
                events.append("STOP")
                phase, pull_sda_low = "IDLE", False
                update_ext()

        if phase == "RX_BYTE":
            if prev_scl == 0 and scl == 1:
                shreg = ((shreg << 1) | sda) & 0xFF
                bit_cnt += 1
            elif prev_scl == 1 and scl == 0 and bit_cnt == 8:
                rx_bytes.append(shreg)
                phase = "TX_ACK"
                # Optionally stretch SCL low before ACK #2 and optionally NACK data_w
                if stretch_cycles > 0 and len(rx_bytes) == 2 and not did_stretch:
                    stretch_rem = stretch_cycles
                    did_stretch = True
                pull_sda_low = not (nack_data and len(rx_bytes) == 2)
                update_ext()
        elif phase == "TX_ACK":
            if prev_scl == 1 and scl == 0:
                if len(rx_bytes) == 3:
                    phase, bit_cnt = "TX_BYTE", 0
                    pull_sda_low = (((slave_read_byte >> 7) & 1) == 0)
                else:
                    phase, bit_cnt, shreg, pull_sda_low = "RX_BYTE", 0, 0, False
                update_ext()
        elif phase == "TX_BYTE":
            if prev_scl == 1 and scl == 0:
                bit_cnt += 1
                if bit_cnt < 8:
                    pull_sda_low = (((slave_read_byte >> (7 - bit_cnt)) & 1) == 0)
                else:
                    pull_sda_low = False
                    phase = "RX_ACK"
                update_ext()
        elif phase == "RX_ACK":
            if prev_scl == 0 and scl == 1:
                events.append("NACK" if sda == 1 else "ACK")
                phase = "IDLE"

        prev_scl, prev_sda = scl, sda

    sim.run(14_000, hook=hook)
    return events, rx_bytes, list(sim.lanes[0].rx_fifo), sim.lanes[0].irq, did_stretch


def test_i2c_controller_program():
    events, rx_bytes, rx_fifo, irq, _ = _run_i2c_controller_scenario()
    assert events == ["START", "START", "NACK", "STOP"]
    assert rx_bytes == [0xA0, 0x5A, 0xA1]
    assert rx_fifo == [0xA0, 0x00, 0x5A, 0x00, 0xA1, 0x00, 0xC7, 0x01]
    assert irq is True


def test_i2c_torture_nack_and_clock_stretching():
    """Torture test: target stretches SCL low for 180 clk cycles AND NACKs data write."""
    events, rx_bytes, rx_fifo, irq, did_stretch = _run_i2c_controller_scenario(
        stretch_cycles=180, nack_data=True
    )
    assert did_stretch is True
    assert events == ["START", "START", "NACK", "STOP"]
    assert rx_bytes == [0xA0, 0x5A, 0xA1]
    # ACK2 byte is 0x01 (NACK) while addr_w/addr_r ACKs are 0x00
    assert rx_fifo == [0xA0, 0x00, 0x5A, 0x01, 0xA1, 0x00, 0xC7, 0x01]
    assert irq is True


def test_ws2812_cycle_exact_timing():
    prog = assemble_file(PROGRAMS_DIR / "ws2812.asm")
    grb_bytes = [0xA5, 0x00, 0xFF]
    sim = ProtocolSim(prog)
    for b in grb_bytes:
        assert sim.lanes[0].push_tx(b)

    prev_din, high_start = 0, 0
    high_widths: List[int] = []
    periods: List[int] = []

    def ws_hook(s: ProtocolSim) -> None:
        nonlocal prev_din, high_start
        out, oe = s.get_uio_outputs()
        din = (out & 1) if (oe & 1) else 0
        if prev_din == 0 and din == 1:
            if high_widths:
                periods.append(s.cycle - high_start)
            high_start = s.cycle
        elif prev_din == 1 and din == 0:
            high_widths.append(s.cycle - high_start)
        prev_din = din

    sim.run(2_100, hook=ws_hook)
    expected_bits = [(b >> i) & 1 for b in grb_bytes for i in range(7, -1, -1)]
    assert high_widths == [48 if bit else 24 for bit in expected_bits]
    for byte_idx in range(len(grb_bytes)):
        for k in range(7):
            assert periods[byte_idx * 8 + k] == 75


def test_can_frame_hw_crc15_program():
    prog = assemble_file(PROGRAMS_DIR / "can_frame.asm")
    payload = [0x12, 0x34, 0x56]
    expected_crc = crc_init_value(2)
    for b in payload:
        expected_crc = crc_step_byte(expected_crc, b, 2)

    sim = ProtocolSim(prog)
    for b in payload:
        assert sim.lanes[0].push_tx(b)

    bit_cycles = 60  # 10 ticks * 6 clk/tick @ 60 MHz = 1.000 Mbit/s
    captured_bits: List[int] = []
    started, sof_cycle, next_sample, ack_driven = False, 0, 0, False

    def can_rx_hook(s: ProtocolSim) -> None:
        nonlocal started, sof_cycle, next_sample, ack_driven
        asic_out, asic_oe = s.get_uio_outputs()
        master_dom = (asic_oe & 1) and not (asic_out & 1)
        bus = 0 if (master_dom or ack_driven) else 1
        if not started:
            if bus == 0:
                started, sof_cycle = True, s.cycle
                next_sample = sof_cycle + bit_cycles // 2
            return
        bit_num = (s.cycle - sof_cycle) // bit_cycles
        if bit_num == 41:
            ack_driven = True
            s.ext_uio_drive_mask, s.ext_uio_in = 0x01, 0x00
        elif ack_driven and bit_num >= 42:
            ack_driven = False
            s.ext_uio_drive_mask = 0x00
        if s.cycle == next_sample and len(captured_bits) < 43:
            captured_bits.append(bus)
            next_sample += bit_cycles

    sim.run(3_200, hook=can_rx_hook)
    assert len(captured_bits) == 43
    assert captured_bits[0] == 0
    rx_payload = [sum(captured_bits[1 + i * 8 + j] << (7 - j) for j in range(8)) for i in range(3)]
    rx_crc = sum(captured_bits[25 + j] << (14 - j) for j in range(15))
    assert rx_payload == payload
    assert rx_crc == expected_crc
    assert captured_bits[40:] == [1, 0, 1]
    assert list(sim.lanes[0].rx_fifo) == [expected_crc & 0xFF, (expected_crc >> 8) & 0xFF, 0x00]
    assert sim.lanes[0].irq is True


# ---------------------------------------------------------------------------
# 6 new v2 protocols (firmware-only, <= 64 words/lane)
# ---------------------------------------------------------------------------
def test_spi_target_program():
    prog = assemble_file(PROGRAMS_DIR / "spi_target.asm")
    master_tx, slave_tx = 0xA6, 0x5D
    sim = ProtocolSim(prog)
    assert sim.lanes[0].push_tx(slave_tx)
    # Idle CS_N=1 (ext_in bit 2 = ui_in[5]), SCLK=0, MOSI=0
    sim.ext_in = 0x04
    sim.ext_uio_drive_mask = 0x03  # drive uio[0]=SCLK, uio[1]=MOSI
    sim.ext_uio_in = 0x00
    sim.run(20)

    # Assert CS_N low
    sim.ext_in = 0x00
    sim.run(10)
    master_rx = 0
    for i in range(7, -1, -1):
        mosi = (master_tx >> i) & 1
        sim.ext_uio_in = mosi << 1  # SCLK=0, drive MOSI
        sim.run(12)
        out, oe = sim.get_uio_outputs()
        assert (oe & 0x08) != 0, "MISO must be enabled while CS_N low"
        miso = (out >> 3) & 1
        master_rx = (master_rx << 1) | miso
        sim.ext_uio_in = (mosi << 1) | 0x01  # SCLK=1
        sim.run(12)
    sim.ext_uio_in = 0x00
    sim.run(10)
    sim.ext_in = 0x04  # deassert CS_N high
    sim.run(20)

    assert master_rx == slave_tx
    assert list(sim.lanes[0].rx_fifo) == [master_tx]
    assert sim.lanes[0].irq is True


def test_i2c_target_write_and_read():
    prog = assemble_file(PROGRAMS_DIR / "i2c_target.asm")

    def drive_bus(sim: ProtocolSim, scl: int, sda: int) -> None:
        sim.ext_uio_drive_mask = ((0 if scl else 1) << 0) | ((0 if sda else 1) << 1)
        sim.ext_uio_in = 0x00

    # --- Case 1: Master WRITE (0xA0, 0x3C) ---
    sim = ProtocolSim(prog)
    drive_bus(sim, 1, 1)
    sim.run(20)
    drive_bus(sim, 1, 0)  # START
    sim.run(15)
    drive_bus(sim, 0, 0)
    sim.run(15)

    acks = []
    for byte in (0xA0, 0x3C):
        for i in range(7, -1, -1):
            bit = (byte >> i) & 1
            drive_bus(sim, 0, bit)
            sim.run(15)
            drive_bus(sim, 1, bit)
            sim.run(15)
        drive_bus(sim, 0, 1)  # release SDA for target ACK
        sim.run(15)
        drive_bus(sim, 1, 1)
        sim.run(10)
        acks.append(sim.resolve_uio_bus() & 0x02)
        sim.run(5)
        drive_bus(sim, 0, 1)
        sim.run(15)
    # STOP
    drive_bus(sim, 0, 0)
    sim.run(15)
    drive_bus(sim, 1, 0)
    sim.run(15)
    drive_bus(sim, 1, 1)
    sim.run(30)

    assert acks == [0, 0]
    assert list(sim.lanes[0].rx_fifo) == [0xA0, 0x3C]
    assert sim.lanes[0].irq is True

    # --- Case 2: Master READ (0xA1 -> slave sends 0xE5) ---
    sim = ProtocolSim(prog)
    assert sim.lanes[0].push_tx(0xE5)
    drive_bus(sim, 1, 1)
    sim.run(20)
    drive_bus(sim, 1, 0)  # START
    sim.run(15)
    drive_bus(sim, 0, 0)
    sim.run(15)
    for i in range(7, -1, -1):
        bit = (0xA1 >> i) & 1
        drive_bus(sim, 0, bit)
        sim.run(15)
        drive_bus(sim, 1, bit)
        sim.run(15)
    drive_bus(sim, 0, 1)
    sim.run(15)
    drive_bus(sim, 1, 1)
    sim.run(10)
    assert (sim.resolve_uio_bus() & 0x02) == 0  # target ACKed addr+R
    sim.run(5)
    drive_bus(sim, 0, 1)
    sim.run(15)
    rd_val = 0
    for _ in range(8):
        drive_bus(sim, 1, 1)
        sim.run(10)
        rd_val = (rd_val << 1) | ((sim.resolve_uio_bus() >> 1) & 1)
        sim.run(5)
        drive_bus(sim, 0, 1)
        sim.run(15)
    # Master NACK + STOP
    drive_bus(sim, 1, 1)
    sim.run(15)
    drive_bus(sim, 0, 0)
    sim.run(15)
    drive_bus(sim, 1, 0)
    sim.run(15)
    drive_bus(sim, 1, 1)
    sim.run(30)

    assert rd_val == 0xE5
    assert list(sim.lanes[0].rx_fifo) == [0xA1, 0x01]
    assert sim.lanes[0].irq is True


def test_usb_ls_tx_nrzi_bitstuff_crc16_eop():
    """Verify Low-Speed USB 1.5 Mbit/s: NRZI, auto bit-stuffing, CRC-16/USB, SE0/SE0/J."""
    prog = assemble_file(PROGRAMS_DIR / "usb_ls_tx.asm")
    # 0xFF data forces hardware bit-stuffing (6 consecutive 1s -> stuffed 0!)
    packet_in = [0x80, 0xC3, 0xFF, 0x55]
    raw_crc = crc_init_value(5)
    for b in packet_in[2:]:
        raw_crc = crc_step_byte(raw_crc, b, 5)
    exp_crc = (~raw_crc) & 0xFFFF
    expected_bytes = packet_in + [exp_crc & 0xFF, (exp_crc >> 8) & 0xFF]

    sim = ProtocolSim(prog)
    for b in packet_in:
        assert sim.lanes[0].push_tx(b)

    bit_cycles = 40  # 8 ticks * 5 clk/tick @ 60 MHz = 1.500 Mbit/s exact
    started, start_cyc, next_sample = False, 0, 0
    symbols: List[tuple] = []

    def usb_hook(s: ProtocolSim) -> None:
        nonlocal started, start_cyc, next_sample
        out, oe = s.get_uio_outputs()
        if (oe & 0x03) != 0x03:
            return
        dm, dp = out & 1, (out >> 1) & 1
        if not started:
            # First transition from J (dm=1, dp=0) to K (dm=0, dp=1) starts SYNC
            if dm == 0 and dp == 1:
                started, start_cyc = True, s.cycle
                next_sample = start_cyc + bit_cycles // 2
            return
        if s.cycle == next_sample and len(symbols) < 60:
            symbols.append((dm, dp))
            next_sample += bit_cycles

    sim.run(3_200, hook=usb_hook)

    # Verify SE0 (0,0), SE0 (0,0), J (1,0) EOP appears cleanly
    se0_idx = next(i for i in range(len(symbols) - 2) if symbols[i] == (0, 0))
    assert symbols[se0_idx : se0_idx + 3] == [(0, 0), (0, 0), (1, 0)]

    # Decode NRZI (J=1, K=0; no transition=1, transition=0) + unstuff 6 consecutive 1s
    nrzi_bits = [dm for dm, _ in symbols[:se0_idx]]
    prev = 1  # idle J-state
    ones = 0
    decoded_bits: List[int] = []
    stuffed_count = 0
    for sig in nrzi_bits:
        b = 1 if sig == prev else 0
        prev = sig
        if ones == 6:
            assert b == 0, "USB bit-stuff violation: expected stuffed 0 after six 1s"
            stuffed_count += 1
            ones = 0
            continue
        decoded_bits.append(b)
        ones = ones + 1 if b == 1 else 0

    assert stuffed_count >= 1, "Expected hardware bit-stuffing to trigger on 0xFF payload"
    rx_bytes = [
        sum(decoded_bits[i * 8 + j] << j for j in range(8))
        for i in range(len(decoded_bits) // 8)
    ]
    assert rx_bytes == expected_bytes
    assert list(sim.lanes[0].rx_fifo) == [exp_crc & 0xFF, (exp_crc >> 8) & 0xFF]
    assert sim.lanes[0].irq is True


def test_eth_10baset_manchester_tx():
    """Verify exact 10.000 Mbit/s IEEE 802.3 differential Manchester TX (50 ns half-bits)."""
    prog = assemble_file(PROGRAMS_DIR / "eth_10baset_tx.asm")
    frame = [0x55, 0xD5, 0xA3, 0x0F]
    sim = ProtocolSim(prog)
    for b in frame:
        assert sim.lanes[0].push_tx(b)

    half_bits: List[tuple] = []
    started = False
    next_sample = 0

    def eth_hook(s: ProtocolSim) -> None:
        nonlocal started, next_sample
        out, oe = s.get_uio_outputs()
        if (oe & 0x03) != 0x03:
            return
        tp, tn = out & 1, (out >> 1) & 1
        if not started:
            if tp != tn:
                started = True
                next_sample = s.cycle + 1  # center of 3-cycle (50 ns) half-bit
            return
        if s.cycle == next_sample and len(half_bits) < len(frame) * 16:
            half_bits.append((tp, tn))
            next_sample += 3  # exact 50.00 ns @ 60 MHz

    sim.run(300, hook=eth_hook)
    assert len(half_bits) == len(frame) * 16
    # Verify differential signaling and decode IEEE 802.3 (bit == second half)
    for tp, tn in half_bits:
        assert tp == (tn ^ 1)
    decoded = []
    for byte_i in range(len(frame)):
        val = 0
        for bit_i in range(8):
            h0, _ = half_bits[(byte_i * 8 + bit_i) * 2]
            h1, _ = half_bits[(byte_i * 8 + bit_i) * 2 + 1]
            assert h0 == (h1 ^ 1), "Manchester mid-bit transition missing"
            val |= h1 << bit_i
        decoded.append(val)
    assert decoded == frame


def test_onewire_ds18b20_program():
    """Verify open-drain 1-Wire reset/presence, write 0xCC, read 0xB8 + HW CRC-8/MAXIM."""
    prog = assemble_file(PROGRAMS_DIR / "onewire_ds18b20.asm")
    cmd_byte, dev_byte = 0xCC, 0xB8
    exp_crc = crc_step_byte(0x00, dev_byte, 3)

    sim = ProtocolSim(prog)
    assert sim.lanes[0].push_tx(cmd_byte)

    # Behavioral DS18B20 open-drain slave on uio[0]
    prev_dq = 1
    low_start = 0
    phase = "WAIT_RST"
    drive_low_until = 0
    wr_bits: List[int] = []
    rd_idx = 0
    sample_at = 0

    def ow_hook(s: ProtocolSim) -> None:
        nonlocal prev_dq, low_start, phase, drive_low_until, rd_idx, sample_at
        out, oe = s.get_uio_outputs()
        m_low = (oe & 1) and not (out & 1)
        s_low = s.cycle < drive_low_until
        sim.ext_uio_drive_mask = 0x01 if s_low else 0x00
        sim.ext_uio_in = 0x00
        dq = 0 if (m_low or s_low) else 1

        if phase == "WAIT_RST":
            if prev_dq == 1 and dq == 0:
                low_start = s.cycle
            elif prev_dq == 0 and dq == 1 and (s.cycle - low_start) >= 24_000:
                # 480 us reset seen -> pull presence low from +30us to +180us
                phase = "PRESENCE"
                drive_low_until = s.cycle + 12_000
                sample_at = s.cycle + 28_000  # presence window ends
        elif phase == "PRESENCE":
            if s.cycle >= sample_at:
                phase = "WR_BYTE"
        elif phase == "WR_BYTE":
            if prev_dq == 1 and dq == 0:
                low_start = s.cycle
                sample_at = s.cycle + 1_500  # sample master write slot at 25 us
            elif sample_at and s.cycle == sample_at:
                wr_bits.append(dq)
                sample_at = 0
                if len(wr_bits) == 8:
                    phase = "RD_BYTE"
        elif phase == "RD_BYTE":
            if prev_dq == 1 and dq == 0 and rd_idx < 8:
                if ((dev_byte >> rd_idx) & 1) == 0:
                    drive_low_until = s.cycle + 1_800  # hold 0 for 30 us
                rd_idx += 1
        prev_dq = dq

    # ~1,800 us * 60 cycles/us = 108,000 cycles (run 130,000 with margin)
    sim.run(130_000, hook=ow_hook)
    assert sum(b << i for i, b in enumerate(wr_bits)) == cmd_byte
    assert list(sim.lanes[0].rx_fifo) == [0x00, dev_byte, exp_crc]
    assert sim.lanes[0].irq is True


def test_bus_analyzer_edge_timestamping():
    """Verify cycle-exact 60 MHz edge timestamping via TS opcode."""
    prog = assemble_file(PROGRAMS_DIR / "bus_analyzer.asm")
    sim = ProtocolSim(prog)
    sim.ext_in = 0x00

    # Generate pulse on EXT0 (ui_in[3]): rise at cycle 50, fall at 173 (width=123), rise at 310 (period=260)
    def stim(s: ProtocolSim) -> None:
        if s.cycle == 50:
            s.ext_in = 0x01
        elif s.cycle == 173:
            s.ext_in = 0x00
        elif s.cycle == 310:
            s.ext_in = 0x01

    sim.run(400, hook=stim)
    rx = list(sim.lanes[0].rx_fifo)
    assert len(rx) == 8
    t0 = rx[0] | (rx[1] << 8)
    t1 = rx[2] | (rx[3] << 8)
    t2 = rx[4] | (rx[5] << 8)
    delta = rx[6] | (rx[7] << 8)
    assert ((t1 - t0) & 0xFFFF) == 123
    assert ((t2 - t0) & 0xFFFF) == 260
    assert delta == 9  # TS cap (1) + NOP [7] (8)
    assert sim.lanes[0].irq is True


# ---------------------------------------------------------------------------
# Torture tests: back-to-back UART, dual-lane heterogeneous, FIFO stress
# ---------------------------------------------------------------------------
def test_torture_uart_back_to_back_12_bytes():
    """Stream 12 back-to-back UART bytes (exceeding 8-entry FIFO) with zero loss."""
    prog = assemble_file(PROGRAMS_DIR / "uart_tx_rx.asm")
    payload = [0x00, 0xFF, 0x55, 0xAA, 0x01, 0x80, 0x7F, 0xFE, 0x12, 0x34, 0x56, 0x78]
    sim = ProtocolSim(prog)
    for b in payload[:8]:
        assert sim.lanes[0].push_tx(b)
    tx_idx = 8
    got_rx: List[int] = []

    def stream_hook(s: ProtocolSim) -> None:
        nonlocal tx_idx
        while tx_idx < len(payload) and len(s.lanes[0].tx_fifo) < FIFO_DEPTH:
            s.lanes[0].push_tx(payload[tx_idx])
            tx_idx += 1
        while s.lanes[1].rx_fifo:
            got_rx.append(s.lanes[1].rx_fifo.popleft())

    sim.run(75_000, hook=stream_hook)
    assert got_rx == payload


def test_torture_dual_lane_simultaneous_can_and_10baset():
    """Run CAN 1.0 Mbit/s (L0) and 10BASE-T 10 Mbit/s Manchester (L1) concurrently!"""
    can_prog = assemble_file(PROGRAMS_DIR / "can_frame.asm")
    eth_prog = assemble_file(PROGRAMS_DIR / "eth_10baset_tx.asm")

    combined = AssembledProgram()
    combined.od_mask = 0x01
    combined.xbar_sel = [0, 4, 5, 10, 10, 10, 10, 10]  # uio0=CAN(L0_0), uio1/2=ETH(L1_0/1)
    combined.lanes[0] = can_prog.lanes[0]
    combined.lanes[1] = eth_prog.lanes[0]
    # Grant atomic PIN_OWNER: uio0=L0 (01), uio1=L1 (10), uio2=L1 (10)
    combined.pin_owner = (combined.pin_owner & ~0x003F) | (0b10 << 4) | (0b10 << 2) | 0b01

    can_payload = [0xAB, 0xCD, 0xEF]
    eth_payload = [0x55, 0xD5, 0x99]
    exp_crc = crc_init_value(2)
    for b in can_payload:
        exp_crc = crc_step_byte(exp_crc, b, 2)

    sim = ProtocolSim(combined)
    for b in can_payload:
        sim.lanes[0].push_tx(b)
    for b in eth_payload:
        sim.lanes[1].push_tx(b)

    # Track CAN on uio[0] and 10BASE-T on uio[2:1] simultaneously!
    can_started, can_sof, can_next = False, 0, 0
    can_bits: List[int] = []
    eth_started, eth_next = False, 0
    eth_halves: List[tuple] = []

    def dual_hook(s: ProtocolSim) -> None:
        nonlocal can_started, can_sof, can_next, eth_started, eth_next
        out, oe = s.get_uio_outputs()
        can_bus = 0 if ((oe & 1) and not (out & 1)) else 1
        if not can_started:
            if can_bus == 0:
                can_started, can_sof, can_next = True, s.cycle, s.cycle + 30
        elif s.cycle == can_next and len(can_bits) < 40:
            can_bits.append(can_bus)
            can_next += 60

        if (oe & 0x06) == 0x06:
            tp, tn = (out >> 1) & 1, (out >> 2) & 1
            if not eth_started:
                if tp != tn:
                    eth_started, eth_next = True, s.cycle + 1
            elif s.cycle == eth_next and len(eth_halves) < len(eth_payload) * 16:
                eth_halves.append((tp, tn))
                eth_next += 3

    sim.run(3_000, hook=dual_hook)

    rx_can = [sum(can_bits[1 + i * 8 + j] << (7 - j) for j in range(8)) for i in range(3)]
    rx_crc = sum(can_bits[25 + j] << (14 - j) for j in range(15))
    assert rx_can == can_payload
    assert rx_crc == exp_crc
    rx_eth = [
        sum(eth_halves[(i * 8 + j) * 2 + 1][0] << j for j in range(8))
        for i in range(len(eth_payload))
    ]
    assert rx_eth == eth_payload
    assert sim.lanes[0].irq is True


def test_torture_fifo_full_empty_boundary():
    """Verify exact 8-entry FIFO limits, non-blocking fallback, and wraparound."""
    sim = ProtocolSim()
    for i in range(FIFO_DEPTH):
        assert sim.lanes[0].push_tx(i + 0x10) is True
    assert sim.lanes[0].push_tx(0xFF) is False  # rejected cleanly when full
    for i in range(FIFO_DEPTH // 2):
        assert sim.lanes[0].tx_fifo.popleft() == i + 0x10
    for i in range(FIFO_DEPTH // 2):
        assert sim.lanes[0].push_tx(i + 0x80) is True
    assert list(sim.lanes[0].tx_fifo) == [0x14, 0x15, 0x16, 0x17, 0x80, 0x81, 0x82, 0x83]
