# SPDX-FileCopyrightText: © 2026 Sajit Gazula
# SPDX-License-Identifier: Apache-2.0
"""Cocotb verification suite for tt_um_sajitgazula_protocol_emu.

Works identically for both RTL simulation and IHP 130nm gate-level simulation
(no internal hierarchical probes; interacts strictly via top-level pins and
the SPI Host Loader).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

# Allow importing sw/ toolchain inside GitHub Actions cocotb runner
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sw.asm import AssembledProgram, assemble_file  # noqa: E402
from sw.sim import crc_init_value, crc_step_byte  # noqa: E402

PROGRAMS_DIR = REPO_ROOT / "programs"

# Register addresses (match docs/isa.md section 5)
REG_GLOBAL_CTRL = 0x00
REG_FIFO_STATUS = 0x01
REG_IRQ_STATUS = 0x02
REG_CHIP_ID = 0x03
REG_XBAR_OD_MASK = 0x04
REG_XBAR_SEL_BASE = 0x05

LANE_BASE = {0: 0x10, 1: 0x20}
OFF_CFG = 0x0
OFF_IN_SEL = 0x1
OFF_DIV_INT_LO = 0x2
OFF_DIV_INT_HI = 0x3
OFF_DIV_FRAC = 0x4
OFF_IMEM_ADDR = 0x5
OFF_IMEM_DATA_LO = 0x6
OFF_TX_FIFO = 0x8
OFF_RX_FIFO = 0x9
OFF_FIFO_LVL = 0xF

# SPI timing (in 60 MHz clk cycles): 5 high + 5 low = 6 MHz SPI
SPI_HALF_CYCLES = 5


def _set_spi_pins(dut, cs_n: int, sclk: int, mosi: int, ext_in: int = 0) -> None:
    val = ((ext_in & 0x1F) << 3) | ((mosi & 1) << 2) | ((sclk & 1) << 1) | (cs_n & 1)
    dut.ui_in.value = val


async def reset_dut(dut, uio_in: int = 0xFF) -> None:
    clock = Clock(dut.clk, 20000, unit="ps")  # 50 MHz (even ps period)
    cocotb.start_soon(clock.start())
    dut.ena.value = 1
    dut.uio_in.value = uio_in
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 12)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 4)


async def spi_transfer_byte(dut, tx_byte: int, ext_in: int = 0) -> int:
    rx_byte = 0
    for bit_idx in range(7, -1, -1):
        mosi = (tx_byte >> bit_idx) & 1
        _set_spi_pins(dut, cs_n=0, sclk=0, mosi=mosi, ext_in=ext_in)
        await ClockCycles(dut.clk, SPI_HALF_CYCLES)
        # Rising edge: slave samples MOSI; host samples MISO
        miso = int(dut.uo_out.value) & 1
        rx_byte = (rx_byte << 1) | miso
        _set_spi_pins(dut, cs_n=0, sclk=1, mosi=mosi, ext_in=ext_in)
        await ClockCycles(dut.clk, SPI_HALF_CYCLES)
    _set_spi_pins(dut, cs_n=0, sclk=0, mosi=0, ext_in=ext_in)
    return rx_byte


async def spi_write(dut, addr: int, data: List[int]) -> None:
    _set_spi_pins(dut, cs_n=0, sclk=0, mosi=0)
    await ClockCycles(dut.clk, 4)
    await spi_transfer_byte(dut, 0x80 | (addr & 0x7F))
    for b in data:
        await spi_transfer_byte(dut, b & 0xFF)
    await ClockCycles(dut.clk, 4)
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0)
    await ClockCycles(dut.clk, 4)


async def spi_read(dut, addr: int, count: int = 1) -> List[int]:
    _set_spi_pins(dut, cs_n=0, sclk=0, mosi=0)
    await ClockCycles(dut.clk, 4)
    await spi_transfer_byte(dut, addr & 0x7F)
    out = []
    for _ in range(count):
        out.append(await spi_transfer_byte(dut, 0x00))
    await ClockCycles(dut.clk, 4)
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0)
    await ClockCycles(dut.clk, 4)
    return out


async def load_program(dut, prog: AssembledProgram, start_mask: int = 0x03) -> None:
    """Upload crossbar settings, lane configs, and burst-loaded IMEM via SPI."""
    # Disable lanes while loading
    await spi_write(dut, REG_GLOBAL_CTRL, [0x00])
    # Crossbar settings
    await spi_write(dut, REG_XBAR_OD_MASK, [prog.od_mask] + prog.xbar_sel_bytes())
    # Configure and load each lane
    for idx in (0, 1):
        base = LANE_BASE[idx]
        lane = prog.lanes[idx]
        await spi_write(
            dut,
            base + OFF_CFG,
            [
                lane.cfg_byte,
                lane.in_sel_byte,
                lane.div_int & 0xFF,
                (lane.div_int >> 8) & 0xFF,
                lane.div_frac & 0xFF,
                0x00,  # IMEM_ADDR = 0
            ],
        )
        if lane.words:
            # Burst alternating LO/HI bytes in a single SPI transfer
            payload: List[int] = []
            for w in lane.words:
                payload.append(w & 0xFF)
                payload.append((w >> 8) & 0xFF)
            await spi_write(dut, base + OFF_IMEM_DATA_LO, payload)
        # Soft-reset lane & clear FIFOs before starting
        rst_bit = 0x44 if idx == 0 else 0x88
        await spi_write(dut, REG_GLOBAL_CTRL, [rst_bit])
    # Start requested lanes atomically
    await spi_write(dut, REG_GLOBAL_CTRL, [start_mask & 0x03])


@cocotb.test()
async def test_spi_loader_chip_id_and_regs(dut):
    """Verify CHIP_ID, R/W config registers, and burst register auto-increment."""
    await reset_dut(dut)
    chip_id = await spi_read(dut, REG_CHIP_ID, 1)
    assert chip_id == [0xA5], f"Expected CHIP_ID 0xA5, got {chip_id}"

    # Write & read back crossbar registers
    expected_xbar = [0x03, 0x10, 0x32, 0x54, 0x76]
    await spi_write(dut, REG_XBAR_OD_MASK, expected_xbar)
    got_xbar = await spi_read(dut, REG_XBAR_OD_MASK, 5)
    assert got_xbar == expected_xbar, f"Crossbar mismatch: {got_xbar} != {expected_xbar}"

    # Write & read back Lane 0 divider registers (50 MHz 115200 baud)
    await spi_write(dut, LANE_BASE[0] + OFF_DIV_INT_LO, [54, 0, 65])
    got_div = await spi_read(dut, LANE_BASE[0] + OFF_DIV_INT_LO, 3)
    assert got_div == [54, 0, 65], f"Divider mismatch: {got_div}"

    # Verify version field in IRQ_STATUS[7:6] == 2'b01
    irq_stat = (await spi_read(dut, REG_IRQ_STATUS, 1))[0]
    assert (irq_stat >> 6) == 0b01


@cocotb.test()
async def test_uart_115200_loopback(dut):
    """Full-duplex 115200 baud UART: Lane 0 TX -> internal loopback -> Lane 1 RX."""
    await reset_dut(dut)
    prog = assemble_file(PROGRAMS_DIR / "uart_tx_rx.asm")
    payload = [0x55, 0xA3, 0x00, 0xFF, 0x42]

    await load_program(dut, prog, start_mask=0x03)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, payload)

    # Wait for all bytes to arrive in Lane 1 RX FIFO (5 bytes @ 115200 ~= 26k cycles)
    for _ in range(80):
        await ClockCycles(dut.clk, 600)
        lvl = (await spi_read(dut, LANE_BASE[1] + OFF_FIFO_LVL, 1))[0]
        if ((lvl >> 4) & 0xF) >= len(payload):
            break

    lvl = (await spi_read(dut, LANE_BASE[1] + OFF_FIFO_LVL, 1))[0]
    rx_cnt = (lvl >> 4) & 0xF
    assert rx_cnt == len(payload), f"Expected {len(payload)} UART RX bytes, got {rx_cnt}"

    # Burst read from Lane 1 RX FIFO (tests peek-then-pop burst reads!)
    got = await spi_read(dut, LANE_BASE[1] + OFF_RX_FIFO, len(payload))
    assert got == payload, f"UART loopback mismatch: {got} != {payload}"


@cocotb.test()
async def test_spi_mode0_controller(dut):
    """Full-duplex SPI Mode 0 controller against live cocotb slave on uio[3:0]."""
    await reset_dut(dut, uio_in=0x04)
    prog = assemble_file(PROGRAMS_DIR / "spi_controller.asm")
    tx_bytes = [0x9F, 0xA5, 0x3C]
    slave_tx = [0x5A, 0xC3, 0x7E]
    slave_rx: List[int] = []

    stop_slave = False

    async def spi_slave_model():
        prev_sclk = 0
        prev_cs_n = 1
        idx = 0
        bit_idx = 0
        shreg = 0
        while not stop_slave:
            await ClockCycles(dut.clk, 1)
            oe = int(dut.uio_oe.value)
            out = int(dut.uio_out.value)
            sclk = (out & 1) if (oe & 1) else 0
            mosi = ((out >> 1) & 1) if (oe & 2) else 0
            cs_n = ((out >> 2) & 1) if (oe & 4) else 1

            if prev_cs_n == 1 and cs_n == 0:
                bit_idx = 0
                shreg = 0
                miso = (slave_tx[idx] >> 7) & 1
                dut.uio_in.value = (miso << 3)
            elif cs_n == 0:
                if prev_sclk == 0 and sclk == 1:
                    shreg = ((shreg << 1) | mosi) & 0xFF
                elif prev_sclk == 1 and sclk == 0:
                    bit_idx += 1
                    if bit_idx < 8:
                        miso = (slave_tx[idx] >> (7 - bit_idx)) & 1
                        dut.uio_in.value = (miso << 3)
            elif prev_cs_n == 0 and cs_n == 1:
                slave_rx.append(shreg)
                idx = min(idx + 1, len(slave_tx) - 1)
                dut.uio_in.value = 0x00

            prev_sclk = sclk
            prev_cs_n = cs_n

    slave_task = cocotb.start_soon(spi_slave_model())
    await load_program(dut, prog, start_mask=0x01)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, tx_bytes)

    for _ in range(40):
        await ClockCycles(dut.clk, 100)
        if len(slave_rx) >= len(tx_bytes):
            break
    await ClockCycles(dut.clk, 100)
    stop_slave = True
    await slave_task

    assert slave_rx == tx_bytes, f"SPI slave received {slave_rx}, expected {tx_bytes}"
    got = await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, len(slave_tx))
    assert got == slave_tx, f"SPI master MISO got {got}, expected {slave_tx}"
    assert ((int(dut.uo_out.value) >> 2) & 1) == 1, "Expected Lane 0 IRQ high"


@cocotb.test()
async def test_i2c_400khz_controller(dut):
    """Open-drain 400 kHz I2C controller: W + ACK + rSTART + R + NACK + STOP."""
    await reset_dut(dut, uio_in=0xFF)
    prog = assemble_file(PROGRAMS_DIR / "i2c_controller.asm")
    addr_w = 0xA0
    data_w = 0x5A
    addr_r = 0xA1
    slave_read_byte = 0xC7

    rx_bytes: List[int] = []
    events: List[str] = []
    stop_slave = False

    async def i2c_target_model():
        prev_scl = 1
        prev_sda = 1
        phase = "IDLE"
        bit_cnt = 0
        shreg = 0
        pull_low = False

        while not stop_slave:
            await ClockCycles(dut.clk, 1)
            oe = int(dut.uio_oe.value)
            out = int(dut.uio_out.value)
            # Open-drain bus resolution (pull-up = 1)
            scl = 0 if ((oe & 0x01) and not (out & 0x01)) else 1
            sda_m = 0 if ((oe & 0x02) and not (out & 0x02)) else 1
            sda = 0 if (sda_m == 0 or pull_low) else 1

            # Feed resolved open-drain bus back into DUT uio_in
            dut.uio_in.value = 0xFC | (sda << 1) | scl

            if prev_scl == 1 and scl == 1:
                if prev_sda == 1 and sda == 0:
                    events.append("START")
                    phase = "RX_BYTE"
                    bit_cnt = 0
                    shreg = 0
                    pull_low = False
                elif prev_sda == 0 and sda == 1:
                    events.append("STOP")
                    phase = "IDLE"
                    pull_low = False

            if phase == "RX_BYTE":
                if prev_scl == 0 and scl == 1:
                    shreg = ((shreg << 1) | sda) & 0xFF
                    bit_cnt += 1
                elif prev_scl == 1 and scl == 0 and bit_cnt == 8:
                    rx_bytes.append(shreg)
                    phase = "TX_ACK"
                    pull_low = True
            elif phase == "TX_ACK":
                if prev_scl == 1 and scl == 0:
                    if len(rx_bytes) == 3:
                        phase = "TX_BYTE"
                        bit_cnt = 0
                        pull_low = (((slave_read_byte >> 7) & 1) == 0)
                    else:
                        phase = "RX_BYTE"
                        bit_cnt = 0
                        shreg = 0
                        pull_low = False
            elif phase == "TX_BYTE":
                if prev_scl == 1 and scl == 0:
                    bit_cnt += 1
                    if bit_cnt < 8:
                        pull_low = (((slave_read_byte >> (7 - bit_cnt)) & 1) == 0)
                    else:
                        pull_low = False
                        phase = "RX_ACK"
            elif phase == "RX_ACK":
                if prev_scl == 0 and scl == 1:
                    events.append("NACK" if sda == 1 else "ACK")
                    phase = "IDLE"

            prev_scl = scl
            prev_sda = sda

    slave_task = cocotb.start_soon(i2c_target_model())
    await load_program(dut, prog, start_mask=0x01)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, [addr_w, data_w, addr_r, 0xFF])

    for _ in range(80):
        await ClockCycles(dut.clk, 200)
        if ((int(dut.uo_out.value) >> 2) & 1) == 1:
            break
    await ClockCycles(dut.clk, 200)
    stop_slave = True
    await slave_task

    assert events == ["START", "START", "NACK", "STOP"], f"I2C events: {events}"
    assert rx_bytes == [addr_w, data_w, addr_r], f"I2C target got: {rx_bytes}"
    got = await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 8)
    assert got == [addr_w, 0x00, data_w, 0x00, addr_r, 0x00, slave_read_byte, 0x01], (
        f"I2C RX FIFO got: {got}"
    )


@cocotb.test()
async def test_ws2812_pulse_timing(dut):
    """Stretch protocol: cycle-exact WS2812B 800 kHz timing (zero RTL changes)."""
    await reset_dut(dut, uio_in=0x00)
    prog = assemble_file(PROGRAMS_DIR / "ws2812.asm")
    grb_bytes = [0xA5, 0x00, 0xFF]

    high_widths: List[int] = []
    periods: List[int] = []
    stop_mon = False

    async def ws_monitor():
        cycle = 0
        prev_din = 0
        high_start = 0
        while not stop_mon:
            await ClockCycles(dut.clk, 1)
            cycle += 1
            oe = int(dut.uio_oe.value)
            out = int(dut.uio_out.value)
            din = (out & 1) if (oe & 1) else 0
            if prev_din == 0 and din == 1:
                if high_widths:
                    periods.append(cycle - high_start)
                high_start = cycle
            elif prev_din == 1 and din == 0:
                high_widths.append(cycle - high_start)
            prev_din = din

    mon_task = cocotb.start_soon(ws_monitor())
    await load_program(dut, prog, start_mask=0x01)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, grb_bytes)

    for _ in range(40):
        await ClockCycles(dut.clk, 100)
        if len(high_widths) >= 24:
            break
    await ClockCycles(dut.clk, 100)
    stop_mon = True
    await mon_task

    expected_bits = [(b >> i) & 1 for b in grb_bytes for i in range(7, -1, -1)]
    expected_high = [40 if bit else 20 for bit in expected_bits]
    assert high_widths == expected_high, f"WS2812 pulse widths mismatch: {high_widths}"
    for byte_idx in range(len(grb_bytes)):
        base = byte_idx * 8
        for k in range(7):
            assert periods[base + k] == 62, f"WS2812 period mismatch at bit {base + k}: {periods[base + k]}"


@cocotb.test()
async def test_can_frame_hw_crc15(dut):
    """Stretch protocol: 1.000 Mbit/s CAN frame with 1-cycle HW CRC-15/CAN."""
    await reset_dut(dut, uio_in=0xFF)
    prog = assemble_file(PROGRAMS_DIR / "can_frame.asm")
    payload = [0x12, 0x34, 0x56]

    expected_crc = crc_init_value(2)
    for b in payload:
        expected_crc = crc_step_byte(expected_crc, b, 2)

    captured_bits: List[int] = []
    stop_rx = False

    async def can_receiver():
        bit_cycles = 50
        cycle = 0
        started = False
        sof_cycle = 0
        next_sample = 0
        ack_driven = False

        while not stop_rx:
            await ClockCycles(dut.clk, 1)
            cycle += 1
            oe = int(dut.uio_oe.value)
            out = int(dut.uio_out.value)
            master_dom = (oe & 1) and not (out & 1)
            bus = 0 if (master_dom or ack_driven) else 1
            dut.uio_in.value = 0xFE | bus

            if not started:
                if bus == 0:
                    started = True
                    sof_cycle = cycle
                    next_sample = sof_cycle + bit_cycles // 2
                continue

            bit_num = (cycle - sof_cycle) // bit_cycles
            if bit_num == 41:
                ack_driven = True
            elif ack_driven and bit_num >= 42:
                ack_driven = False

            if cycle == next_sample and len(captured_bits) < 43:
                captured_bits.append(bus)
                next_sample += bit_cycles

    rx_task = cocotb.start_soon(can_receiver())
    await load_program(dut, prog, start_mask=0x01)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, payload)

    for _ in range(50):
        await ClockCycles(dut.clk, 100)
        if ((int(dut.uo_out.value) >> 2) & 1) == 1:
            break
    await ClockCycles(dut.clk, 100)
    stop_rx = True
    await rx_task

    assert len(captured_bits) == 43, f"Expected 43 CAN bits, got {len(captured_bits)}"
    assert captured_bits[0] == 0, "CAN SOF must be dominant 0"
    data_bits = captured_bits[1:25]
    crc_bits = captured_bits[25:40]
    rx_payload = [sum(data_bits[i * 8 + j] << (7 - j) for j in range(8)) for i in range(3)]
    rx_crc = sum(crc_bits[j] << (14 - j) for j in range(15))
    assert rx_payload == payload, f"CAN payload mismatch: {rx_payload} != {payload}"
    assert rx_crc == expected_crc, f"CAN CRC-15 mismatch: 0x{rx_crc:04X} != 0x{expected_crc:04X}"
    assert captured_bits[40] == 1 and captured_bits[41] == 0 and captured_bits[42] == 1
    got = await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 3)
    assert got == [expected_crc & 0xFF, (expected_crc >> 8) & 0xFF, 0x00]
