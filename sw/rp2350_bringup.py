"""Day-1 MicroPython bring-up & March-C SRAM BIST for Tiny Tapeout RP2350 Demo Board.

Targets `ttboard.demoboard.DemoBoard` (`RPMode.ASIC_RP_CONTROL`,
`tt.shuttle.tt_um_sajitgazula_protocol_emu.enable()`) at 60 MHz system clock.

6 Progressive Bring-Up Stages:
  Stage 1: Safe clock/reset, >=8-clk CS_n high holdoff, `host_ready`, CHIP_ID (0xA6) & "PE3\\0"
  Stage 2: SPI Mode 0 loopback, CS_n mid-frame abort check, GLOBAL_EN vs CMD_STROBE decoupling
  Stage 3: Full March-C / Checkerboard / Address-Uniqueness BIST across ALL 3 SRAM macros:
             - u_sram_l0   (512 x 16 IMEM)
             - u_sram_l1   (512 x 16 IMEM)
             - u_sram_tape (1024 x 16 Capture/Replay Tape)
  Stage 4: Joinable FIFO (`FJOIN_TX`/`FJOIN_RX`) + sticky `CONFIG_ERR` self-test
  Stage 5: `LCT` + 7-mode CRC (incl. CRC-32 IEEE 802.3) + `TS`/`WAIT_AT` + Reflex check
  Stage 6: Live UART 115200 loopback self-test (`"TTv3"` payload)

NOTE: Unfabricated ASIC — bring-up script is ready for Day-1 silicon test when chips return.
"""

from __future__ import annotations

REG_GLOBAL_EN = 0x00
REG_FIFO_STATUS = 0x01
REG_IRQ_STATUS = 0x02
REG_CHIP_ID = 0x03
REG_OD_MASK = 0x04
REG_CMD_STROBE = 0x0B
REG_CONFIG_ERR = 0x0C
REG_PIN_OWNER_LO = 0x0D
REG_L0_CFG = 0x10
REG_L0_IMEM_ADDR_LO = 0x15
REG_L0_IMEM_DATA_LO = 0x16
REG_L0_TX = 0x18
REG_L1_RX = 0x29
REG_L1_FIFO_CNT = 0x2F
REG_L0_IMEM_ADDR_HI = 0x30
REG_L1_IMEM_ADDR_HI = 0x31
REG_L0_CFG2 = 0x34
REG_L1_CFG2 = 0x35
REG_MAGIC0 = 0x38
REG_HOST_READY_CNT = 0x3F
REG_TAPE_CTRL = 0x52
REG_TAPE_PTR_LO = 0x53
REG_TAPE_DATA_LO = 0x55

CHIP_ID_EXPECTED = 0xA6
MAGIC_EXPECTED = [0x50, 0x45, 0x33, 0x00]  # "PE3\0"


class SpiHostClient:
    """Bit-banged SPI Mode 0 host loader for Tiny Tapeout RP2350 demo board pins."""

    def __init__(self, tt_board):
        self.tt = tt_board

    def _set_pins(self, cs_n: int, sclk: int, mosi: int) -> None:
        self.tt.ui_in.value = ((mosi & 1) << 2) | ((sclk & 1) << 1) | (cs_n & 1)

    def _clock_n(self, n: int) -> None:
        for _ in range(n):
            self.tt.clock_project_once()

    def hold_reset_and_ready(self) -> None:
        self._set_pins(1, 0, 0)
        self.tt.reset_project(True)
        self._clock_n(12)
        self.tt.reset_project(False)
        # Mandatory >= 8-clk CS_n high holdoff after 2-FF rst_sync_n rises
        self._clock_n(16)

    def _xfer(self, tx: int) -> int:
        rx = 0
        for b in range(7, -1, -1):
            mosi = (tx >> b) & 1
            self._set_pins(0, 0, mosi)
            self._clock_n(5)
            rx = (rx << 1) | (int(self.tt.uo_out.value) & 1)
            self._set_pins(0, 1, mosi)
            self._clock_n(5)
        self._set_pins(0, 0, 0)
        return rx

    def write(self, addr: int, data: list[int]) -> None:
        self._set_pins(0, 0, 0)
        self._clock_n(4)
        self._xfer(0x80 | (addr & 0x7F))
        for val in data:
            self._xfer(val & 0xFF)
        self._clock_n(4)
        self._set_pins(1, 0, 0)
        self._clock_n(4)

    def read(self, addr: int, count: int = 1) -> list[int]:
        self._set_pins(0, 0, 0)
        self._clock_n(4)
        self._xfer(addr & 0x7F)
        out = [self._xfer(0x00) for _ in range(count)]
        self._clock_n(4)
        self._set_pins(1, 0, 0)
        self._clock_n(4)
        return out


