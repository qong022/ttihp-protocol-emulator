# DECISIONS.md — Architectural & Verification Trade-Off Log (`v3-peak`)

Last updated: `2026-12-28T12:55:12+05:30`

## D001 — Baseline Protection (`6fcb0f4` / `v2-submitted`)
- **Decision:** Keep `main` and `6fcb0f452c3274022eacfa22d992840f3dc50cea` completely immutable. Annotated tag `v2-submitted` points to `6fcb0f4`; all v3 work happens on branch `v3-peak`.
- **Evidence:** `git rev-parse HEAD`, `git tag -l -n1`, GitHub API runs `52224965162` (`test`), `52224965236` (`docs`), `52224965094` (`gds`) all `completed/success` on `6fcb0f4`.

## D002 — Unauthenticated CI Log / Artifact Access Block (Baseline `52224965094`)
- **Decision:** Do NOT fabricate or carry over unverified internal GDS metrics (stdcell count, FF count, area, util %, WNS/TNS, Fmax, wirelength, vias, slew/fanout warnings, SDF filenames). Record all inner metrics as `PENDING / BLOCKED` until user authenticates `gh` or downloads `GDS_logs` (`18026096651`) and `precheck_reports` (`18028356892`).
- **Evidence:** Unauthenticated `urllib.request` returned `HTTP Error 401: Unauthorized` for artifact ZIP and `HTTP Error 403: Forbidden` for run logs. Local `runs/` and `tt_submission/` directories do not exist. GitHub Pages endpoint returned `HTTP Error 404: Not Found`.

## D003 — Local Hardware & EDA Execution Strategy
- **Decision:** Run heavy Verilog lint/sim, SymbiYosys formal, LibreLane hardening, OpenSTA, Netgen LVS, KLayout DRC, and SDF simulation in GitHub Actions Linux runners (or another machine with OSS CAD Suite), while using the local host for Python toolchain/pytest work and **Lean 4.16.0 / Lake** proofs (already installed locally).
- **Evidence:** Local host is Windows 11 (`10.0.26300`), 4 logical CPUs, **7.80 GiB total RAM (0.98 GiB free at probe; 87% load)**, 278.40 GiB free disk on `C:\`. `iverilog`, `verilator`, `yosys`, `sby`, `z3`, `yices`, `bitwuzla`, `boolector`, `slang`, `eqy`, `netgen`, `klayout`, `magic`, `sigrok-cli`, `surfer`, `gtkwave`, `openocd`, `ocaml`, `opam`, `dune`, `node`, `npm`, `docker`, `make`, and `gh` are all `MISSING`. `wsl.exe` returns `rc=50` (WSL not installed). `pytest` 8.4.2 and `cocotb` 2.1.0 are installed as Python modules but their `Scripts/` directory is not on `PATH`.

## D004 — Floating `tt-support-tools` Reference Risk
- **Decision:** Note reproducibility risk and consider pinning `tools-ref: 18d837117bb87eb958fb0bd8702b498aed1652f7` (or current verified commit) in `.github/workflows/gds.yaml` during Phase 1/3.
- **Evidence:** `TinyTapeout/tt-gds-action@ttihp27a` (tag object `7ca937feb49c3311301b433a9f0ccb32a061ef17` -> commit `cb8b42247b1281559588339aa31dc0229e10a273`, `2026-12-23T19:43:28Z`) defaults `tools-ref` to floating `'main'` (`18d837117bb87eb958fb0bd8702b498aed1652f7` as of `2026-12-23T19:45:45Z`). `librelane-version` defaults to `'3.1.0'`.

## D005 — Verified `ihp-sg13cmos5l` `8x4` Area & SRAM Compatibility
- **Finding:** Exact `8x4` die area from `tt_block_8x4_pgvdd.def` and `tile_sizes.yaml` is `1724.16 × 710.64 µm` = **`1,225,257.1 µm²`** (`186` CoreSite rows, core `1718.40 × 703.08 µm` = **`1,208,172.7 µm²`**), with top-level `SPECIALNETS` `VPWR` and `VGND`.
- **Finding:** `ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram` in `IHP-Open-PDK@e73adb4045731ddec21634146d536380057f6a26` (the exact hash pinned in both `librelane==3.1.0` `pdk_hashes.yaml` and `tt-gds-action` `precheck/action.yml`) is a **symlink to `../../ihp-sg13g2/libs.ref/sg13g2_sram`**.
- **Finding:** All inspected `RM_IHPSG13_1P_*` and `RM_IHPSG13_2P_256x16` LEFs use strictly `['Metal1', 'Metal2', 'Metal3', 'Metal4']` (no Metal5 or TopMetal2), matching SG13CMOS5L's Metal1–Metal4 user routing stack (`TopMetal1` reserved for chip-level power grid per `IHPCmos5lTech` docstring).
- **Finding (critical pitfalls for Phase 1):**
  1. Power pin naming mismatch: `.lib` uses `VDD`, `VDDARRAY`, `VSS`; `.lef` uses **`VDD!`**, **`VDDARRAY!`**, **`VSS!`** (all on `Metal4`). Phase 1 MUST verify connecting **both** `VDD!` and `VDDARRAY!` to `VPWR` and `VSS!` to `VGND` in `PDN_MACRO_CONNECTIONS` (avoiding unpowered bitcell array in LVS/silicon).
  2. `A_DLY` MUST be tied to `1'b1` (Verilog model enforces this with `$stop`).
  3. `A_MEN`, `A_WEN`, `A_REN`, and `A_BIST_EN` are active-HIGH (`== 1'b1`).
  4. LibreLane 3.1.0 modern config variable names: `MACROS`, `EXTRA_LEFS`, `EXTRA_VERILOG_MODELS` (replaces deprecated `VERILOG_FILES_BLACKBOX`), `EXTRA_LIBS`, `EXTRA_GDS` (replaces deprecated `EXTRA_GDS_FILES`), `PDN_MACRO_CONNECTIONS` (replaces deprecated `FP_PDN_MACRO_HOOKS`).
