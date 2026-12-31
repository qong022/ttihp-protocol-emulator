# SPDX-FileCopyrightText: © 2026 Sajit Gazula
# SPDX-License-Identifier: Apache-2.0
"""Cocotb verification suite for tt_um_sajitgazula_protocol_emu (Master Peak v2).

Strictly top-level pin & SPI-loader driven (zero internal hierarchical probes),
so every single test runs identically on BOTH Icarus Verilog RTL simulation AND
the extracted IHP 130nm `sg13cmos5l` gate-level netlist (`gl_test`).

Tests included (16 total):
  1.  SPI loader CHIP_ID (0xA5), v2 version (2'b10), SYS_TIMER, config burst R/W
  2.  Full-duplex UART 115200 baud loopback (L0 TX -> L1 RX)
  3.  Back-to-back UART 12-byte streaming torture test (exceeds 8B FIFO)
  4.  SPI Mode 0 Controller (4.0 MHz full-duplex)
  5.  I2C 400 kHz Controller with live SCL clock stretching (START/W/ACK/rSTART/R/NACK/STOP)
  6.  I2C NACK recovery torture test
  7.  WS2812B 800 kHz cycle-exact pulse timing (24/48 cyc @ 60 MHz)
  8.  CAN 1.000 Mbit/s TX with 1-cycle HW CRC-15/CAN + live open-drain ACK
  9.  SPI Mode 0 Target (Slave) responding to external master
  10. I2C Open-Drain Target (Slave) — Write (0xA0) and Read (0xA1)
  11. Low-Speed USB 1.500 Mbit/s DATA0 TX (HW NRZI + bit-stuff + CRC-16/USB + EOP)
  12. IEEE 802.3 10BASE-T Ethernet 10.000 Mbit/s differential Manchester TX
  13. 1-Wire (DS18B20) open-drain reset/presence + W/R + HW CRC-8/MAXIM
  14. Cycle-exact Bus Analyzer (60 MHz TS edge timestamping + delta)
  15. Dual-lane simultaneous heterogeneous run (CAN 1M + 10BASE-T 10M concurrently)
  16. Constrained-random 5,120-cycle lockstep fuzzer (RTL/GLS == sw/sim.py bit-for-bit!)
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sw.asm import AssembledProgram, assemble, assemble_file  # noqa: E402
from sw.fuzz_lockstep import FUZZ_CYCLES_DEFAULT, build_fuzz_program, fuzz_uio_stimulus  # noqa: E402
from sw.sim import ProtocolSim, crc_init_value, crc_step_byte  # noqa: E402

PROGRAMS_DIR = REPO_ROOT / "programs"

# Register addresses (match docs/isa.md section 5)
REG_GLOBAL_CTRL = 0x00
REG_FIFO_STATUS = 0x01
REG_IRQ_STATUS = 0x02
REG_CHIP_ID = 0x03
REG_XBAR_OD_MASK = 0x04
REG_SYS_TIMER_LO = 0x09
REG_SYS_TIMER_HI = 0x0A
REG_CMD_STROBE = 0x0B
REG_CONFIG_ERR = 0x0C
REG_PIN_OWNER_LO = 0x0D
REG_PIN_OWNER_HI = 0x0E
REG_L0_IMEM_ADDR_HI = 0x30
REG_L1_IMEM_ADDR_HI = 0x31
REG_L0_CFG2 = 0x34
REG_L1_CFG2 = 0x35
REG_L0_LCT_PTR = 0x36
REG_L0_LCT_DATA = 0x37
REG_MAGIC0 = 0x38
REG_L1_LCT_PTR = 0x3C
REG_L1_LCT_DATA = 0x3D
REG_REFLEX_CFG0 = 0x4C
REG_REFLEX_CFG1 = 0x4D
REG_TAPE_CTRL = 0x52
REG_TAPE_PTR_LO = 0x53
REG_TAPE_PTR_HI = 0x54
REG_TAPE_DATA_LO = 0x55
REG_TAPE_DATA_HI = 0x56
REG_TAPE_DIV = 0x57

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
OFF_CRC_LO = 0xA
OFF_CRC_HI = 0xB
OFF_PC = 0xC
OFF_REG_X = 0xD
OFF_REG_Y = 0xE
OFF_FIFO_LVL = 0xF

SPI_HALF_CYCLES = 5  # 6 MHz SPI @ 60 MHz clk


def _set_spi_pins(dut, cs_n: int, sclk: int, mosi: int, ext_in: int = 0) -> None:
    dut.ui_in.value = ((ext_in & 0x1F) << 3) | ((mosi & 1) << 2) | ((sclk & 1) << 1) | (cs_n & 1)


async def reset_dut(dut, uio_in: int = 0xFF, ext_in: int = 0) -> None:
    clock = Clock(dut.clk, 16666, unit="ps")  # ~60 MHz (even ps period for cocotb)
    cocotb.start_soon(clock.start())
    dut.ena.value = 1
    dut.uio_in.value = uio_in
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0, ext_in=ext_in)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 12)
    dut.rst_n.value = 1
    # Hold CS_n high >= 16 clocks (>= 8 after 2-FF rst_sync_n) so host_ready asserts cleanly
    await ClockCycles(dut.clk, 16)


async def spi_transfer_byte(dut, tx_byte: int, ext_in: int = 0) -> int:
    rx_byte = 0
    for bit_idx in range(7, -1, -1):
        mosi = (tx_byte >> bit_idx) & 1
        _set_spi_pins(dut, cs_n=0, sclk=0, mosi=mosi, ext_in=ext_in)
        await ClockCycles(dut.clk, SPI_HALF_CYCLES)
        miso = int(dut.uo_out.value) & 1
        rx_byte = (rx_byte << 1) | miso
        _set_spi_pins(dut, cs_n=0, sclk=1, mosi=mosi, ext_in=ext_in)
        await ClockCycles(dut.clk, SPI_HALF_CYCLES)
    _set_spi_pins(dut, cs_n=0, sclk=0, mosi=0, ext_in=ext_in)
    return rx_byte


async def spi_write(dut, addr: int, data: List[int], ext_in: int = 0) -> None:
    _set_spi_pins(dut, cs_n=0, sclk=0, mosi=0, ext_in=ext_in)
    await ClockCycles(dut.clk, 4)
    await spi_transfer_byte(dut, 0x80 | (addr & 0x7F), ext_in=ext_in)
    for b in data:
        await spi_transfer_byte(dut, b & 0xFF, ext_in=ext_in)
    await ClockCycles(dut.clk, 4)
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0, ext_in=ext_in)
    await ClockCycles(dut.clk, 4)


async def spi_read(dut, addr: int, count: int = 1, ext_in: int = 0) -> List[int]:
    _set_spi_pins(dut, cs_n=0, sclk=0, mosi=0, ext_in=ext_in)
    await ClockCycles(dut.clk, 4)
    await spi_transfer_byte(dut, addr & 0x7F, ext_in=ext_in)
    out = [await spi_transfer_byte(dut, 0x00, ext_in=ext_in) for _ in range(count)]
    await ClockCycles(dut.clk, 4)
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0, ext_in=ext_in)
    await ClockCycles(dut.clk, 4)
    return out


async def load_program(
    dut, prog: AssembledProgram, start_mask: int = 0x03, ext_in: int = 0
) -> None:
    await spi_write(dut, REG_GLOBAL_CTRL, [0x00], ext_in=ext_in)
    await spi_write(dut, REG_CONFIG_ERR, [0xFF], ext_in=ext_in)
    await spi_write(dut, REG_XBAR_OD_MASK, [prog.od_mask] + prog.xbar_sel_bytes(), ext_in=ext_in)
    await spi_write(
        dut,
        REG_PIN_OWNER_LO,
        [prog.pin_owner & 0xFF, (prog.pin_owner >> 8) & 0xFF],
        ext_in=ext_in,
    )
    await spi_write(dut, REG_REFLEX_CFG0, [prog.reflex_cfg0, prog.reflex_cfg1], ext_in=ext_in)
    for idx in (0, 1):
        base = LANE_BASE[idx]
        lane = prog.lanes[idx]
        await spi_write(dut, REG_L0_IMEM_ADDR_HI if idx == 0 else REG_L1_IMEM_ADDR_HI, [0x00], ext_in=ext_in)
        await spi_write(
            dut,
            base + OFF_CFG,
            [
                lane.cfg_byte,
                lane.in_sel_byte,
                lane.div_int & 0xFF,
                (lane.div_int >> 8) & 0xFF,
                lane.div_frac & 0xFF,
                0x00,
            ],
            ext_in=ext_in,
        )
        await spi_write(dut, REG_L0_CFG2 if idx == 0 else REG_L1_CFG2, [lane.cfg2_byte], ext_in=ext_in)
        if lane.words:
            payload: List[int] = []
            for w in lane.words:
                payload.append(w & 0xFF)
                payload.append((w >> 8) & 0xFF)
            await spi_write(dut, base + OFF_IMEM_DATA_LO, payload, ext_in=ext_in)
        # CMD_STROBE: L0 = soft_rst|irq_clr|fifo_clr (0x15), L1 = 0x2A
        await spi_write(dut, REG_CMD_STROBE, [0x15 if idx == 0 else 0x2A], ext_in=ext_in)
    await spi_write(dut, REG_GLOBAL_CTRL, [start_mask & 0x03], ext_in=ext_in)


# ---------------------------------------------------------------------------
# 1. Host loader, CHIP_ID (0xA6), MAGIC ("PE3\0"), v3 version, SYS_TIMER, Tape SRAM
# ---------------------------------------------------------------------------
@cocotb.test()
async def test_spi_loader_chip_id_and_regs(dut):
    await reset_dut(dut)
    assert await spi_read(dut, REG_CHIP_ID, 1) == [0xA6]
    assert await spi_read(dut, REG_MAGIC0, 4) == [0x50, 0x45, 0x33, 0x00]

    expected_xbar = [0x03, 0x10, 0x32, 0x54, 0x76]
    await spi_write(dut, REG_XBAR_OD_MASK, expected_xbar)
    assert await spi_read(dut, REG_XBAR_OD_MASK, 5) == expected_xbar

    await spi_write(dut, LANE_BASE[0] + OFF_DIV_INT_LO, [65, 0, 27])
    assert await spi_read(dut, LANE_BASE[0] + OFF_DIV_INT_LO, 3) == [65, 0, 27]

    # v3 architecture ID == 2'b11 and host_ready == 1 in IRQ_STATUS[7:5]
    irq_stat = (await spi_read(dut, REG_IRQ_STATUS, 1))[0]
    assert (irq_stat >> 6) == 0b11
    assert ((irq_stat >> 5) & 1) == 1

    # Shared 16-bit SYS_TIMER advances monotonically
    t0 = (await spi_read(dut, REG_SYS_TIMER_LO, 1))[0] | (
        (await spi_read(dut, REG_SYS_TIMER_HI, 1))[0] << 8
    )
    await ClockCycles(dut.clk, 100)
    t1 = (await spi_read(dut, REG_SYS_TIMER_LO, 1))[0] | (
        (await spi_read(dut, REG_SYS_TIMER_HI, 1))[0] << 8
    )
    assert ((t1 - t0) & 0xFFFF) >= 100

    # Smoke-test 256x16 foundry Tape SRAM (u_sram_tape) write + readback!
    await spi_write(dut, REG_TAPE_CTRL, [0x00])  # HOST_RW
    await spi_write(dut, REG_TAPE_PTR_LO, [0x00, 0x00])
    await spi_write(dut, REG_TAPE_DATA_LO, [0x34, 0x12, 0xCD, 0xAB])
    await spi_write(dut, REG_TAPE_PTR_LO, [0x00, 0x00])
    await ClockCycles(dut.clk, 6)
    rb = await spi_read(dut, REG_TAPE_DATA_LO, 4)
    assert rb == [0x34, 0x12, 0xCD, 0xAB], f"Tape SRAM readback mismatch: {rb}"

    # Verify IMEM write-while-running triggers CONFIG_ERR[0]
    # Preload JMP 0 (0x7000) into L0[0] so Lane 0 never fetches uninitialized
    # 16'hXXXX words from the behavioral SRAM model during gate-level simulation.
    await spi_write(dut, REG_L0_IMEM_ADDR_HI, [0x00])
    await spi_write(dut, LANE_BASE[0] + OFF_IMEM_ADDR, [0x00])
    await spi_write(dut, LANE_BASE[0] + OFF_IMEM_DATA_LO, [0x00, 0x70])
    await spi_write(dut, REG_CMD_STROBE, [0x15])
    await spi_write(dut, REG_CONFIG_ERR, [0xFF])
    await spi_write(dut, REG_GLOBAL_CTRL, [0x01])
    await spi_write(dut, LANE_BASE[0] + OFF_IMEM_DATA_LO, [0x00, 0x00])
    err = (await spi_read(dut, REG_CONFIG_ERR, 1))[0]
    assert (err & 0x01) == 1, f"Expected CONFIG_ERR[0]=1 on IMEM wr while running, got 0x{err:02X}"
    await spi_write(dut, REG_GLOBAL_CTRL, [0x00])
    await spi_write(dut, REG_CONFIG_ERR, [0xFF])
    assert (await spi_read(dut, REG_CONFIG_ERR, 1))[0] == 0x00


# ---------------------------------------------------------------------------
# 2-3. UART 115200 loopback + 12-byte back-to-back streaming torture test
# ---------------------------------------------------------------------------
@cocotb.test()
async def test_uart_115200_loopback(dut):
    await reset_dut(dut)
    prog = assemble_file(PROGRAMS_DIR / "uart_tx_rx.asm")
    payload = [0x55, 0xA3, 0x00, 0xFF, 0x42]
    await load_program(dut, prog, start_mask=0x03)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, payload)

    for _ in range(80):
        await ClockCycles(dut.clk, 600)
        lvl = (await spi_read(dut, LANE_BASE[1] + OFF_FIFO_LVL, 1))[0]
        if ((lvl >> 4) & 0xF) >= len(payload):
            break
    got = await spi_read(dut, LANE_BASE[1] + OFF_RX_FIFO, len(payload))
    assert got == payload


@cocotb.test()
async def test_uart_back_to_back_12_bytes(dut):
    await reset_dut(dut)
    prog = assemble_file(PROGRAMS_DIR / "uart_tx_rx.asm")
    payload = [0x00, 0xFF, 0x55, 0xAA, 0x01, 0x80, 0x7F, 0xFE, 0x12, 0x34, 0x56, 0x78]
    await load_program(dut, prog, start_mask=0x03)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, payload[:8])
    tx_idx = 8
    got: List[int] = []

    for _ in range(160):
        await ClockCycles(dut.clk, 500)
        if tx_idx < len(payload):
            l0_lvl = (await spi_read(dut, LANE_BASE[0] + OFF_FIFO_LVL, 1))[0]
            free = 8 - (l0_lvl & 0xF)
            if free > 0:
                chunk = payload[tx_idx : tx_idx + free]
                await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, chunk)
                tx_idx += len(chunk)
        l1_lvl = (await spi_read(dut, LANE_BASE[1] + OFF_FIFO_LVL, 1))[0]
        rx_cnt = (l1_lvl >> 4) & 0xF
        if rx_cnt > 0:
            got.extend(await spi_read(dut, LANE_BASE[1] + OFF_RX_FIFO, rx_cnt))
        if len(got) >= len(payload):
            break
    assert got == payload


# ---------------------------------------------------------------------------
# 4. SPI Mode 0 Controller
# ---------------------------------------------------------------------------
@cocotb.test()
async def test_spi_mode0_controller(dut):
    await reset_dut(dut, uio_in=0x04)
    prog = assemble_file(PROGRAMS_DIR / "spi_controller.asm")
    tx_bytes, slave_tx = [0x9F, 0xA5, 0x3C], [0x5A, 0xC3, 0x7E]
    slave_rx: List[int] = []
    stop_slave = False

    async def spi_slave_model():
        prev_sclk, prev_cs_n, idx, bit_idx, shreg = 0, 1, 0, 0, 0
        while not stop_slave:
            await ClockCycles(dut.clk, 1)
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            sclk = (out & 1) if (oe & 1) else 0
            mosi = ((out >> 1) & 1) if (oe & 2) else 0
            cs_n = ((out >> 2) & 1) if (oe & 4) else 1
            if prev_cs_n == 1 and cs_n == 0:
                bit_idx, shreg = 0, 0
                dut.uio_in.value = ((slave_tx[idx] >> 7) & 1) << 3
            elif cs_n == 0:
                if prev_sclk == 0 and sclk == 1:
                    shreg = ((shreg << 1) | mosi) & 0xFF
                elif prev_sclk == 1 and sclk == 0:
                    bit_idx += 1
                    if bit_idx < 8:
                        dut.uio_in.value = ((slave_tx[idx] >> (7 - bit_idx)) & 1) << 3
            elif prev_cs_n == 0 and cs_n == 1:
                slave_rx.append(shreg)
                idx = min(idx + 1, len(slave_tx) - 1)
                dut.uio_in.value = 0x00
            prev_sclk, prev_cs_n = sclk, cs_n

    t = cocotb.start_soon(spi_slave_model())
    await load_program(dut, prog, start_mask=0x01)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, tx_bytes)
    for _ in range(40):
        await ClockCycles(dut.clk, 100)
        if len(slave_rx) >= len(tx_bytes):
            break
    await ClockCycles(dut.clk, 100)
    stop_slave = True
    await t
    assert slave_rx == tx_bytes
    assert await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, len(slave_tx)) == slave_tx


# ---------------------------------------------------------------------------
# 5-6. I2C 400 kHz Controller (with SCL clock stretching & NACK recovery)
# ---------------------------------------------------------------------------
async def _run_i2c_ctrl(dut, stretch_cycles: int = 0, nack_data: bool = False):
    await reset_dut(dut, uio_in=0xFF)
    prog = assemble_file(PROGRAMS_DIR / "i2c_controller.asm")
    addr_w, data_w, addr_r, slave_read_byte = 0xA0, 0x5A, 0xA1, 0xC7
    rx_bytes: List[int] = []
    events: List[str] = []
    stop_slave = False
    did_stretch = False

    async def i2c_target():
        nonlocal did_stretch
        prev_scl, prev_sda, phase, bit_cnt, shreg = 1, 1, "IDLE", 0, 0
        pull_low = False
        stretch_rem = 0
        while not stop_slave:
            await ClockCycles(dut.clk, 1)
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            if stretch_rem > 0:
                stretch_rem -= 1
            scl_m = 0 if ((oe & 0x01) and not (out & 0x01)) else 1
            sda_m = 0 if ((oe & 0x02) and not (out & 0x02)) else 1
            scl = 0 if (scl_m == 0 or stretch_rem > 0) else 1
            sda = 0 if (sda_m == 0 or pull_low) else 1
            dut.uio_in.value = 0xFC | (sda << 1) | scl

            if prev_scl == 1 and scl == 1:
                if prev_sda == 1 and sda == 0:
                    events.append("START")
                    phase, bit_cnt, shreg, pull_low = "RX_BYTE", 0, 0, False
                elif prev_sda == 0 and sda == 1:
                    events.append("STOP")
                    phase, pull_low = "IDLE", False

            if phase == "RX_BYTE":
                if prev_scl == 0 and scl == 1:
                    shreg = ((shreg << 1) | sda) & 0xFF
                    bit_cnt += 1
                elif prev_scl == 1 and scl == 0 and bit_cnt == 8:
                    rx_bytes.append(shreg)
                    phase = "TX_ACK"
                    if stretch_cycles > 0 and len(rx_bytes) == 2 and not did_stretch:
                        stretch_rem = stretch_cycles
                        did_stretch = True
                    pull_low = not (nack_data and len(rx_bytes) == 2)
            elif phase == "TX_ACK":
                if prev_scl == 1 and scl == 0:
                    if len(rx_bytes) == 3:
                        phase, bit_cnt = "TX_BYTE", 0
                        pull_low = (((slave_read_byte >> 7) & 1) == 0)
                    else:
                        phase, bit_cnt, shreg, pull_low = "RX_BYTE", 0, 0, False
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
            prev_scl, prev_sda = scl, sda

    t = cocotb.start_soon(i2c_target())
    await load_program(dut, prog, start_mask=0x01)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, [addr_w, data_w, addr_r, 0xFF])
    for _ in range(90):
        await ClockCycles(dut.clk, 200)
        if ((int(dut.uo_out.value) >> 2) & 1) == 1:
            break
    await ClockCycles(dut.clk, 200)
    stop_slave = True
    await t
    got = await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 8)
    return events, rx_bytes, got, did_stretch


@cocotb.test()
async def test_i2c_400khz_controller(dut):
    events, rx_bytes, got, _ = await _run_i2c_ctrl(dut)
    assert events == ["START", "START", "NACK", "STOP"]
    assert rx_bytes == [0xA0, 0x5A, 0xA1]
    assert got == [0xA0, 0x00, 0x5A, 0x00, 0xA1, 0x00, 0xC7, 0x01]


@cocotb.test()
async def test_i2c_nack_and_clock_stretch(dut):
    events, rx_bytes, got, did_stretch = await _run_i2c_ctrl(dut, stretch_cycles=180, nack_data=True)
    assert did_stretch is True
    assert events == ["START", "START", "NACK", "STOP"]
    assert rx_bytes == [0xA0, 0x5A, 0xA1]
    assert got == [0xA0, 0x00, 0x5A, 0x01, 0xA1, 0x00, 0xC7, 0x01]


# ---------------------------------------------------------------------------
# 7-8. WS2812B & CAN CRC-15
# ---------------------------------------------------------------------------
@cocotb.test()
async def test_ws2812_pulse_timing(dut):
    await reset_dut(dut, uio_in=0x00)
    prog = assemble_file(PROGRAMS_DIR / "ws2812.asm")
    grb_bytes = [0xA5, 0x00, 0xFF]
    high_widths: List[int] = []
    periods: List[int] = []
    stop_mon = False

    async def ws_mon():
        cycle, prev_din, high_start = 0, 0, 0
        while not stop_mon:
            await ClockCycles(dut.clk, 1)
            cycle += 1
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            din = (out & 1) if (oe & 1) else 0
            if prev_din == 0 and din == 1:
                if high_widths:
                    periods.append(cycle - high_start)
                high_start = cycle
            elif prev_din == 1 and din == 0:
                high_widths.append(cycle - high_start)
            prev_din = din

    t = cocotb.start_soon(ws_mon())
    await load_program(dut, prog, start_mask=0x01)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, grb_bytes)
    for _ in range(40):
        await ClockCycles(dut.clk, 100)
        if len(high_widths) >= 24:
            break
    await ClockCycles(dut.clk, 100)
    stop_mon = True
    await t
    expected_bits = [(b >> i) & 1 for b in grb_bytes for i in range(7, -1, -1)]
    assert high_widths == [48 if bit else 24 for bit in expected_bits]
    for byte_idx in range(len(grb_bytes)):
        for k in range(7):
            assert periods[byte_idx * 8 + k] == 75


@cocotb.test()
async def test_can_frame_hw_crc15(dut):
    await reset_dut(dut, uio_in=0xFF)
    prog = assemble_file(PROGRAMS_DIR / "can_frame.asm")
    payload = [0x12, 0x34, 0x56]
    exp_crc = crc_init_value(2)
    for b in payload:
        exp_crc = crc_step_byte(exp_crc, b, 2)
    captured: List[int] = []
    stop_rx = False

    async def can_rx():
        cycle, started, sof, nxt, ack = 0, False, 0, 0, False
        while not stop_rx:
            await ClockCycles(dut.clk, 1)
            cycle += 1
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            bus = 0 if (((oe & 1) and not (out & 1)) or ack) else 1
            dut.uio_in.value = 0xFE | bus
            if not started:
                if bus == 0:
                    started, sof, nxt = True, cycle, cycle + 30
                continue
            bit_num = (cycle - sof) // 60
            ack = bit_num == 41
            if cycle == nxt and len(captured) < 43:
                captured.append(bus)
                nxt += 60

    t = cocotb.start_soon(can_rx())
    await load_program(dut, prog, start_mask=0x01)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, payload)
    for _ in range(50):
        await ClockCycles(dut.clk, 100)
        if ((int(dut.uo_out.value) >> 2) & 1) == 1:
            break
    await ClockCycles(dut.clk, 100)
    stop_rx = True
    await t
    rx_p = [sum(captured[1 + i * 8 + j] << (7 - j) for j in range(8)) for i in range(3)]
    rx_c = sum(captured[25 + j] << (14 - j) for j in range(15))
    assert captured[0] == 0 and rx_p == payload and rx_c == exp_crc and captured[40:] == [1, 0, 1]
    assert await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 3) == [exp_crc & 0xFF, exp_crc >> 8, 0x00]


# ---------------------------------------------------------------------------
# 9-14. Six new v2 firmware-only protocols
# ---------------------------------------------------------------------------
@cocotb.test()
async def test_spi_target(dut):
    await reset_dut(dut, uio_in=0x00, ext_in=0x04)  # CS_N (ui_in[5]) = 1
    prog = assemble_file(PROGRAMS_DIR / "spi_target.asm")
    master_tx, slave_tx = 0xA6, 0x5D
    await load_program(dut, prog, start_mask=0x01, ext_in=0x04)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, [slave_tx], ext_in=0x04)
    await ClockCycles(dut.clk, 20)

    # Assert CS_N low (ui_in[5]=0)
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0, ext_in=0x00)
    await ClockCycles(dut.clk, 12)
    master_rx = 0
    for i in range(7, -1, -1):
        mosi = (master_tx >> i) & 1
        dut.uio_in.value = mosi << 1
        await ClockCycles(dut.clk, 12)
        assert (int(dut.uio_oe.value) & 0x08) != 0
        master_rx = (master_rx << 1) | ((int(dut.uio_out.value) >> 3) & 1)
        dut.uio_in.value = (mosi << 1) | 0x01
        await ClockCycles(dut.clk, 12)
    dut.uio_in.value = 0x00
    await ClockCycles(dut.clk, 10)
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0, ext_in=0x04)
    await ClockCycles(dut.clk, 20)

    assert master_rx == slave_tx
    assert await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 1, ext_in=0x04) == [master_tx]


@cocotb.test()
async def test_i2c_target_write(dut):
    prog = assemble_file(PROGRAMS_DIR / "i2c_target.asm")

    def set_bus(scl: int, sda: int) -> None:
        oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
        t_low = (oe & 2) and not (out & 2)
        res_sda = 0 if (sda == 0 or t_low) else 1
        dut.uio_in.value = 0xFC | (res_sda << 1) | scl

    async def hold_bus(scl: int, sda: int, cycles: int) -> int:
        last_sda = 1
        for _ in range(cycles):
            set_bus(scl, sda)
            await ClockCycles(dut.clk, 1)
            last_sda = (int(dut.uio_in.value) >> 1) & 1
        return last_sda

    # WRITE transaction: 0xA0, 0x3C
    await reset_dut(dut, uio_in=0xFF)
    await load_program(dut, prog, start_mask=0x01)
    await hold_bus(1, 1, 20)
    await hold_bus(1, 0, 15)  # START
    await hold_bus(0, 0, 15)
    acks = []
    for byte in (0xA0, 0x3C):
        for i in range(7, -1, -1):
            b = (byte >> i) & 1
            await hold_bus(0, b, 15)
            await hold_bus(1, b, 15)
        await hold_bus(0, 1, 15)
        acks.append(await hold_bus(1, 1, 15))
        await hold_bus(0, 1, 15)
    await hold_bus(0, 0, 15)
    await hold_bus(1, 0, 15)
    await hold_bus(1, 1, 25)  # STOP
    assert acks == [0, 0]
    assert await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 2) == [0xA0, 0x3C]


@cocotb.test()
async def test_i2c_target_read(dut):
    prog = assemble_file(PROGRAMS_DIR / "i2c_target.asm")

    def set_bus(scl: int, sda: int) -> None:
        oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
        t_low = (oe & 2) and not (out & 2)
        res_sda = 0 if (sda == 0 or t_low) else 1
        dut.uio_in.value = 0xFC | (res_sda << 1) | scl

    async def hold_bus(scl: int, sda: int, cycles: int) -> int:
        last_sda = 1
        for _ in range(cycles):
            set_bus(scl, sda)
            await ClockCycles(dut.clk, 1)
            last_sda = (int(dut.uio_in.value) >> 1) & 1
        return last_sda

    # READ transaction: 0xA1 -> slave sends 0xE5
    await reset_dut(dut, uio_in=0xFF)
    await load_program(dut, prog, start_mask=0x01)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, [0xE5])
    await hold_bus(1, 1, 20)
    await hold_bus(1, 0, 15)
    await hold_bus(0, 0, 15)
    for i in range(7, -1, -1):
        b = (0xA1 >> i) & 1
        await hold_bus(0, b, 15)
        await hold_bus(1, b, 15)
    await hold_bus(0, 1, 15)
    assert await hold_bus(1, 1, 15) == 0
    await hold_bus(0, 1, 15)
    rd_val = 0
    for _ in range(8):
        bit = await hold_bus(1, 1, 15)
        rd_val = (rd_val << 1) | bit
        await hold_bus(0, 1, 15)
    await hold_bus(1, 1, 15)  # Master NACK
    await hold_bus(0, 0, 15)
    await hold_bus(1, 0, 15)
    await hold_bus(1, 1, 25)  # STOP
    assert rd_val == 0xE5
    assert await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 2) == [0xA1, 0x01]


@cocotb.test()
async def test_usb_ls_tx_bitstuff_crc16(dut):
    await reset_dut(dut, uio_in=0x01)
    prog = assemble_file(PROGRAMS_DIR / "usb_ls_tx.asm")
    pkt = [0x80, 0xC3, 0xFF, 0x55]
    raw_crc = crc_init_value(5)
    for b in pkt[2:]:
        raw_crc = crc_step_byte(raw_crc, b, 5)
    exp_crc = (~raw_crc) & 0xFFFF
    expected = pkt + [exp_crc & 0xFF, (exp_crc >> 8) & 0xFF]

    syms: List[tuple] = []
    stop_mon = False

    async def usb_mon():
        cycle, started, nxt = 0, False, 0
        while not stop_mon:
            await ClockCycles(dut.clk, 1)
            cycle += 1
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            if (oe & 3) != 3:
                continue
            dm, dp = out & 1, (out >> 1) & 1
            if not started:
                if dm == 0 and dp == 1:
                    started, nxt = True, cycle + 20
                continue
            if cycle == nxt and len(syms) < 60:
                syms.append((dm, dp))
                nxt += 40

    t = cocotb.start_soon(usb_mon())
    await load_program(dut, prog, start_mask=0x01)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, pkt)
    for _ in range(50):
        await ClockCycles(dut.clk, 100)
        if ((int(dut.uo_out.value) >> 2) & 1) == 1:
            break
    await ClockCycles(dut.clk, 100)
    stop_mon = True
    await t

    se0 = next(i for i in range(len(syms) - 2) if syms[i] == (0, 0))
    assert syms[se0 : se0 + 3] == [(0, 0), (0, 0), (1, 0)]
    prev, ones, bits, stuffs = 1, 0, [], 0
    for dm, _ in syms[:se0]:
        b = 1 if dm == prev else 0
        prev = dm
        if ones == 6:
            assert b == 0
            stuffs += 1
            ones = 0
            continue
        bits.append(b)
        ones = ones + 1 if b else 0
    assert stuffs >= 1
    assert [sum(bits[i * 8 + j] << j for j in range(8)) for i in range(len(bits) // 8)] == expected
    assert await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 2) == [exp_crc & 0xFF, exp_crc >> 8]


@cocotb.test()
async def test_eth_10baset_tx(dut):
    await reset_dut(dut, uio_in=0x00)
    prog = assemble_file(PROGRAMS_DIR / "eth_10baset_tx.asm")
    frame = [0x55, 0xD5, 0xA3, 0x0F]
    halves: List[tuple] = []
    stop_mon = False

    async def eth_mon():
        cycle, started, nxt = 0, False, 0
        while not stop_mon:
            await ClockCycles(dut.clk, 1)
            cycle += 1
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            if (oe & 3) != 3:
                continue
            tp, tn = out & 1, (out >> 1) & 1
            if not started:
                if tp != tn:
                    started, nxt = True, cycle + 1
                continue
            if cycle == nxt and len(halves) < len(frame) * 16:
                halves.append((tp, tn))
                nxt += 3

    t = cocotb.start_soon(eth_mon())
    # Preload TX FIFO before enabling lane: 10 Mbit/s drains bytes in 48 clk cycles
    # (faster than 6 MHz SPI delivers a single byte at 80 clk cycles/byte)
    await load_program(dut, prog, start_mask=0x00)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, frame)
    await spi_write(dut, REG_GLOBAL_CTRL, [0x01])
    await ClockCycles(dut.clk, 400)
    stop_mon = True
    await t

    assert len(halves) == len(frame) * 16
    for tp, tn in halves:
        assert tp == (tn ^ 1)
    decoded = [
        sum(halves[(i * 8 + j) * 2 + 1][0] << j for j in range(8)) for i in range(len(frame))
    ]
    assert decoded == frame


@cocotb.test()
async def test_onewire_ds18b20(dut):
    await reset_dut(dut, uio_in=0xFF)
    prog = assemble_file(PROGRAMS_DIR / "onewire_ds18b20.asm")
    cmd_byte, dev_byte = 0xCC, 0xB8
    exp_crc = crc_step_byte(0x00, dev_byte, 3)
    wr_bits: List[int] = []
    stop_ow = False

    async def ow_slave():
        cycle, prev_dq, low_start, phase = 0, 1, 0, "WAIT_RST"
        low_until, sample_at, rd_idx = 0, 0, 0
        while not stop_ow:
            await ClockCycles(dut.clk, 1)
            cycle += 1
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            m_low = (oe & 1) and not (out & 1)
            s_low = cycle < low_until
            dq = 0 if (m_low or s_low) else 1
            dut.uio_in.value = 0xFE | dq

            if phase == "WAIT_RST":
                if prev_dq == 1 and dq == 0:
                    low_start = cycle
                elif prev_dq == 0 and dq == 1 and (cycle - low_start) >= 24_000:
                    phase, low_until, sample_at = "PRESENCE", cycle + 12_000, cycle + 28_000
            elif phase == "PRESENCE":
                if cycle >= sample_at:
                    phase, sample_at = "WR_BYTE", 0
            elif phase == "WR_BYTE":
                if prev_dq == 1 and dq == 0:
                    sample_at = cycle + 1_500
                elif sample_at and cycle == sample_at:
                    wr_bits.append(dq)
                    sample_at = 0
                    if len(wr_bits) == 8:
                        phase = "RD_BYTE"
            elif phase == "RD_BYTE":
                if prev_dq == 1 and dq == 0 and rd_idx < 8:
                    if ((dev_byte >> rd_idx) & 1) == 0:
                        low_until = cycle + 1_800
                    rd_idx += 1
            prev_dq = dq

    t = cocotb.start_soon(ow_slave())
    await load_program(dut, prog, start_mask=0x01)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, [cmd_byte])
    for _ in range(150):
        await ClockCycles(dut.clk, 1_000)
        if ((int(dut.uo_out.value) >> 2) & 1) == 1:
            break
    await ClockCycles(dut.clk, 500)
    stop_ow = True
    await t

    assert sum(b << i for i, b in enumerate(wr_bits)) == cmd_byte
    assert await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 3) == [0x00, dev_byte, exp_crc]


@cocotb.test()
async def test_bus_analyzer_ts(dut):
    await reset_dut(dut, uio_in=0x00, ext_in=0x00)
    prog = assemble_file(PROGRAMS_DIR / "bus_analyzer.asm")
    await load_program(dut, prog, start_mask=0x01, ext_in=0x00)
    await ClockCycles(dut.clk, 20)
    # Drive pulse: high for 123 cycles, period 260 cycles on EXT0 (ui_in[3])
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0, ext_in=0x01)
    await ClockCycles(dut.clk, 123)
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0, ext_in=0x00)
    await ClockCycles(dut.clk, 137)
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0, ext_in=0x01)
    await ClockCycles(dut.clk, 40)

    rx = await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 8, ext_in=0x01)
    t0 = rx[0] | (rx[1] << 8)
    t1 = rx[2] | (rx[3] << 8)
    t2 = rx[4] | (rx[5] << 8)
    delta = rx[6] | (rx[7] << 8)
    assert ((t1 - t0) & 0xFFFF) == 123
    assert ((t2 - t0) & 0xFFFF) == 260
    assert delta == 9


# ---------------------------------------------------------------------------
# 15. Dual-lane simultaneous heterogeneous execution (CAN 1M + 10BASE-T 10M)
# ---------------------------------------------------------------------------
@cocotb.test()
async def test_dual_lane_simultaneous_can_and_10baset(dut):
    await reset_dut(dut, uio_in=0x01)
    can_prog = assemble_file(PROGRAMS_DIR / "can_frame.asm")
    eth_prog = assemble_file(PROGRAMS_DIR / "eth_10baset_tx.asm")

    combined = AssembledProgram()
    combined.od_mask = 0x01
    combined.xbar_sel = [0, 4, 5, 10, 10, 10, 10, 10]
    combined.lanes[0] = can_prog.lanes[0]
    combined.lanes[1] = eth_prog.lanes[0]
    combined.pin_owner = (combined.pin_owner & ~0x003F) | (0b10 << 4) | (0b10 << 2) | 0b01

    can_payload, eth_payload = [0xAB, 0xCD, 0xEF], [0x55, 0xD5, 0x99]
    exp_crc = crc_init_value(2)
    for b in can_payload:
        exp_crc = crc_step_byte(exp_crc, b, 2)

    can_bits: List[int] = []
    eth_halves: List[tuple] = []
    stop_mon = False

    async def dual_mon():
        cycle, c_st, c_nxt, e_st, e_nxt = 0, False, 0, False, 0
        while not stop_mon:
            await ClockCycles(dut.clk, 1)
            cycle += 1
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            can_bus = 0 if ((oe & 1) and not (out & 1)) else 1
            if not c_st:
                if can_bus == 0:
                    c_st, c_nxt = True, cycle + 30
            elif cycle == c_nxt and len(can_bits) < 40:
                can_bits.append(can_bus)
                c_nxt += 60
            if (oe & 0x06) == 0x06:
                tp, tn = (out >> 1) & 1, (out >> 2) & 1
                if not e_st:
                    if tp != tn:
                        e_st, e_nxt = True, cycle + 1
                elif cycle == e_nxt and len(eth_halves) < len(eth_payload) * 16:
                    eth_halves.append((tp, tn))
                    e_nxt += 3

    t = cocotb.start_soon(dual_mon())
    # Preload both FIFOs before starting both lanes atomically on the exact same cycle
    await load_program(dut, combined, start_mask=0x00)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, can_payload)
    await spi_write(dut, LANE_BASE[1] + OFF_TX_FIFO, eth_payload)
    await spi_write(dut, REG_GLOBAL_CTRL, [0x03])
    for _ in range(45):
        await ClockCycles(dut.clk, 100)
        if ((int(dut.uo_out.value) >> 2) & 1) == 1:
            break
    stop_mon = True
    await t

    rx_can = [sum(can_bits[1 + i * 8 + j] << (7 - j) for j in range(8)) for i in range(3)]
    rx_crc = sum(can_bits[25 + j] << (14 - j) for j in range(15))
    rx_eth = [
        sum(eth_halves[(i * 8 + j) * 2 + 1][0] << j for j in range(8))
        for i in range(len(eth_payload))
    ]
    assert rx_can == can_payload
    assert rx_crc == exp_crc
    assert rx_eth == eth_payload


# ---------------------------------------------------------------------------
# 16. Constrained-random 5,120-cycle lockstep fuzzer (RTL/GLS == sw/sim.py!)
# ---------------------------------------------------------------------------
@cocotb.test()
async def test_lockstep_fuzzer_5120_cycles(dut):
    await reset_dut(dut, uio_in=0x00, ext_in=0x00)
    prog, tx0, tx1 = build_fuzz_program(seed=2026)

    # Load programs and FIFOs while SYNC_IN (ui_in[5]) = 0 so both lanes pause at PC=0
    await load_program(dut, prog, start_mask=0x00, ext_in=0x00)
    await spi_write(dut, LANE_BASE[0] + OFF_TX_FIFO, tx0, ext_in=0x00)
    await spi_write(dut, LANE_BASE[1] + OFF_TX_FIFO, tx1, ext_in=0x00)
    await spi_write(dut, REG_GLOBAL_CTRL, [0x03], ext_in=0x00)
    await ClockCycles(dut.clk, 16)

    sim = ProtocolSim(prog)
    sim.ext_in = 0x00
    sim.ext_uio_drive_mask = 0xCC
    sim.ext_uio_in = fuzz_uio_stimulus(0)
    for b in tx0:
        sim.lanes[0].push_tx(b)
    for b in tx1:
        sim.lanes[1].push_tx(b)
    sim.run(16)
    sim.ext_in = 0x04

    # Release PC=0 SYNC barrier cleanly at FallingEdge for exact zero-offset lockstep
    await FallingEdge(dut.clk)
    _set_spi_pins(dut, cs_n=1, sclk=0, mosi=0, ext_in=0x04)
    dut.uio_in.value = fuzz_uio_stimulus(0)

    for c in range(FUZZ_CYCLES_DEFAULT):
        await RisingEdge(dut.clk)
        sim.step()
        await FallingEdge(dut.clk)

        sim_out, sim_oe = sim.get_uio_outputs()
        l0_irq = 1 if sim.lanes[0].irq else 0
        l1_irq = 1 if sim.lanes[1].irq else 0
        irq_n = 0 if ((l0_irq and sim.lanes[0].irq_en) or (l1_irq and sim.lanes[1].irq_en)) else 1
        sim_uo_hi = (
            ((sim.lanes[1].out_val & 3) << 5)
            | ((sim.lanes[0].out_val & 3) << 3)
            | (l1_irq << 2)
            | (l0_irq << 1)
            | irq_n
        )

        dut_out = int(dut.uio_out.value)
        dut_oe = int(dut.uio_oe.value)
        dut_uo_hi = int(dut.uo_out.value) >> 1

        assert dut_out == sim_out, f"Cycle {c}: uio_out 0x{dut_out:02X} != 0x{sim_out:02X}"
        assert dut_oe == sim_oe, f"Cycle {c}: uio_oe 0x{dut_oe:02X} != 0x{sim_oe:02X}"
        assert dut_uo_hi == sim_uo_hi, f"Cycle {c}: uo_out[7:1] 0x{dut_uo_hi:02X} != 0x{sim_uo_hi:02X}"

        nxt_stim = fuzz_uio_stimulus(c + 1)
        dut.uio_in.value = nxt_stim
        sim.ext_uio_in = nxt_stim


# ---------------------------------------------------------------------------
# 17. Live Single-Lane Hot-Swap with Zero Carrier Jitter (v4-crown)
# ---------------------------------------------------------------------------
@cocotb.test()
async def test_live_single_lane_hotswap_zero_jitter(dut):
    await reset_dut(dut, uio_in=0x00)
    src_a = """
