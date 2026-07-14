"""
Tests for the checkshot MD->TWT bridge — Phase 10, Step 2 (RED).

Builds a monotonic MD->TWT mapping from a real Volve checkshot file and interpolates.
Per spec R2, TWT is derived from checkshots (not the unverified marker 4th column), with
NO extrapolation outside the checkshot's MD range.

Ground truth from 15_9_17_Checkshot.txt (verified 2026-05-28):
    Seabed         MD 108.00    TWT 0
    Draupne Top    MD 2712.00   TWT 2464.53
    Hugin Top      MD 2715.25   TWT 2466.33
    Smith Bank Top MD 2870.79   TWT 2563.10   (deepest knot)
Duplicate-MD knots exist (e.g. MD 2486.50 and MD 2717.50) and must be handled.
"""

import pytest
from pathlib import Path

from app.well_data_parser import parse_checkshots
from app.formation_interval import build_md_to_twt, CheckshotTWT

VOLVE_BASE = Path("/Volumes/FATSO/VDS/Equinor/Volve")
CHECKSHOTS_DIR = VOLVE_BASE / "Fault_Well_Repo" / "Wells" / "Well_Checkshots"
CS_15_9_17 = CHECKSHOTS_DIR / "15_9_17_Checkshot.txt"

pytestmark = pytest.mark.skipif(
    not CS_15_9_17.exists(),
    reason="FATSO drive not mounted — Volve data not available",
)


class TestBuildFromCheckshotFile:
    def test_build_returns_mapping(self):
        m = build_md_to_twt(CS_15_9_17)
        assert isinstance(m, CheckshotTWT)

    def test_twt_at_knot_seabed(self):
        m = build_md_to_twt(CS_15_9_17)
        assert m.twt_at(108.00) == pytest.approx(0.0, abs=0.01)

    def test_twt_at_knot_hugin_top(self):
        m = build_md_to_twt(CS_15_9_17)
        assert m.twt_at(2715.25) == pytest.approx(2466.33, abs=0.01)

    def test_twt_at_deepest_knot(self):
        m = build_md_to_twt(CS_15_9_17)
        assert m.twt_at(2870.79) == pytest.approx(2563.10, abs=0.01)


class TestInterpolation:
    def test_linear_interp_between_knots(self):
        """Midpoint of Draupne (2712.00 -> 2464.53) and Hugin Top (2715.25 -> 2466.33)."""
        m = build_md_to_twt(CS_15_9_17)
        md = (2712.00 + 2715.25) / 2.0
        expected = (2464.53 + 2466.33) / 2.0  # 2465.43
        assert m.twt_at(md) == pytest.approx(expected, abs=0.01)

    def test_duplicate_md_knots_handled(self):
        """MD 2486.50 appears twice (SHETLAND + Ekofisk), both TWT 2353.33."""
        m = build_md_to_twt(CS_15_9_17)
        assert m.twt_at(2486.50) == pytest.approx(2353.33, abs=0.01)


class TestNoExtrapolation:
    def test_above_range_returns_none(self):
        m = build_md_to_twt(CS_15_9_17)
        assert m.twt_at(50.0) is None      # shallower than seabed knot (108)

    def test_below_range_returns_none(self):
        m = build_md_to_twt(CS_15_9_17)
        assert m.twt_at(5000.0) is None     # deeper than deepest knot (2870.79)


class TestFromEntries:
    def test_build_from_parsed_entries(self):
        entries = parse_checkshots(CS_15_9_17)
        m = CheckshotTWT.from_entries(entries)
        assert m.twt_at(2715.25) == pytest.approx(2466.33, abs=0.01)

    def test_insufficient_knots_returns_none(self):
        m = CheckshotTWT.from_entries([])
        assert m.twt_at(2715.25) is None
