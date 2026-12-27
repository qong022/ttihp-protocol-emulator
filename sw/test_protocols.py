"""End-to-end golden-model verification for mandatory protocol programs."""

from __future__ import annotations

from pathlib import Path
from typing import List

from sw.asm import assemble_file
from sw.sim import ProtocolSim, crc_init_value, crc_step_byte

PROGRAMS_DIR = Path(__file__).resolve().parent.parent / "programs"


def test_uart_tx_rx_program():
    prog = assemble_file(PROGRAMS_DIR / "uart_tx_rx.asm")
    payload = [0x55, 0xA3, 0x00, 0xFF, 0x42, 0xC9]
    sim = ProtocolSim(prog)
    for b in payload:
        assert sim.lanes[0].push_tx(b)
    # 6 bytes * 10 bits * 8 ticks * 65.11 cycles/tick ~= 31,252 cycles
    sim.run(38_000)
    assert list(sim.lanes[1].rx_fifo) == payload


def test_spi_controller_program():
    prog = assemble_file(PROGRAMS_DIR / "spi_controller.asm")
    tx_bytes = [0x9F, 0xA5, 0x3C]
    slave_tx_bytes = [0x5A, 0xC3, 0x7E]

    sim = ProtocolSim(prog)
    for b in tx_bytes:
        assert sim.lanes[0].push_tx(b)

    # Behavioral SPI Mode 0 slave connected to uio[0]=SCLK, uio[1]=MOSI, uio[2]=CS_N, uio[3]=MISO
    prev_sclk = 0
    prev_cs_n = 1
    slave_idx = 0
    bit_idx = 0
    rx_shift = 0
    slave_rx: List[int] = []

    sim.ext_uio_drive_mask = 0x08  # drive uio[3] (MISO)
    sim.ext_uio_in = 0x00

    def spi_slave_hook(s: ProtocolSim) -> None:
        nonlocal prev_sclk, prev_cs_n, slave_idx, bit_idx, rx_shift
        bus = s.resolve_uio_bus()
        sclk = (bus >> 0) & 1
        mosi = (bus >> 1) & 1
        cs_n = (bus >> 2) & 1

        if prev_cs_n == 1 and cs_n == 0:
            # Frame start: preload MSB of slave response onto MISO
            bit_idx = 0
            rx_shift = 0
            miso = (slave_tx_bytes[slave_idx] >> 7) & 1
            s.ext_uio_in = miso << 3
        elif cs_n == 0:
            if prev_sclk == 0 and sclk == 1:
                # Rising edge: sample MOSI
                rx_shift = ((rx_shift << 1) | mosi) & 0xFF
            elif prev_sclk == 1 and sclk == 0:
                # Falling edge: advance MISO bit
                bit_idx += 1
                if bit_idx < 8:
                    miso = (slave_tx_bytes[slave_idx] >> (7 - bit_idx)) & 1
                    s.ext_uio_in = miso << 3
        elif prev_cs_n == 0 and cs_n == 1:
            slave_rx.append(rx_shift)
            slave_idx = min(slave_idx + 1, len(slave_tx_bytes) - 1)
            s.ext_uio_in = 0x00

        prev_sclk = sclk
        prev_cs_n = cs_n

    sim.run(1_200, hook=spi_slave_hook)
    assert slave_rx == tx_bytes
    assert list(sim.lanes[0].rx_fifo) == slave_tx_bytes
    assert sim.lanes[0].irq is True


