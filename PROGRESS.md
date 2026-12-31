# PROGRESS.md — `ttihp-protocol-emulator` (`v4-crown`)

Last updated: `2026-12-31T19:00:00+05:30`
Active branch: `v4-crown` (branched from immutable `v3-rtl-freeze` -> `63c10792df5c32b6b1b643eac85a70c7f83d1acc`)
Protected immutable tags: `v2-submitted` (`6fcb0f4`, `main`) · `v3-rtl-freeze` (`63c1079`, `v3-peak`, **all 6 CI workflows / 9 jobs GREEN**)
Deadline target: `2027-01-18 23:59 AoE`

## `v4-crown` Step Checklist (ZERO RTL Edits Past `63c1079`)

| Step | Scope | Status | Notes |
| --- | --- | --- | --- |
| Step 1 | Create `v4-crown` from `v3-rtl-freeze` (`63c1079`) + benchmark top competitors | `VERIFIED` | Audited `wirelingo`, `prism`, `Nuntius`, `2AMLogic`, `sangam`, `parrot-asic` |
| Step 2 | `Tape-Teach` (`sw/tape_teach.py`) + `Wave2Lane` (`sw/wave2lane.py`) + 3 WaveDrom examples | `VERIFIED` | `sw/test_v4_tools.py` `9/9 PASS`, seed `879826646236892377` (`0`-cyc jitter, ACK `18==18`) |
| Step 3 | Expand firmware library `54 -> 100` `.asm` (+46 real-world protocols, zero RTL edits) | `VERIFIED` | `sw/test_v4_protocols.py` `52/52 PASS`; honestly tiered in `docs/protocols.md` |
| Step 4 | Zero-custom-axiom Lean 4.16.0 (`CrcAlgebra` pure `decide`, `IsaTiming`, `GeneratedCerts`, `pdlcc --emit-lean`) | `VERIFIED` | `LEAN_NUM_THREADS=1 lake build` exit `0`, **0 `sorry`, 0 `Lean.ofReduceBool`** |
| Step 5 | Formal `10->15` SBY / `22->30` mutants, fix `jtag_idcode.asm`, `cocotb` `17->20`, 4-proto `sigrok_decode.py` | `VERIFIED` | **`15/15` SBY, `30/30` mutants (`52980005490`), `20/20` `cocotb`, `12/12` RTL mutants, `4/4` `sigrok-cli` (`52980005433`)** |
| Step 6 | Fast 3-PVT `IOPATH`-SDF + `100 MHz` neg + `256`-phase OD glitch sweep (`signoff_sdf.yaml`, `sw/prep_icarus_sdf.py`) | `VERIFIED` | **`52980005467` PASS**: `0` SDF errs, `slow 1260 / typ 790-800 / fast 510 ps`, `100 MHz` neg `FAIL` (`0xA4`, `CFG_ERR=0x01`), `0/256` glitches |
| Step 7 | Real die preview (`docs/assets/gds_die_preview.jpg`), `datasheet.md`, `protocols.md`, upgraded `studio.html`/`index.html`/`judge_demo.py`/`README.md` | `VERIFIED` | `203` pytest, `judge_demo.py` `0.02s`, `web/lab/check.py` `PASS`, `pages` `52980005410` + `docs` `52980005479` GREEN |
| Step 8 | Monitor `gds` (`52980005463`) on `351fafb`, commit evidence JSONs/docs, tag `v4-crown-freeze` | `VERIFIED` | **ALL 7 workflows / 10 CI jobs GREEN on `351fafb`** (`gl_test 20/20`, `precheck` pass, `audit_gds PASS`, 3-run `def`/`nl`/`pnl` byte-identical) |
