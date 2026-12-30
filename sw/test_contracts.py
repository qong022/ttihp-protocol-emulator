"""Contract guard tests ensuring info.yaml, RTL, docs, and Python constants never drift."""

from __future__ import annotations

from pathlib import Path
import re

from sw.asm import CHIP_ID_V3, IMEM_DEPTH, MAGIC_ID_V3

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_info_yaml_lists_every_src_verilog_file():
    info_text = (REPO_ROOT / "info.yaml").read_text(encoding="utf-8")
    src_files = sorted(p.name for p in (REPO_ROOT / "src").glob("*.v"))
    assert len(src_files) >= 9
    for vf in src_files:
        assert f'"{vf}"' in info_text, f"Missing {vf} in info.yaml"


def test_test_makefile_matches_src_verilog_files():
    mk_text = (REPO_ROOT / "test" / "Makefile").read_text(encoding="utf-8")
    for p in sorted((REPO_ROOT / "src").glob("*.v")):
        assert p.name in mk_text, f"Missing {p.name} in test/Makefile"


def test_rtl_chip_id_magic_and_crc_residuals_match_python():
    top = (REPO_ROOT / "src" / "tt_um_sajitgazula_protocol_emu.v").read_text(encoding="utf-8")
    lane = (REPO_ROOT / "src" / "protocol_lane.v").read_text(encoding="utf-8")
    assert f"4'h3: rd_page0 = 8'h{CHIP_ID_V3:02X};" in top
    magic_bytes = [(MAGIC_ID_V3 >> s) & 0xFF for s in (24, 16, 8, 0)]
    for i, b in enumerate(magic_bytes):
        assert f"4'h{8 + i:X}: rd_page3 = 8'h{b:02X};" in top
    assert "32'hDEBB20E3" in lane
    assert "16'hB001" in lane
    assert "5'h06" in lane
    assert IMEM_DEPTH == 512


def test_src_config_json_dual_vdd_and_sram_macros():
    import json
    cfg = json.loads((REPO_ROOT / "src" / "config.json").read_text(encoding="utf-8"))
    assert cfg["CLOCK_PERIOD"] in (16.67, 20.0)
    assert "RM_IHPSG13_1P_512x16_c2_bm_bist" in cfg["MACROS"]
    assert "RM_IHPSG13_1P_256x16_c2_bm_bist" in cfg["MACROS"]
    assert cfg["GRT_ALLOW_CONGESTION"] in (0, 1)
    assert cfg["PL_TARGET_DENSITY_PCT"] <= 50
    conns = "\n".join(cfg["PDN_MACRO_CONNECTIONS"])
    for inst in ("u_sram_l0", "u_sram_l1", "u_sram_tape"):
        assert f"{inst} VPWR VGND VDD! VSS!" in conns
        assert f"{inst} VPWR VGND VDDARRAY! VSS!" in conns


def test_no_sorry_in_lean_proofs():
    lean_dir = REPO_ROOT / "lean"
    files = list(lean_dir.glob("*.lean")) + list((lean_dir / "ProtocolProofs").glob("*.lean"))
    assert len(files) >= 5
    for f in files:
        if f.name == "lakefile.lean":
            continue
        text = f.read_text(encoding="utf-8")
        code_lines = [ln.split("--", 1)[0] for ln in text.splitlines()]
        code_only = "\n".join(code_lines)
        assert re.search(r"\bsorry\b", code_only) is None, f"Found 'sorry' in {f}"


def test_all_10_formal_sby_have_prove_or_bmc_and_cover():
    formal_dir = REPO_ROOT / "formal"
    sbys = sorted(formal_dir.glob("*.sby"))
    assert len(sbys) == 10
    for sby in sbys:
        txt = sby.read_text(encoding="utf-8")
        assert "cover" in txt, f"{sby.name} missing cover task"
        assert ("mode bmc" in txt or "mode prove" in txt), f"{sby.name} missing proof/bmc mode"


def test_open_drain_reset_clamp_present_in_rtl():
    xb = (REPO_ROOT / "src" / "pin_crossbar.v").read_text(encoding="utf-8")
    assert "assign uio_oe  = pad_oe & {8{rst_n & rst_sync2}};" in xb
    assert "next_pad_out[i] = 1'b0;" in xb