def test_i2c_controller_program():
    prog = assemble_file(PROGRAMS_DIR / "i2c_controller.asm")
    addr_w = 0xA0  # 0x50 << 1 | W
    data_w = 0x5A
    addr_r = 0xA1  # 0x50 << 1 | R
    slave_read_byte = 0xC7

    sim = ProtocolSim(prog)
    # 4th byte 0xFF keeps open-drain SDA released so target drives read byte
    for b in (addr_w, data_w, addr_r, 0xFF):
        assert sim.lanes[0].push_tx(b)

    # Behavioral Open-Drain I2C Target connected to uio[0]=SCL, uio[1]=SDA
    prev_scl = 1
    prev_sda = 1
    phase = "IDLE"  # IDLE, RX_BYTE, TX_ACK, TX_BYTE, RX_ACK
    bit_cnt = 0
    shreg = 0
    rx_bytes: List[int] = []
    events: List[str] = []
    pull_sda_low = False

    sim.ext_uio_drive_mask = 0x00
    sim.ext_uio_in = 0x00

    def set_sda_ack(low: bool) -> None:
        nonlocal pull_sda_low
        pull_sda_low = low
        sim.ext_uio_drive_mask = 0x02 if low else 0x00
        sim.ext_uio_in = 0x00

    def i2c_slave_hook(s: ProtocolSim) -> None:
        nonlocal prev_scl, prev_sda, phase, bit_cnt, shreg
        # Ignore our own pull-low when detecting master STOP/START transitions
        asic_out, asic_oe = s.get_uio_outputs()
        scl = 0 if ((asic_oe & 0x01) and not (asic_out & 0x01)) else 1
        sda_master = 0 if ((asic_oe & 0x02) and not (asic_out & 0x02)) else 1
        sda = 0 if (sda_master == 0 or pull_sda_low) else 1

        if prev_scl == 1 and scl == 1:
            if prev_sda == 1 and sda == 0:
                events.append("START")
                phase = "RX_BYTE"
                bit_cnt = 0
                shreg = 0
                set_sda_ack(False)
            elif prev_sda == 0 and sda == 1:
                events.append("STOP")
                phase = "IDLE"
                set_sda_ack(False)

        if phase == "RX_BYTE":
            if prev_scl == 0 and scl == 1:
                shreg = ((shreg << 1) | sda) & 0xFF
                bit_cnt += 1
            elif prev_scl == 1 and scl == 0 and bit_cnt == 8:
                rx_bytes.append(shreg)
                phase = "TX_ACK"
                set_sda_ack(True)  # drive ACK low

        elif phase == "TX_ACK":
            if prev_scl == 1 and scl == 0:
                set_sda_ack(False)
                # After addr_r (3rd byte), switch to sending slave_read_byte
                if len(rx_bytes) == 3:
                    phase = "TX_BYTE"
                    bit_cnt = 0
                    # Present MSB (bit 7) right away before first SCL rise
                    set_sda_ack(((slave_read_byte >> 7) & 1) == 0)
                else:
                    phase = "RX_BYTE"
                    bit_cnt = 0
                    shreg = 0

        elif phase == "TX_BYTE":
            if prev_scl == 1 and scl == 0:
                bit_cnt += 1
                if bit_cnt < 8:
                    set_sda_ack(((slave_read_byte >> (7 - bit_cnt)) & 1) == 0)
                else:
                    set_sda_ack(False)  # release SDA for master ACK/NACK
                    phase = "RX_ACK"

        elif phase == "RX_ACK":
            if prev_scl == 0 and scl == 1:
                events.append("NACK" if sda == 1 else "ACK")
                phase = "IDLE"

        prev_scl = scl
        prev_sda = sda

    sim.run(12_000, hook=i2c_slave_hook)
    assert events == ["START", "START", "NACK", "STOP"]
    assert rx_bytes == [addr_w, data_w, addr_r]
    # RX FIFO: [addr_w_echo, ack1, data_w_echo, ack2, addr_r_echo, ack3, read_byte, nack]
    assert list(sim.lanes[0].rx_fifo) == [
        addr_w, 0x00, data_w, 0x00, addr_r, 0x00, slave_read_byte, 0x01
    ]
    assert sim.lanes[0].irq is True


