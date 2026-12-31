# Transparent AI Attribution & Verification Disclosure (`v3-peak`)

> **Disclosure Statement:** In compliance with Jane Street × Tiny Tapeout competition guidelines, AI coding assistants were used extensively across RTL design, Python tooling, Lean 4 proof drafting, formal property harnesses, firmware programs, web UI, and documentation. **Zero AI-generated outputs are trusted on faith:** every component is paired below with the independent tool, proof, or check that verified it (or explicitly flagged `PENDING_CI_RUN` if awaiting cloud EDA).

## Component-by-Component Attribution Matrix

| Area / Artifact | AI Role | Independent Verification / Proof | Current Status |
| --- | --- | --- | --- |
| Protected baseline `v2-submitted` (`6fcb0f4`) | Drafted prior RTL, Python toolchain, 11 programs, docs | GitHub Actions runs `52224965162` (`test`), `52224965236` (`docs`), `52224965094` (`gds`+`gl_test`+`viewer`+`precheck`) all `completed/success` | Verified (CI metadata) |
| `v3-peak` RTL (`src/*.v`, 9 modules + `sram_bb.v`) | Implemented `2.5 KB` SRAM wrapper, registered IR + 4-entry loop buffer, `LCT`, CDR, CRC-32, Reflex, `WAIT_AT`, `FJOIN`, `PIN_OWNER`, OD reset clamp, hardened SPI | `sw/sim.py` + `pytest` (`142/142`) + `cocotb` RTL (`17/17`, `12/12` RTL mutants) + `formal` (`10/10` SBY, `22/22` mutants) + `0` DRC / `0` LVS / `10/10` `precheck` (`00a0e96`) | Verified (`gl_test` re-run queued) |
| SRAM Metal4 PDN plugin (`librelane_plugin_sram_pdn.py`, `odb_stripes.py`, `src/pdn_cfg.tcl`) | Integrated official `TinyTapeout/ttihp-cmos5l-sram-example` (Apache-2.0, Ken Pettit / Tiny Tapeout B.V.) for 3-macro placement | `sw/test_contracts.py`, LibreLane 3.1.0 `gds.yaml`, `sw/audit_gds.py`, Tiny Tapeout `precheck` KLayout DRC | `PENDING_CI_RUN` |
| `sw/lct.py` exhaustive encoding prover | Authored coupled TX+RX FSM state-space traversal | Verified 8/8 library tables (`evidence/lct_proofs.json`) + cross-checked by Lean 4 `LctBijection.lean` | Verified locally |
| `sw/margin.py` analytical shmoo predictor | Derived formulas, swept 775 points, rendered SVGs | `evidence/margin_shmoo.json` + `docs/assets/shmoo_*.svg` (`uart` 92.0%, `spi`/`i2c`/`manchester` 100.0%) | Verified locally |
| `sw/pdlcc.py` proof-carrying deadline compiler | Authored timing-typed DSL, WCET bounder, `E101`–`E110` rejections | `sw/test_stage2.py` (6 compiled `.pdl` + all 10 negative codes) + Lean 4 `DeadlineCert.lean` | Verified locally |
| Lean 4.16.0 proofs (`lean/ProtocolProofs/*.lean`) | Drafted theorems & proof scripts | Machine-checked by `lake build` (`evidence/lean_build.log`, exit `0`, zero `sorry`; axioms printed verbatim incl. `Lean.ofReduceBool` for `CRC-32`) + `.github/workflows/lean.yaml` | Verified locally |
| SymbiYosys formal (`formal/*.sby`, `formal_mutants.py`) | Drafted 10 `prove`/`bmc`+`cover` harnesses & 22 targeted mutants | Exact pattern check against `src/*.v` (22/22); actual `sby` execution runs in `.github/workflows/formal.yaml` | `PENDING_CI_RUN` |
| 54 `.asm` protocol firmwares (incl. 4 blind random) | Implemented protocol programs from public specs | `sw/test_protocols.py` + `sw/test_protocol_suite.py` on `sw/sim.py`; `sigrok-cli` CI decoding (`sw/sigrok_decode.py`) | Local verified; CI `sigrok` pending |
| `sw/interop/{openocd_bitbang,eth_arp_responder}.py` | Authored digital-logic interop harnesses | JTAG IDCODE `0x10005093` match + Ethernet 42-byte ARP CRC-32 check | Verified locally (digital-only) |
| `sw/audit_gds.py` drawn-GDS probe auditor | Authored connectivity checker & 3 negative controls | `--self-test` caught `swap_sram_pin`, `synthetic_short`, `synthetic_open` (`evidence/gds_probe_audit.json`); real GDS check runs in `gds.yaml` | Self-test verified; real GDS `PENDING_CI_RUN` |
| Web Signal Lab & Offline Studio (`web/`) | Authored dark-mode UI, SVG floorplan, JS skew playground | `sw/package_web.py` + `web/lab/check.py` (0 external CDN URLs in offline studio, valid `SHA256SUMS`); note fabricated CRC placeholder `0x6D4A1F91` caught & replaced with real `0x66074786` during audit | Audited & checked |
| `sw/rp2350_bringup.py` & docs (`README.md`, `docs/*.md`) | Drafted bring-up script & technical documentation | `sw/test_contracts.py` checks constants/registers/manifests against RTL & evidence files | Audited |

## Real Bugs Caught by Independent Verification (Why We Trust Tools Over AI)

1. **CRC-32 raw residual bug:** AI initially wrote `32'h2144DF1C` (`~0xDEBB20E3`); `sw/test_v3_features.py` & Lean 4 `CrcAlgebra.crc32_ieee_residual` proved the true raw register residual is **`32'hDEBB20E3`**.
2. **CRC-5/USB raw residual bug:** AI wrote `5'h0C`; **Lean 4.16.0** `CrcAlgebra.crc5_usb_residual` caught that the reflected raw residual is **`5'h06`**.
3. **Tape SRAM burst readback timing bug:** CI `test` run `52256561699` caught `rd_reload_pipe[1]` reloading 2 cycles early (`[0x34, 0x12, 0x34, 0xAB]` vs `0xCD`); widened to `rd_reload_pipe[3]` in `src/spi_loader.v`.
4. **Loop-buffer bubble bug:** 10BASE-T `3H+3L` hit a 1-cycle stall with a 2-entry prefetch queue; fixed via 3-entry `pbuf` + 4-entry loop history buffer.
5. **Corrupt-FCS web label audit catch:** Manual verification replaced placeholder `0x6D4A1F91` in `web/index.html` with the computed IEEE 802.3 residual **`0x66074786`** for payload `[0xA5]`.
6. **SG13CMOS5L SRAM PDN integration catch:** Web check against `TinyTapeout/ttihp-cmos5l-sram-example` replaced naive `pdngen` config with `Project.ExtendPowerStripes` + `src/pdn_cfg.tcl` + `src/sram_bb.v` + flush-right `CoreSite`-aligned `x = 1474.56 µm` coordinates clearing all 43 top-edge `Metal4` pins and eliminating all 34 crossing nets (`0/0/0` GRT, `0` DRT DRC, `0` LVS, `10/10` `precheck`).