- **Pending Phase 1 decision (NOT yet locked):** Choose between:
  - `2× RM_IHPSG13_1P_256x16_c2_bm_bist` (`56,254.2 µm²` raw, `4.66%` of core; `87,900.6 µm²` / `7.28%` with 20 µm halo) — IMEM only; or
  - `3× RM_IHPSG13_1P_256x16_c2_bm_bist` (`84,381.3 µm²` raw, `6.98%` of core; `131,850.9 µm²` / `10.91%` with 20 µm halo) — 2 IMEM + 512×16 shared tape; or
  - `2× 256x16 + 1× 512x16` (`101,563.5 µm²` raw, `8.41%` of core; `151,935.5 µm²` / `12.58%` with 20 µm halo) — 2 IMEM + 1 KiB shared tape; or
  - `2× 256x16 + 1× 1024x16` (`135,927.9 µm²` raw, `11.25%` of core; `192,104.7 µm²` / `15.90%` with 20 µm halo) — 2 IMEM + 2 KiB shared tape.

## D006 — 60 MHz vs. 50 MHz Clock Target (Pending Phase 1 STA)
- **Status:** `PENDING` Phase 1 synthesis/OpenSTA.
- **Data observed:** `RM_IHPSG13_1P_256x16_c2_bm_bist` `A_DOUT` `cell_rise` is `4.9940–5.3030 ns` (`slow_1p08V_125C`), `2.9759–3.1758 ns` (`typ_1p20V_25C`), `1.8312–1.9569 ns` (`fast_1p32V_m55C`), with `A_CLK` `min_pulse_width = 0.4 ns`. Leaves `~11.3 ns` per `16.67 ns` (60 MHz) cycle before decode/execute/setup/routing/uncertainty; verify real closure in Phase 1 OpenSTA and step to 50 MHz (`20.0 ns`) only if SRAM setup fails to close cleanly across corners.

## D007 — Baseline v2 RTL Issues Observed in Phase 0 Audit (Inputs to Phase 1)
- `pin_crossbar.v` drives `uio_out` and `uio_oe` combinationally (`always @(*)`) with NO `rst_n` / sync-reset clamp on `uio_oe` (only `protocol_lane.v` registers `out_val`/`out_oe`).
- `protocol_lane.v` stores `imem` as `64 × 16-bit` flip-flops with async reset loop (`1,024` FFs/lane, `2,048` FFs total) rather than SRAM macros.
- `protocol_lane.v` exports `peer_sync_pulse` combinationally (`next_peer_sync_pulse`).
- `tt_um_sajitgazula_protocol_emu.v` ignores `ena` (`wire _unused = &{ena, 1'b0};`); `0x00` write strobes (`soft_rst`/`irq_clr`/`fifo_clr`) simultaneously overwrite `global_en <= wr_data[1:0]`; `CHIP_ID` at `0x03` is 8-bit `0xA5`; `l0_run = global_en[0] | l0_cfg[0]`; `l1_run = global_en[1] | l1_cfg[0]`.
- `fifo.v` allows simultaneous write+read when `full` (`do_wr = wr_en && (!full || rd_en)`), and `clear` resets pointers/`cnt` without clearing `mem`.
- `src/config.json` sets `RUN_KLAYOUT_XOR: 0`, `RUN_KLAYOUT_DRC: 0`, `PDN_MULTILAYER: 0`, `MAGIC_DEF_LABELS: 0`, `MAGIC_WRITE_LEF_PINONLY: 1`.
- `test/Makefile` `GATES=yes` branch has no SRAM behavioral Verilog source wired yet (must add in Phase 1).
