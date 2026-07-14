"""
Tests for Tool B: get_formation_interval — Phase 10, Step 4 (RED).

Pairs Top/Base picks by (formation, occurrence) into provenance-tagged intervals with
MD/TVDSS/TWT. TWT comes from the checkshot bridge (spec R2). Inverted pairs are kept and
flagged, never silently fixed (spec R4). Null base when the well bottoms in-unit or no
explicit Base pick exists (spec R5). Empty for non-penetrating wells / absent formations.

Ground truth (verified 2026-05-28):
  15/9-17  Hugin: Top MD 2715.25 (TVDSS -2693.03, line 10), Base MD 2717.50 (TVDSS -2695.28).
                  ~2.25 m thick. Checkshot TWT: top 2466.33, base 2467.71.
  15/9-F-11 B Hugin: 7 occurrences; Base MDs [3539,3539,3900,3900,4108,4108,4732];
                  even occurrences are geologically inverted (base shallower than top).
"""

import pytest
from pathlib import Path

from app.formation_interval import get_formation_interval, FormationInterval, FormationPick

VOLVE_BASE = Path("/Volumes/FATSO/VDS/Equinor/Volve")
MARKERS_DIR = VOLVE_BASE / "Fault_Well_Repo" / "Wells" / "Well_Markers"

pytestmark = pytest.mark.skipif(
    not MARKERS_DIR.exists(),
    reason="FATSO drive not mounted — Volve data not available",
)


class TestThinIntervalSingleWell:
    """15/9-17 Hugin — one clean ~2.25 m interval."""

    def _hugin(self):
        return get_formation_interval("Hugin", "15/9-17", MARKERS_DIR)

    def test_single_interval(self):
        ivs = self._hugin()
        assert len(ivs) == 1
        assert isinstance(ivs[0], FormationInterval)

    def test_canonical_and_wellbore(self):
        iv = self._hugin()[0]
        assert iv.formation_canonical == "Hugin Fm. VOLVE"
        assert iv.wellbore == "15/9-17"
        assert iv.occurrence == 1

    def test_top_and_base_depths(self):
        iv = self._hugin()[0]
        assert isinstance(iv.top, FormationPick)
        assert iv.top.md == pytest.approx(2715.25, abs=0.01)
        assert iv.top.tvdss == pytest.approx(-2693.03, abs=0.01)
        assert iv.base is not None
        assert iv.base.md == pytest.approx(2717.50, abs=0.01)
        assert iv.base.tvdss == pytest.approx(-2695.28, abs=0.01)

    def test_thickness(self):
        iv = self._hugin()[0]
        assert iv.thickness_md == pytest.approx(2.25, abs=0.01)
        assert iv.thickness_tvdss == pytest.approx(-2.25, abs=0.01)
        assert iv.is_inverted is False
        assert iv.base_is_null is False

    def test_twt_from_checkshot(self):
        iv = self._hugin()[0]
        assert iv.top.twt == pytest.approx(2466.33, abs=0.01)
        assert iv.base.twt == pytest.approx(2467.71, abs=0.01)

    def test_provenance(self):
        iv = self._hugin()[0]
        assert iv.source_type == "marker_file"
        assert iv.source_file.endswith("15_9_17_Marker.txt")
        assert iv.top.source_line == 10  # Hugin Top is line 10 in the file


class TestFaultedWell:
    """15/9-F-11 B Hugin — 7 faulted occurrences, dup base depths, inverted evens."""

    def _hugin(self):
        return get_formation_interval("Hugin", "15/9-F-11 B", MARKERS_DIR)

    def test_seven_occurrences(self):
        ivs = self._hugin()
        assert [iv.occurrence for iv in ivs] == [1, 2, 3, 4, 5, 6, 7]

    def test_duplicate_base_depths_preserved(self):
        ivs = self._hugin()
        base_mds = [round(iv.base.md, 1) for iv in ivs]
        assert base_mds == [3539.0, 3539.0, 3900.0, 3900.0, 4108.0, 4108.0, 4732.0]

    def test_even_occurrences_inverted(self):
        ivs = {iv.occurrence: iv for iv in self._hugin()}
        assert ivs[2].is_inverted is True
        assert ivs[4].is_inverted is True
        assert ivs[6].is_inverted is True
        assert ivs[1].is_inverted is False
        assert ivs[3].is_inverted is False

    def test_flags_captured(self):
        ivs = {iv.occurrence: iv for iv in self._hugin()}
        assert "NR" in ivs[1].base.flags
        assert ivs[1].base.not_reached is True
        assert "FP" in ivs[2].top.flags
        assert ivs[2].top.is_fault_pick is True


class TestNullBase:
    """A Top-only formation yields a null base (spec R5)."""

    def test_draupne_null_base(self):
        ivs = get_formation_interval("Draupne", "15/9-17", MARKERS_DIR)
        assert len(ivs) >= 1
        iv = ivs[0]
        assert iv.base is None
        assert iv.base_is_null is True
        assert iv.thickness_md is None
        assert iv.thickness_tvdss is None


class TestEmptyResults:
    def test_non_penetrating_well(self):
        # 15/9-4 does not penetrate Hugin.
        assert get_formation_interval("Hugin", "15/9-4", MARKERS_DIR) == []

    def test_absent_formation(self):
        assert get_formation_interval("Brent", None, MARKERS_DIR) == []


class TestAllPenetratingWells:
    def test_both_wells_returned(self):
        ivs = get_formation_interval("Hugin", None, MARKERS_DIR)
        wells = {iv.wellbore for iv in ivs}
        assert wells == {"15/9-17", "15/9-F-11 B"}
        assert len(ivs) == 8  # 1 (15/9-17) + 7 (F-11 B)
