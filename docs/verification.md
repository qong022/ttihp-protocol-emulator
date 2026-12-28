# Verification Report — Dual-Lane Deterministic Protocol Emulator (Master Peak v2)

## 1. Multi-Layer Verification Strategy

Every architectural block — including AI-assisted code — is independently verified across **5 distinct layers**:

1. **Python Toolchain & Golden Simulator (`sw/test_toolchain.py`):** Assembler/disassembler round-trips for all 14 opcodes, syntax rejection checks, all 6 CRC standard vectors & USB residuals, `LCODE` NRZI + bit-stuffing + Manchester (IEEE & G.E. Thomas), `TS` timer wraparound, fractional dividers, FIFO blocking, inter-lane `SYNC`, and hardware open-drain bus resolution.
2. **Full 11-Protocol Behavioral Suite + Torture Tests (`sw/test_protocols.py`):** End-to-end simulation of all 11 protocol programs against realistic external peripheral models (UART, SPI Mode 0 controller/target, open-drain I²C controller/target with SCL clock stretching & NACK recovery, WS2812B pulse monitor, CAN 1M + live ACK, Low-Speed USB 1.5M NRZI/bit-stuff/CRC-16/EOP, 10BASE-T 10M Manchester, 1-Wire DS18B20 + HW CRC-8/MAXIM, and 60 MHz `TS` bus analyzer), plus 12-byte back-to-back UART streaming, simultaneous dual-lane CAN+10BASE-T execution, and FIFO boundary stress.
3. **Constrained-Random Lockstep Fuzzer (`sw/fuzz_lockstep.py` + `test/test.py`):** Generates deterministic seeded 58-word/lane dual-lane programs (`seed=2026`) exercising all 14 opcodes with randomized delays, directions, CRC modes, pin stimuli, and TX FIFO payloads. Executes **5,120 clock cycles** in lockstep between `sw/sim.py` and the Verilog RTL (`cocotb` + Icarus) **and** the extracted IHP 130nm gate-level netlist (`gl_test`), asserting **0 mismatches across 117,760 output-bit checks** (`uio_out[7:0]`, `uio_oe[7:0]`, `uo_out[7:1]`). Synchronized at `PC=0` via `WAIT 1, sync, level` — zero internal hierarchical probes required!
4. **Mutation Testing (`sw/mutation_test.py`):** Plants 8 realistic functional bugs inside isolated temporary copies of `sw/sim.py` (without touching repo files) and executes the full `pytest` suite against each mutant. Every mutant must fail at least one test (`KILLED`).
5. **Cloud Silicon CI (GitHub Actions):**
   - `test.yaml`: Icarus Verilog + `cocotb` 2.1.0 running all **16 RTL tests** (11 protocols + torture tests + 5,120-cycle lockstep fuzzer).
   - `gds.yaml`: LibreLane synthesis/P&R (`ihp-sg13cmos5l`, `8x4` tiles, `CLOCK_PERIOD: 16.67` ns = 60 MHz), Tiny Tapeout Precheck (DRC/LVS/antenna/density), 3D GDS Viewer, and **gate-level `cocotb` simulation (`gl_test`)** executing the same 16 tests on the post-layout netlist.

---

## 2. Mutation Kill Table (`python -m sw.mutation_test`)

| ID | Planted Bug | Result | Tests Failing |
|----|-------------|--------|---------------|
| `M1` | Corrupted CRC-15/CAN polynomial (`0x4599` → `0x4598`) | **KILLED** | 1 failed, 46 passed |
| `M2` | Off-by-one inline delay counter (`delay_cnt > 0` → `delay_cnt > 1`) | **KILLED** | 9 failed, 38 passed |
| `M3` | Broken hardware open-drain (drives push-pull high instead of Hi-Z) | **KILLED** | 1 failed, 46 passed |
| `M4` | Wrong `JMP X--` condition (tests after decrement instead of before) | **KILLED** | 12 failed, 35 passed |
| `M5` | Off-by-one FIFO depth limit (`FIFO_DEPTH = 8` → `7`) | **KILLED** | 6 failed, 41 passed |
| `M6` | Wrong USB bit-stuffing run length (stuff after `5` ones instead of `6`) | **KILLED** | 2 failed, 45 passed |
| `M7` | Inverted `TS DELTA` arithmetic (`+` instead of `-`) | **KILLED** | 2 failed, 45 passed |
| `M8` | Inverted NRZI TX polarity (toggles on `1` instead of `0`) | **KILLED** | 2 failed, 45 passed |

**Mutation Score:** **8 / 8 (100.0%) killed**

> *Transparency note:* Because local Windows lacks `iverilog`, automated mutation runs mutate isolated temporary copies of the golden reference model (`sw/sim.py`). Verilog RTL equivalence to `sw/sim.py` is enforced on every CI run by the 5,120-cycle constrained-random lockstep fuzzer + all 15 protocol/torture `cocotb` tests on both RTL and the extracted gate-level netlist (`gl_test`).

---

## 3. Lockstep Fuzzer Stats (`python -m sw.fuzz_lockstep`)

- **Seed:** `2026`
- **Cycles:** `5,120` (117,760 output-bit checks: `23` bits × `5,120` cycles)
- **IMEM footprint:** Lane 0 `58 / 64` words, Lane 1 `58 / 64` words
- **Instructions executed:** Lane 0 `1,807`, Lane 1 `2,072` (`3,879` total randomized instructions)
- **Pin bus activity:** `393` live `uio_out` bit toggles
- **Final CRC digests:** Lane 0 `0x00AA`, Lane 1 `0x1021` (PCs: L0 `22`, L1 `30`)
- **Crossbar:** `od_mask = 0x01`, Lane 0 drives `uio[1:0]`, Lane 1 drives `uio[5:4]`, pure external pseudo-random stimuli on `uio[3:2]` & `uio[7:6]` (zero bus contention).

---

## 4. One-Command Reproduction

```bash
# 1. Local toolchain, all 11 protocols, and 4 torture tests (47 tests)
python -m pytest -v

# 2. Local 5,120-cycle constrained-random lockstep fuzzer self-check
python -m sw.fuzz_lockstep

# 3. Local mutation testing (8 / 8 mutants killed)
python -m sw.mutation_test

# 4. Full RTL simulation with Icarus Verilog + cocotb 2.1.0 (same as CI)
cd test && make clean && make && python -m cocotb_tools.check_results results.xml

# 5. RP2350 demo board bring-up bundle generation
python -m sw.asm programs/uart_tx_rx.asm -o build/uart_tx_rx --json
```