.xbar od_mask=0x00, uio0=L0_0, uio1=L1_0
.lane 0
  .div 1, 0
  .cfg shift_out=LSB
  SET val, 0x1, 0x0
  SET oe,  0x1, 0x1
lp0:
  SET val, 0x1, 0x1 [4]
  SET val, 0x1, 0x0 [3]
  JMP lp0
.lane 1
  .div 1, 0
  .cfg shift_out=LSB, irq_en=1
  SET val, 0x1, 0x0
  SET oe,  0x1, 0x1
  SET val, 0x1, 0x1
  IRQ set
done1:
  JMP done1
"""
    src_b = """
.xbar od_mask=0x00, uio0=L0_0, uio1=L1_0
.lane 1
  .div 1, 0
  .cfg shift_out=LSB, irq_en=1
  SET val, 0x1, 0x0
  SET oe,  0x1, 0x1
  LDI X, 0x7E
  PUSH X
  IRQ set
done1:
  JMP done1
"""
    prog_a = assemble(src_a)
    prog_b = assemble(src_b)

    edge_cycles: List[int] = []
    stop_mon = False

    async def carrier_mon():
        cycle = 0
        prev_val = None
        while not stop_mon:
            await RisingEdge(dut.clk)
            cycle += 1
            oe = int(dut.uio_oe.value)
            out = int(dut.uio_out.value)
            if (oe & 1) == 0:
                continue
            cur = out & 1
            if prev_val is not None and cur != prev_val:
                edge_cycles.append(cycle)
            prev_val = cur

    await load_program(dut, prog_a, start_mask=0x03)
    await ClockCycles(dut.clk, 20)
    assert ((int(dut.uo_out.value) >> 3) & 1) == 1  # Lane 1 IRQ (uo_out[3]) fired from Program A

    mon = cocotb.start_soon(carrier_mon())
    await ClockCycles(dut.clk, 40)

    # Halt ONLY Lane 1 while Lane 0 keeps running uninterrupted
    await spi_write(dut, REG_GLOBAL_CTRL, [0x01])
    await spi_write(dut, REG_L1_IMEM_ADDR_HI, [0x00])
    await spi_write(dut, LANE_BASE[1] + OFF_IMEM_ADDR, [0x00])
    payload_b: List[int] = []
    for w in prog_b.lanes[1].words:
        payload_b.append(w & 0xFF)
        payload_b.append((w >> 8) & 0xFF)
    await spi_write(dut, LANE_BASE[1] + OFF_IMEM_DATA_LO, payload_b)
    await spi_write(dut, REG_CMD_STROBE, [0x2A])  # Lane 1 only: soft_rst|irq_clr|fifo_clr
    await spi_write(dut, REG_GLOBAL_CTRL, [0x03])

    for _ in range(20):
        await ClockCycles(dut.clk, 5)
        if ((int(dut.uo_out.value) >> 3) & 1) == 1:
            break
    await ClockCycles(dut.clk, 30)
    stop_mon = True
    await mon

    assert await spi_read(dut, LANE_BASE[1] + OFF_RX_FIFO, 1) == [0x7E]
    assert await spi_read(dut, REG_CONFIG_ERR, 1) == [0x00]
    assert len(edge_cycles) >= 80
    diffs = [edge_cycles[i + 1] - edge_cycles[i] for i in range(len(edge_cycles) - 1)]
    assert all(d == 5 for d in diffs), f"Carrier jitter detected across hot-swap: {set(diffs)}"


# ---------------------------------------------------------------------------
# 18. IEEE 802.3 CRC-32 FCS valid residual & 1-bit corrupt negative control
# ---------------------------------------------------------------------------
@cocotb.test()
async def test_eth_fcs_crc32_and_corrupt_negative(dut):
    prog = assemble_file(PROGRAMS_DIR / "eth_10baset_rx_fcs.asm")
    msg = [0xA3]
    raw = crc_init_value(6)
    for b in msg:
        raw = crc_step_byte(raw, b, 6)
    fcs = (~raw) & 0xFFFFFFFF
    valid_pkt = msg + [(fcs >> s) & 0xFF for s in (0, 8, 16, 24)]
    corrupt_pkt = [valid_pkt[0] ^ 0x01] + valid_pkt[1:]

    # Valid frame -> residual 0xDEBB20E3 (little-endian bytes)
    await reset_dut(dut, uio_in=0x00)
    await load_program(dut, prog, start_mask=0x02)
    await spi_write(dut, LANE_BASE[1] + OFF_TX_FIFO, valid_pkt)
    await ClockCycles(dut.clk, 200)
    assert await spi_read(dut, LANE_BASE[1] + OFF_RX_FIFO, 4) == [0xE3, 0x20, 0xBB, 0xDE]

    # 1-bit corrupt frame -> MUST NOT match IEEE 802.3 residual
    await reset_dut(dut, uio_in=0x00)
    await load_program(dut, prog, start_mask=0x02)
    await spi_write(dut, LANE_BASE[1] + OFF_TX_FIFO, corrupt_pkt)
    await ClockCycles(dut.clk, 200)
    bad_res = await spi_read(dut, LANE_BASE[1] + OFF_RX_FIFO, 4)
    assert bad_res != [0xE3, 0x20, 0xBB, 0xDE], f"Corrupt frame falsely matched: {bad_res}"


# ---------------------------------------------------------------------------
# 19. IEEE 1149.1 JTAG IDCODE scan + Complementary PWM Dead-Time Safety
# ---------------------------------------------------------------------------
@cocotb.test()
async def test_jtag_idcode_and_pwm_deadtime(dut):
    # Part A: Real IEEE 1149.1 TAP state machine returning 0x1BEEF123
    await reset_dut(dut, uio_in=0x00)
    prog_jt = assemble_file(PROGRAMS_DIR / "jtag_idcode.asm")
    idcode = 0x1BEEF123
    stop_tap = False

    async def jtag_tap():
        state, shift_reg, tdo, prev_tck = "RESET", 0, 0, 0
        while not stop_tap:
            await ClockCycles(dut.clk, 1)
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            tck = out & 1 if (oe & 1) else 0
            tms = (out >> 1) & 1 if (oe & 2) else 1
            if prev_tck == 0 and tck == 1:
                if state == "RESET":
                    state = "RESET" if tms else "IDLE"
                elif state == "IDLE":
                    state = "SELECT_DR" if tms else "IDLE"
                elif state == "SELECT_DR":
                    state = "SELECT_IR" if tms else "CAPTURE_DR"
                elif state == "CAPTURE_DR":
                    shift_reg = idcode
                    state = "EXIT1_DR" if tms else "SHIFT_DR"
                elif state == "SHIFT_DR":
                    shift_reg >>= 1
                    if tms:
                        state = "EXIT1_DR"
            elif prev_tck == 1 and tck == 0:
                if state == "SHIFT_DR":
                    tdo = shift_reg & 1
            dut.uio_in.value = tdo << 3
            prev_tck = tck

    tap = cocotb.start_soon(jtag_tap())
    await load_program(dut, prog_jt, start_mask=0x01)
    for _ in range(40):
        await ClockCycles(dut.clk, 50)
        if ((int(dut.uo_out.value) >> 2) & 1) == 1:  # Lane 0 IRQ (uo_out[2], active-HIGH)
            break
    stop_tap = True
    await tap
    assert await spi_read(dut, LANE_BASE[0] + OFF_RX_FIFO, 4) == [0x23, 0xF1, 0xEE, 0x1B]

    # Part B: Complementary PWM dead-time safety (zero H==1 && L==1 shoot-through)
    await reset_dut(dut, uio_in=0x00)
    prog_pwm = assemble_file(PROGRAMS_DIR / "pwm_deadtime.asm")
    await load_program(dut, prog_pwm, start_mask=0x01)
    seen = set()
    for _ in range(120):
        await ClockCycles(dut.clk, 1)
        oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
        if (oe & 3) == 3:
            val = out & 3
            assert val != 3, "PWM shoot-through (H==1 && L==1) detected!"
            seen.add(val)
    assert seen == {0, 1, 2}, f"Expected H/L/dead-time states {{0,1,2}}, got {seen}"
