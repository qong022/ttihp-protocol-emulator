# EVIDENCE_LEDGER.md — Single Source of Truth (`v3-peak`)

Last updated: `2026-12-28T12:55:12+05:30`
Epistemic notice: This ASIC is **unfabricated**. All values below come from source files, GitHub API metadata, PDK library/LEF files, or local tool probes — NOT measured silicon.

## Phase 0 Verified Claims

| Claim | Value | Exact Source / Command |
| --- | --- | --- |
| Baseline commit SHA | `6fcb0f452c3274022eacfa22d992840f3dc50cea` (`6fcb0f4`) | `git rev-parse HEAD` |
| Protected tag | `v2-submitted` -> `6fcb0f4` | `git tag -l -n1` |
| Active working branch | `v3-peak` (clean working tree prior to ledger creation) | `git status --short --branch` |
| Local build dirs (`runs/`, `tt_submission/`) | `False` / `False` | `Test-Path runs; Test-Path tt_submission` |
| Remote repo branches | `main -> 6fcb0f452c3274022eacfa22d992840f3dc50cea` (no `gh-pages`) | `GET https://api.github.com/repos/qong022/ttihp-protocol-emulator/branches` |
| GitHub Pages API | `HTTP Error 404: Not Found` | `GET https://api.github.com/repos/qong022/ttihp-protocol-emulator/pages` |
| Baseline `test` CI run `52224965162` | `completed/success` (`2026-12-28T04:33:05Z` -> `04:33:48Z`) | `GET .../actions/runs/52224965162` |
| Baseline `docs` CI run `52224965236` | `completed/success` (`2026-12-28T04:33:05Z` -> `04:33:42Z`) | `GET .../actions/runs/52224965236` |
| Baseline `gds` CI run `52224965094` | `completed/success` (`2026-12-28T04:33:05Z` -> `06:48:08Z`) | `GET .../actions/runs/52224965094` |
| Job `161499346667` (`gds`) | `completed/success` (`04:33:27Z` -> `06:03:31Z`) | `GET .../actions/runs/52224965094/jobs` |
| Job `161535359517` (`gl_test`) | `completed/success` (`06:03:39Z` -> `06:11:59Z`) | `GET .../actions/runs/52224965094/jobs` |
| Job `161535359575` (`viewer`) | `completed/success` (`06:03:38Z` -> `06:03:57Z`) | `GET .../actions/runs/52224965094/jobs` |
| Job `161535359580` (`precheck`) | `completed/success` (`06:03:38Z` -> `06:48:07Z`) | `GET .../actions/runs/52224965094/jobs` |
| Artifact `18028356892` (`precheck_reports`) | `7102` B, `expired=False` | `GET .../actions/runs/52224965094/artifacts` |
| Artifact `18026855335` (`gds_render`) | `16172464` B, `expired=False` | `GET .../actions/runs/52224965094/artifacts` |
| Artifact `18026096651` (`GDS_logs`) | `265650576` B, `expired=False` | `GET .../actions/runs/52224965094/artifacts` |
| Artifact `18025952400` (`github-pages-1`) | `20572356` B, `expired=False` | `GET .../actions/runs/52224965094/artifacts` |
| Artifact `18025941979` (`tt_submission`) | `13227434` B, `expired=False` | `GET .../actions/runs/52224965094/artifacts` |
| Artifact `18024949935` (`gatelevel_test_results`) | `5804554` B, `expired=False` | `GET .../actions/runs/52224965094/artifacts` |
| `tt-gds-action@ttihp27a` tag object / commit | `7ca937feb49c3311301b433a9f0ccb32a061ef17` -> `cb8b42247b1281559588339aa31dc0229e10a273` (`2026-12-23T19:43:28Z`) | `GET .../TinyTapeout/tt-gds-action/git/ref/tags/ttihp27a` |
| `tt-support-tools` `main` HEAD | `18d837117bb87eb958fb0bd8702b498aed1652f7` (`2026-12-23T19:45:45Z`) | `GET .../TinyTapeout/tt-support-tools/commits/main` |
| `librelane` default version | `3.1.0` | `tt-gds-action@ttihp27a/action.yml` line 29 |
| `ihp-sg13cmos5l` PDK commit SHA | `e73adb4045731ddec21634146d536380057f6a26` (`2026-11-10T16:13:39Z`) | `tt-gds-action@ttihp27a/precheck/action.yml` L47, `librelane@3.1.0/librelane/pdk_hashes.yaml`, `IHP-Open-PDK` API |
| `8x4` die & core area | Die `1724.16 × 710.64 µm` (`1,225,257.1 µm²`); Core `186` rows, `1718.40 × 703.08 µm` (`1,208,172.7 µm²`); `SPECIALNETS`: `VGND`, `VPWR` | `tt-support-tools@18d8371/tech/ihp-sg13cmos5l/def/tt_block_8x4_pgvdd.def` & `tile_sizes.yaml` |
| `sg13cmos5l_sram` | Symlink -> `../../ihp-sg13g2/libs.ref/sg13g2_sram` (30 LEF/GDS/CDL, 34 Verilog) | `IHP-Open-PDK@e73adb4/ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram` |
| `RM_IHPSG13_1P_256x16_c2_bm_bist` | `236.8 × 118.78 µm` (`28,127.1 µm²`), `Metal1–Metal4`, 109 pins, LEF PG pins `VDD!`/`VDDARRAY!`/`VSS!` (`Metal4`), `cell_rise` `4.9940–5.3030 ns` (slow), `2.9759–3.1758 ns` (typ), `1.8312–1.9569 ns` (fast), `min_pulse_width` `0.4 ns` | `IHP-Open-PDK@e73adb4/ihp-sg13g2/libs.ref/sg13g2_sram/{lef,lib,verilog}/RM_IHPSG13_1P_256x16_c2_bm_bist.*` |
| Repo file inventory | `src/` 7 files 1,729 L; `test/` 6 files 1,081 L; `sw/` 8 files 3,493 L; `programs/` 11 files 666 L; `docs/` 3 files 259 L; `.github/workflows/` 4 files 147 L | Python newline/byte counter on `v3-peak` |

