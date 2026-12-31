"""Tests for v4-crown killer tools: Tape-Teach (capture->synth->hot-swap) & Wave2Lane."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sw.tape_teach import run_tape_teach
from sw.wave2lane import compile_wavedrom

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "seed",
    [
        879826646236892377,
        42,
        20270118,
        0xC0FFEE1234,
        0x51A7BEEF,
    ],
)
def test_tape_teach_blind_capture_synth_and_hotswap(seed: int):
    res = run_tape_teach(seed)
    assert res["status"] == "PASS", res
    assert res["exact_bits_recovered"] is True
    assert res["pdlcc_status"] == "PROVED_WCET_OK"
    assert res["corrupt_frame_stayed_silent"] is True
    assert res["l0_max_jitter_cycles"] == 0


@pytest.mark.parametrize(
    "fname",
    ["uart_8n1_0xA3.json", "spi_mode0_burst.json", "ws2812_grb_pulse.json"],
)
def test_wave2lane_round_trip_examples(fname: str):
    spec = json.loads((ROOT / "examples" / "wavedrom" / fname).read_text(encoding="utf-8"))
    res = compile_wavedrom(spec)
    assert res.round_trip_pass is True, f"{fname}: {res.expected_waves} vs {res.recorded_waves}"


def test_wave2lane_one_char_edit_sensitivity():
    base = json.loads((ROOT / "examples" / "wavedrom" / "uart_8n1_0xA3.json").read_text(encoding="utf-8"))
    edited = json.loads(json.dumps(base))
    edited["signal"][0]["wave"] = "101000010101"  # flip slot 3: 1 -> 0
    r0 = compile_wavedrom(base)
    r1 = compile_wavedrom(edited)
    assert r0.round_trip_pass and r1.round_trip_pass
    assert r0.recorded_waves["TXD"] != r1.recorded_waves["TXD"]
    diffs = [i for i, (a, b) in enumerate(zip(r0.recorded_waves["TXD"], r1.recorded_waves["TXD"])) if a != b]
    assert diffs == [3]
