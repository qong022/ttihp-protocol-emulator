"""Unit tests for Stage 2: sw/lct.py prover, sw/margin.py shmoo, sw/pdlcc.py compiler."""

from __future__ import annotations

from pathlib import Path

import pytest

from sw.lct import LIBRARY, LctTable, custom_table_status, pack_rx, pack_tx, prove_lct
from sw.margin import run_all_sweeps
from sw.pdlcc import PdlCompileError, compile_pdl

PROGRAMS_DIR = Path(__file__).resolve().parent.parent / "programs"


def test_lct_all_8_library_tables_proved():
    assert len(LIBRARY) == 8
    for name, tbl in LIBRARY.items():
        r = prove_lct(tbl)
        assert r.proved is True, f"LCT proof failed for {name}: {r.failure_reason}"
        assert r.label == "PROVED"
    assert LIBRARY["usb_ls_nrzi_stuff"].name == "usb_ls_nrzi_stuff"
    assert prove_lct(LIBRARY["manchester"]).max_edge_free_run == 2
    assert prove_lct(LIBRARY["usb_ls_nrzi_stuff"]).max_edge_free_run == 7
    assert prove_lct(LIBRARY["can_stuff"]).max_edge_free_run == 5
    assert prove_lct(LIBRARY["hdlc"]).max_edge_free_run == 6
    assert prove_lct(LIBRARY["nrz"]).max_edge_free_run is None


def test_lct_catches_broken_custom_table_and_labels_unproved():
    broken = LctTable(
        name="broken_inv",
        description="Intentionally broken table",
        tx_lut=[pack_tx(0, 1 - sym, 0, False, True) for _ in range(16) for sym in (0, 1)],
        rx_lut=[pack_rx(0, sym, True, False) for _ in range(16) for sym in (0, 1)],
        provenance="custom",
    )
    assert custom_table_status(broken) == "tested, not proved"
    r = prove_lct(broken, is_custom=True)
    assert r.proved is False
    assert r.label == "FAILED_PROOF"


def test_margin_shmoo_600_plus_points(tmp_path: Path):
    res = run_all_sweeps(assets_dir=tmp_path / "assets", out_json=tmp_path / "shmoo.json")
    assert res["total_points"] >= 600
    for proto, stats in res["protocols"].items():
        assert stats["agreement_pct"] >= 90.0, f"{proto} analytical mismatch: {stats}"
        assert (tmp_path / "assets" / f"shmoo_{proto}.svg").is_file()


@pytest.mark.parametrize(
    "pdl_name",
    [
        "uart_tx.pdl",
        "ws2812_bit.pdl",
        "eth_10baset.pdl",
        "spi_mode0.pdl",
        "can_bit.pdl",
        "usb_ls_bit.pdl",
    ],
)
def test_pdlcc_compiles_all_6_protocol_specs(pdl_name: str):
    path = PROGRAMS_DIR / pdl_name
    res = compile_pdl(path.read_text(encoding="utf-8"), name=pdl_name)
    assert res.certificate["status"] == "PROVED_WCET_OK"
    assert res.word_count >= 1
    for b in res.certificate["budgets"]:
        assert b["verdict"] == "ACCEPTED"
        assert b["wcet_cycles"] <= b["budget_cycles"]


@pytest.mark.parametrize(
    "code, bad_src",
    [
        ("E101", "bogus_statement 123\n"),
        ("E102", "clk 0\nbit 4 cycles 1\n"),
        ("E103", "@point a\nbit 2 cycles 1\n@budget bad: a.enter -> missing.enter <= 4 cycles\n"),
        ("E104", "@point dup\n@point dup\n"),
        ("E105", "@point a\nwait_unbounded 1, in0, edge\n@point b\n@budget w: a.enter -> b.enter <= 10 cycles\n"),
        ("E106", "@point a\nbit 20 cycles 1\n@point b\n@budget tight: a.enter -> b.enter <= 10 cycles\n"),
        ("E107", "side_set val 0x1 1 9 cycles\n"),
        ("E108", "\n".join(["emit NOP"] * 513) + "\n"),
        ("E109", "lct nonexistent_table\n"),
        ("E110", "@point a\nbit 2 cycles 1\n@point b\n@budget rev: b.enter -> a.enter <= 10 cycles\n"),
    ],
)
def test_pdlcc_rejects_all_e101_to_e110_negative_controls(code: str, bad_src: str):
    with pytest.raises(PdlCompileError) as exc_info:
        compile_pdl(bad_src, name=f"neg_{code}.pdl")
    assert exc_info.value.code == code