## Pending / Blocked Items (NOT Verified — Do Not Cite as Passing or Measured)

| Item | Status | Reason |
| --- | --- | --- |
| Baseline `52224965094` stdcell count, sequential/FF count, area, util % | `PENDING / BLOCKED` | Artifact `18026096651` (`GDS_logs`) returned `HTTP 401: Unauthorized` |
| Baseline `52224965094` OpenSTA slow/typ/fast setup & hold WNS/TNS, Fmax | `PENDING / BLOCKED` | Artifact `18026096651` / logs returned `HTTP 401` / `HTTP 403` |
| Baseline `52224965094` wirelength, via count, max-slew/max-fanout warnings | `PENDING / BLOCKED` | Artifact `18026096651` / logs returned `HTTP 401` / `HTTP 403` |
| Baseline `52224965094` exact DRC/LVS/antenna report breakdown & SDF file list | `PENDING / BLOCKED` | Artifacts `18028356892` (`precheck_reports`) & `18026096651` returned `HTTP 401` |
| Baseline `52224965094` `gds_render.png` inspection | `PENDING / BLOCKED` | Artifact `18026855335` returned `HTTP 401`; Pages API returned `HTTP 404` |
| v2 `pytest` / `fuzz_lockstep` / `mutation_test` counts | `NOT RE-RUN IN PHASE 0` | Phase 0 is read-only audit; re-run or verify in Phase 1/3 |
| Exact `PDN_MACRO_CONNECTIONS` syntax for dual VDD pins (`VDD!` + `VDDARRAY!`) | `PENDING` | Confirm against LibreLane 3.1.0 OpenROAD PDN step in Phase 1 |
| All `v3-peak` formal proofs, RTL mutants, LVS/DRC/GDS probe, 3-PVT SDF | `NOT RUN` | Scheduled for Phase 3 |