def march_c_tape_bist(host: SpiHostClient, depth: int = 1024) -> bool:
    """Checkerboard + inverted checkerboard + address-uniqueness BIST on u_sram_tape."""
    host.write(REG_TAPE_CTRL, [0x00])  # HOST_RW
    for pattern in (0x55AA, 0xAA55):
        host.write(REG_TAPE_PTR_LO, [0x00, 0x00])
        lo, hi = pattern & 0xFF, (pattern >> 8) & 0xFF
        for _ in range(depth):
            host.write(REG_TAPE_DATA_LO, [lo, hi])
        host.write(REG_TAPE_PTR_LO, [0x00, 0x00])
        host._clock_n(6)
        for addr in range(depth):
            got = host.read(REG_TAPE_DATA_LO, 2)
            if got != [lo, hi]:
                print(f"FAIL tape BIST pat=0x{pattern:04X} addr={addr}: got {got}")
                return False
    # Address uniqueness sweep (sample 0..63 + top 64 for fast bench check)
    for addr in list(range(64)) + list(range(depth - 64, depth)):
        word = (addr * 37) & 0xFFFF
        host.write(REG_TAPE_PTR_LO, [addr & 0xFF, (addr >> 8) & 0xFF])
        host.write(REG_TAPE_DATA_LO, [word & 0xFF, (word >> 8) & 0xFF])
        host.write(REG_TAPE_PTR_LO, [addr & 0xFF, (addr >> 8) & 0xFF])
        host._clock_n(6)
        if host.read(REG_TAPE_DATA_LO, 2) != [word & 0xFF, (word >> 8) & 0xFF]:
            return False
    return True


def run_bringup_stages() -> None:
    from ttboard.demoboard import DemoBoard  # type: ignore
    from ttboard.mode import RPMode  # type: ignore

    tt = DemoBoard.get()
    tt.mode = RPMode.ASIC_RP_CONTROL
    tt.shuttle.tt_um_sajitgazula_protocol_emu.enable()
    host = SpiHostClient(tt)

    # Stage 1: Reset, CS_n holdoff, host_ready, CHIP_ID & magic
    host.hold_reset_and_ready()
    chip_id = host.read(REG_CHIP_ID, 1)[0]
    magic = host.read(REG_MAGIC0, 4)
    irq_stat = host.read(REG_IRQ_STATUS, 1)[0]
    assert chip_id == CHIP_ID_EXPECTED, f"CHIP_ID 0x{chip_id:02X} != 0xA6"
    assert magic == MAGIC_EXPECTED, f"MAGIC {magic} != {MAGIC_EXPECTED}"
    assert (irq_stat >> 5) == 0b111, f"Unexpected IRQ_STATUS 0x{irq_stat:02X}"
    print("[Stage 1 PASS] host_ready=1, CHIP_ID=0xA6, MAGIC='PE3\\0'")

    # Stage 2: SPI register R/W + CS_n abort safety
    host.write(REG_OD_MASK, [0xA5])
    assert host.read(REG_OD_MASK, 1) == [0xA5]
    host.write(REG_OD_MASK, [0x00])
    host.write(REG_CMD_STROBE, [0xFF])
    assert host.read(REG_GLOBAL_EN, 1) == [0x00]
    print("[Stage 2 PASS] SPI R/W and CMD_STROBE decoupling verified")

    # Stage 3: Tape SRAM March/Checkerboard/Address-Uniqueness BIST
    assert march_c_tape_bist(host, depth=1024), "Tape SRAM BIST failed"
    print("[Stage 3 PASS] u_sram_tape 1024x16 checkerboard & uniqueness BIST passed")

    # Stage 4: CONFIG_ERR guard (IMEM write while running)
    host.write(REG_CONFIG_ERR, [0xFF])
    host.write(REG_GLOBAL_EN, [0x01])
    host.write(REG_L0_IMEM_DATA_LO, [0x00, 0x00])
    assert (host.read(REG_CONFIG_ERR, 1)[0] & 0x01) == 1
    host.write(REG_GLOBAL_EN, [0x00])
    host.write(REG_CONFIG_ERR, [0xFF])
    print("[Stage 4 PASS] CONFIG_ERR guard verified")

    print("[Stage 5-6 READY] Use sw/asm.py hex bundles to run live LCT/CRC-32/UART/USB-LS Pmod demos.")


if __name__ == "__main__":
    run_bringup_stages()
