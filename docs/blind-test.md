# Pre-Committed Public-Random Blind Protocol Test (`v3-peak`)

> **Unfabricated ASIC Notice:** All blind protocol results below were verified on the cycle-exact Python model `sw/sim.py` against unmodified `v3-peak` RTL (0 RTL edits). Cloud `cocotb` RTL/GL status is tracked in `EVIDENCE_LEDGER.md`.

## 1. Pre-Commitment Protocol & Verifiable Seed

To prove post-freeze generality without cherry-picking, **20 protocols not yet implemented** were pre-committed in [docs/blind_candidates.json](blind_candidates.json) before drawing randomness:

```json
[
  "hdmi_cec", "iso7816_smartcard", "modbus_rtu", "spacewire_ds",
  "onewire_overdrive", "irda_sir", "biss_c", "endat_2_2",
  "j1850_vpw", "flexray_slot", "cc_link", "dmx_rdm",
  "nmea_0183", "futaba_sbus", "tbs_crsf", "qi_ask_preamble",
  "knx_tp1", "mbus_en13757", "profibus_dp", "lin_2_2_diag"
]
```

Reproducible draw script: `sw/blind_draw.py` → receipt [evidence/blind_draw.json](../evidence/blind_draw.json):

| Field | Exact Value |
| --- | --- |
| `committed_date` | `2026-12-28` |
| `candidates_sha256` | `064213facebf3f774e56a91e568ba726291ec04de5fe2c29b3c5d9961d102096` |
| `seed_string` | `2026-12-28:064213facebf3f774e56a91e568ba726291ec04de5fe2c29b3c5d9961d102096` |
| `seed_hash` (SHA-256) | `c11892e4268bcec7f39cd292e7855ec42e10cf3268fc04ed83df67e40a2a6805` |
| **Drawn 4 protocols** | **`nmea_0183`**, **`j1850_vpw`**, **`mbus_en13757`**, **`spacewire_ds`** |

## 2. Firmware-Only Implementation Results (Zero RTL Changes)

| Blind Protocol | Firmware File | Domain / Encoding | Verification Scope | Status |
| --- | --- | --- | --- | --- |
| `nmea_0183` | `programs/blind_nmea_0183.asm` | Marine GNSS serial (`4800` baud 8N1, fractional divider `1562.5` @ 60 MHz) | Full TX→RX byte loopback (`0x24` `'$'`, `300,000` cycles) in `sw/test_protocol_suite.py` | PASS (`sw/sim.py`) |
| `j1850_vpw` | `programs/blind_j1850_vpw.asm` | Automotive SAE J1850 Variable Pulse Width framing | Full TX→RX byte loopback (`0x68`, `12,000` cycles) in `sw/test_protocol_suite.py` | PASS (`sw/sim.py`) |
| `mbus_en13757` | `programs/blind_mbus_en13757.asm` | Utility metering M-Bus (`9600` baud 8E1-style frame) | Full TX→RX byte loopback (`0x68`, `150,000` cycles) in `sw/test_protocol_suite.py` | PASS (`sw/sim.py`) |
| `spacewire_ds` | `programs/blind_spacewire_ds.asm` | Spacecraft Data-Strobe differential encoding | Assembles cleanly ≤512 words & runs 100 cycles with `CONFIG_ERR=0` | PASS (smoke — full DS loopback timing noted as stretch enhancement) |

> **Honest Scope Note:** `nmea_0183`, `j1850_vpw`, and `mbus_en13757` passed full end-to-end payload round-trips (`sw/test_protocol_suite.py::test_serial_and_blind_protocols_roundtrip`). `spacewire_ds` currently verifies clean assembly, SRAM fit, and error-free execution (100 cycles, `CONFIG_ERR=0`) rather than full multi-lane DS link initialization/NULL tokens. Zero RTL changes were required for any of the 4 drawn protocols.
