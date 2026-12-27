"""End-to-end golden-model verification for mandatory protocol programs."""

from __future__ import annotations

from pathlib import Path
from typing import List

from sw.asm import assemble_file
from sw.sim import ProtocolSim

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
    for b in (addr_w, data_w, addr_r):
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
    # RX FIFO: [ack1=0, ack2=0, ack3=0, slave_read_byte]
    assert list(sim.lanes[0].rx_fifo) == [0x00, 0x00, 0x00, slave_read_byte]
    assert sim.lanes[0].irq is True
