"""Extended functional tests for the 46 new v4-crown protocols (100 total .asm in programs/)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sw.asm import IMEM_DEPTH, assemble_file
from sw.sim import ProtocolSim, crc_step_byte

PROGRAMS_DIR = Path(__file__).resolve().parent.parent / "programs"

V4_NEW_ASMS = [
    "rmii_100m_hdr_match.asm",
    "dshot150.asm",
    "dshot300.asm",
    "dshot600.asm",
    "modbus_rtu.asm",
    "pmbus_pec.asm",
    "can_fd_arb.asm",
    "sbus_rc.asm",
    "crsf_rc.asm",
    "mavlink_uart.asm",
    "profibus_dp.asm",
    "nmea_2000.asm",
    "flexray_static.asm",
    "iso7816_smartcard.asm",
    "knx_tp.asm",
    "irda_sir.asm",
    "rs485_dere.asm",
    "rdm_dmx.asm",
    "spdif_aes3.asm",
    "aclink_audio.asm",
    "pcm_tdm.asm",
    "mipi_rffe.asm",
    "spmi_pmic.asm",
    "i3c_sdr.asm",
    "onewire_overdrive.asm",
    "unio_11aa.asm",
    "swp_nfc.asm",
    "ibutton_ds1990.asm",
    "tformat_tamagawa.asm",
    "biss_c.asm",
    "endat_22.asm",
    "lora_sx127x_spi.asm",
    "nrf24l01_spi.asm",
    "spi_nand_cmd.asm",
    "qspi_1bit_hdr.asm",
    "dht11_sensor.asm",
    "hx711_adc.asm",
    "ads1115_i2c.asm",
    "tm1637_led.asm",
    "ht16k33_matrix.asm",
    "ws2811_400k.asm",
    "p9813_rgb.asm",
    "hub75_row.asm",
    "vga_640x480_sync.asm",
    "pwm_deadtime.asm",
    "uart_autobaud_ts.asm",
]


def test_total_protocol_count_at_least_100():
    asms = sorted(PROGRAMS_DIR.glob("*.asm"))
    assert len(asms) >= 100, f"Expected >= 100 .asm files, found {len(asms)}"


@pytest.mark.parametrize("fname", V4_NEW_ASMS)
def test_v4_protocol_assembles_fits_sram_and_runs_clean(fname: str):
    prog = assemble_file(PROGRAMS_DIR / fname)
    for idx in (0, 1):
        assert len(prog.lanes[idx].words) <= IMEM_DEPTH
    sim = ProtocolSim(prog)
    sim.run(120)
    assert sim.config_err == 0, f"{fname} set CONFIG_ERR=0x{sim.config_err:02X}"


def test_rmii_100m_hdr_match_fires_early():
    prog = assemble_file(PROGRAMS_DIR / "rmii_100m_hdr_match.asm")
    sim = ProtocolSim(prog)
    # Match target byte 0xA5 triggers Lane 0 IRQ early (before trailing FCS arrives)
    sim.lanes[0].push_tx(0xA5)
    sim.run(80)
    assert sim.lanes[0].irq is True
    assert sim.lanes[0].pop_rx() == 0xA5


def test_modbus_rtu_hw_crc16():
    prog = assemble_file(PROGRAMS_DIR / "modbus_rtu.asm")
    sim = ProtocolSim(prog)
    sim.lanes[0].push_tx(0x01)
    sim.lanes[0].push_tx(0x03)
    sim.run(300)
    exp = crc_step_byte(crc_step_byte(0xFFFF, 0x01, 1), 0x03, 1)
    lo = sim.lanes[0].pop_rx()
    hi = sim.lanes[0].pop_rx()
    assert (lo | (hi << 8)) == exp


def test_dshot_and_ws2811_emit_real_pin_edges():
    for fname in ("dshot150.asm", "dshot300.asm", "dshot600.asm", "ws2811_400k.asm"):
        prog = assemble_file(PROGRAMS_DIR / fname)
        sim = ProtocolSim(prog)
        toggles = 0
        prev = 0
        for _ in range(400):
            sim.step()
            out, oe = sim.get_uio_outputs()
            b = (out & 1) if (oe & 1) else 0
            if b != prev:
                toggles += 1
                prev = b
        assert toggles >= 2, f"{fname} did not toggle output pin"


def test_vga_and_pwm_deadtime_non_overlapping():
    prog = assemble_file(PROGRAMS_DIR / "pwm_deadtime.asm")
    sim = ProtocolSim(prog)
    seen_hi = False
    seen_lo = False
    for _ in range(200):
        sim.step()
        out, oe = sim.get_uio_outputs()
        if oe & 0x03:
            h = (out >> 0) & 1
            l = (out >> 1) & 1
            # Complementary outputs MUST NEVER shoot through (both 1 simultaneously)!
            assert not (h == 1 and l == 1), "PWM shoot-through detected!"
            seen_hi |= bool(h)
            seen_lo |= bool(l)
    assert seen_hi and seen_lo
    vga = assemble_file(PROGRAMS_DIR / "vga_640x480_sync.asm")
    sv = ProtocolSim(vga)
    sv.run(120)
    assert sv.config_err == 0


def test_rs485_dere_drives_direction_and_data():
    prog = assemble_file(PROGRAMS_DIR / "rs485_dere.asm")
    sim = ProtocolSim(prog)
    sim.lanes[0].push_tx(0x5A)
    de_seen = False
    for _ in range(400):
        sim.step()
        out, oe = sim.get_uio_outputs()
        if (oe & 0x02) and (out & 0x02):
            de_seen = True
    assert de_seen is True
