"""
Tests for Tool A: resolve_formation_name — Phase 10, Step 3 (RED).

Evidence-based name resolution over the RAW marker files (not OSDU). Returns empty for
terms with no source match — never a guess (spec R1, project RULE #1).

Ground truth (verified 2026-05-28): only 2 of 8 Volve wells penetrate Hugin —
15/9-17 (1 Top pick) and 15/9-F-11 B (7 Top picks) => pick_count 8.
"""

import pytest
from pathlib import Path

from app.formation_interval import resolve_formation_name, canonical_formation_name

VOLVE_BASE = Path("/Volumes/FATSO/VDS/Equinor/Volve")
MARKERS_DIR = VOLVE_BASE / "Fault_Well_Repo" / "Wells" / "Well_Markers"

pytestmark = pytest.mark.skipif(
    not MARKERS_DIR.exists(),
    reason="FATSO drive not mounted — Volve data not available",
)


class TestCanonicalName:
    def test_strips_top_suffix(self):
        assert canonical_formation_name("Hugin Fm. VOLVE Top") == "Hugin Fm. VOLVE"

    def test_strips_base_suffix(self):
        assert canonical_formation_name("Hugin Fm. VOLVE Base") == "Hugin Fm. VOLVE"

    def test_keeps_group_qualifier(self):
        assert canonical_formation_name("NORDLAND GP. Top") == "NORDLAND GP."

    def test_bare_horizon_unchanged(self):
        assert canonical_formation_name("Seabed") == "Seabed"


class TestResolveHugin:
    def test_hugin_resolves_to_two_wells(self):
        results = resolve_formation_name("Hugin", MARKERS_DIR)
        assert len(results) == 1
        cand = results[0]
        assert cand["canonical_name"] == "Hugin Fm. VOLVE"
        assert cand["wellbores"] == ["15/9-17", "15/9-F-11 B"]
        assert cand["pick_count"] == 8
        assert cand["match_type"] == "substring"

    def test_lowercase_variant(self):
        results = resolve_formation_name("hugin", MARKERS_DIR)
        assert len(results) == 1
        assert results[0]["canonical_name"] == "Hugin Fm. VOLVE"
        assert results[0]["wellbores"] == ["15/9-17", "15/9-F-11 B"]

    def test_uppercase_variant(self):
        results = resolve_formation_name("HUGIN", MARKERS_DIR)
        assert len(results) == 1
        assert results[0]["canonical_name"] == "Hugin Fm. VOLVE"

    def test_exact_match_type(self):
        results = resolve_formation_name("Hugin Fm. VOLVE", MARKERS_DIR)
        assert len(results) == 1
        assert results[0]["match_type"] == "exact"


class TestAbsentTerm:
    def test_absent_term_returns_empty(self):
        # Brent is a real North Sea formation but is NOT in the Volve markers.
        assert resolve_formation_name("Brent", MARKERS_DIR) == []

    def test_gibberish_returns_empty(self):
        assert resolve_formation_name("zzznotaformation", MARKERS_DIR) == []


class TestSingleWellFormation:
    def test_smith_bank_only_15_9_17(self):
        """Smith Bank is picked in 15/9-17 (the deepest marker there)."""
        results = resolve_formation_name("Smith Bank", MARKERS_DIR)
        assert len(results) >= 1
        wells = results[0]["wellbores"]
        assert "15/9-17" in wells