# ---------------------------------------------------------------------------
# Phase 4 stretch protocols (zero RTL changes)
# ---------------------------------------------------------------------------
def test_ws2812_cycle_exact_timing():
    """Verify exact WS2812B 40 ns tick pulse widths @ 50 MHz (T0H=400ns, T1H=800ns)."""
    prog = assemble_file(PROGRAMS_DIR / "ws2812.asm")
    grb_bytes = [0xA5, 0x00, 0xFF]  # mix of 0s, 1s, all-0, all-1
    sim = ProtocolSim(prog)
    for b in grb_bytes:
        assert sim.lanes[0].push_tx(b)

    prev_din = 0
    high_start = 0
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

    # 3 bytes * 8 bits * 31 ticks/bit * 2 clk/tick = 1488 cycles (+ overhead)
    sim.run(1_800, hook=ws_hook)

    expected_bits = [(b >> i) & 1 for b in grb_bytes for i in range(7, -1, -1)]
    assert len(high_widths) == len(expected_bits)
    # div=2 clk/tick @ 50 MHz => T0H = 10*2 = 20 cycles (400 ns), T1H = 20*2 = 40 cycles (800 ns)
    expected_high = [40 if bit else 20 for bit in expected_bits]
    assert high_widths == expected_high
    # Bit-to-bit periods within each byte equal 31*2 = 62 cycles (1240 ns)
    for byte_idx in range(len(grb_bytes)):
        base = byte_idx * 8
        for k in range(7):
            assert periods[base + k] == 62


def test_can_frame_hw_crc15_program():
    """Verify 1.000 Mbit/s CAN frame bitstream, HW CRC-15/CAN, and live ACK."""
    prog = assemble_file(PROGRAMS_DIR / "can_frame.asm")
    payload = [0x12, 0x34, 0x56]

    # Reference CRC-15/CAN (mode 2)
    expected_crc = crc_init_value(2)
    for b in payload:
        expected_crc = crc_step_byte(expected_crc, b, 2)

    sim = ProtocolSim(prog)
    for b in payload:
        assert sim.lanes[0].push_tx(b)

    # Sample open-drain CAN bus at 10 ticks/bit * 5 clk/tick = 50 cycles/bit @ 50 MHz
    bit_cycles = 50
    captured_bits: List[int] = []
    started = False
    sof_cycle = 0
    next_sample = 0
    ack_driven = False

    def can_rx_hook(s: ProtocolSim) -> None:
        nonlocal started, sof_cycle, next_sample, ack_driven
        asic_out, asic_oe = s.get_uio_outputs()
        master_dom = (asic_oe & 1) and not (asic_out & 1)
        bus = 0 if (master_dom or ack_driven) else 1

        if not started:
            if bus == 0:
                started = True
                sof_cycle = s.cycle
                next_sample = sof_cycle + bit_cycles // 2
            return

        bit_num = (s.cycle - sof_cycle) // bit_cycles
        # Drive dominant ACK during bit 41 (1 SOF + 24 data + 15 CRC + 1 delim = 41)
        if bit_num == 41:
            ack_driven = True
            s.ext_uio_drive_mask = 0x01
            s.ext_uio_in = 0x00
        elif ack_driven and bit_num >= 42:
            ack_driven = False
            s.ext_uio_drive_mask = 0x00

        if s.cycle == next_sample and len(captured_bits) < 43:
            captured_bits.append(bus)
            next_sample += bit_cycles

    sim.run(3_200, hook=can_rx_hook)

    assert len(captured_bits) == 43
    assert captured_bits[0] == 0  # SOF dominant
    data_bits = captured_bits[1:25]
    crc_bits = captured_bits[25:40]
    crc_delim = captured_bits[40]
    ack_slot = captured_bits[41]
    ack_delim = captured_bits[42]

    rx_payload = [
        sum(data_bits[i * 8 + j] << (7 - j) for j in range(8))
        for i in range(3)
    ]
    rx_crc = sum(crc_bits[j] << (14 - j) for j in range(15))

    assert rx_payload == payload
    assert rx_crc == expected_crc
    assert crc_delim == 1
    assert ack_slot == 0
    assert ack_delim == 1
    assert list(sim.lanes[0].rx_fifo) == [
        expected_crc & 0xFF,
        (expected_crc >> 8) & 0xFF,
        0x00,  # sampled dominant ACK
    ]
    assert sim.lanes[0].irq is True
