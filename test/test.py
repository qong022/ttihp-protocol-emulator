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
    clock = Clock(dut.clk, 16667, unit="ps")  # ~60 MHz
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

    # Write & read back Lane 0 divider registers
    await spi_write(dut, LANE_BASE[0] + OFF_DIV_INT_LO, [65, 0, 27])
    got_div = await spi_read(dut, LANE_BASE[0] + OFF_DIV_INT_LO, 3)
    assert got_div == [65, 0, 27], f"Divider mismatch: {got_div}"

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
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, [addr_w, data_w, addr_r])

    for _ in range(80):
        await ClockCycles(dut.clk, 200)
        if ((int(dut.uo_out.value) >> 2) & 1) == 1:
            break
    await ClockCycles(dut.clk, 200)
    stop_slave = True
    await slave_task

    assert events == ["START", "START", "NACK", "STOP"], f"I2C events: {events}"
    assert rx_bytes == [addr_w, data_w, addr_r], f"I2C target got: {rx_bytes}"
    got = await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 4)
    assert got == [0x00, 0x00, 0x00, slave_read_byte], f"I2C RX FIFO got: {got}"
