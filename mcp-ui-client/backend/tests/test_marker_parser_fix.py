"""
Regression tests for the marker/checkshot parser fix — Phase 10, Step 1 (RED).

The old `_parse_marker_line` used fixed-width slicing (`formation = line[27:68]`).
`15_9_17_Marker.txt` is shifted ~2 columns, so formation names lost their first
2 chars AND leaked the occurrence digit (e.g. "Hugin Fm. VOLVE Top" -> "gin Fm. VOLVE Top 1",
"Seabed" -> "abed 1"). The `NR`/`FP` pick-quality flags were silently discarded and the
occurrence was parsed but mis-attributed on shifted files.

These tests assert against the REAL Volve source files (no synthetic data). They MUST fail
against the fixed-width parser and pass once robust field parsing is in place.

Ground truth (verified 2026-05-28) is encoded here because these are regression assertions
about real data — the parser code itself stays generic.
"""

import re
import pytest
from pathlib import Path

from app.well_data_parser import parse_formation_markers, FormationMarker

VOLVE_BASE = Path("/Volumes/FATSO/VDS/Equinor/Volve")
MARKERS_DIR = VOLVE_BASE / "Fault_Well_Repo" / "Wells" / "Well_Markers"

pytestmark = pytest.mark.skipif(
    not MARKERS_DIR.exists(),
    reason="FATSO drive not mounted — Volve data not available",
)

# The shifted file that exposed the bug.
F_15_9_17 = MARKERS_DIR / "15_9_17_Marker.txt"
F_F11B = MARKERS_DIR / "15_9_F_11_B_Marker.txt"

# Exact formation names present in 15_9_17_Marker.txt, in file order.
EXPECTED_15_9_17 = [
    "Seabed",
    "NORDLAND GP. Top",
    "Utsira Fm. Top",
    "HORDALAND GP. Top",
    "Ty Fm. Top",
    "SHETLAND GP. Top",
    "Ekofisk Fm. Top",
    "Hod Fm. Top",
    "Draupne Fm. Top",
    "Hugin Fm. VOLVE Top",
    "Hugin Fm. VOLVE Base",
    "Skagerrak Fm. Top",
    "Smith Bank Fm. Top",
]


class TestShiftedFileParsesIntact:
    """15_9_17 is the column-shifted file the old parser corrupted."""

    def test_hugin_top_parses_intact(self):
        markers = parse_formation_markers(F_15_9_17)
        hugin_tops = [m for m in markers if m.formation_name == "Hugin Fm. VOLVE Top"]
        assert len(hugin_tops) == 1, (
            f"Expected exactly one intact 'Hugin Fm. VOLVE Top'; "
            f"got names {[m.formation_name for m in markers if 'ugin' in m.formation_name.lower()]}"
        )
        top = hugin_tops[0]
        assert top.occurrence == 1
        assert abs(top.md - 2715.25) < 0.01
        assert abs(top.tvdss - (-2693.03)) < 0.01

    def test_hugin_base_parses_intact(self):
        markers = parse_formation_markers(F_15_9_17)
        bases = [m for m in markers if m.formation_name == "Hugin Fm. VOLVE Base"]
        assert len(bases) == 1
        base = bases[0]
        assert abs(base.md - 2717.50) < 0.01
        assert abs(base.tvdss - (-2695.28)) < 0.01

    def test_seabed_not_truncated(self):
        """The bug rendered 'Seabed' as 'abed 1'."""
        markers = parse_formation_markers(F_15_9_17)
        names = [m.formation_name for m in markers]
        assert "Seabed" in names, f"'Seabed' truncated/missing: {names}"

    def test_exact_formation_set(self):
        markers = parse_formation_markers(F_15_9_17)
        assert [m.formation_name for m in markers] == EXPECTED_15_9_17


class TestFlagsAndOccurrenceCaptured:
    """F-11 B has a flag column (NL/FO/NR/FP) and 7 Hugin occurrences."""

    def test_hugin_base_occ1_has_nr_flag(self):
        markers = parse_formation_markers(F_F11B)
        bases = [m for m in markers if m.formation_name == "Hugin Fm. VOLVE Base"
                 and m.occurrence == 1]
        assert len(bases) == 1
        assert "NR" in bases[0].flags, f"NR flag not captured: {bases[0].flags}"

    def test_hugin_top_fault_pick_flag(self):
        markers = parse_formation_markers(F_F11B)
        # occurrence 2 Hugin Top is a fault pick (FP) at MD 3809.50
        fp_tops = [m for m in markers if m.formation_name == "Hugin Fm. VOLVE Top"
                   and "FP" in m.flags]
        assert len(fp_tops) >= 1, "No FP (fault pick) flag captured on any Hugin Top"

    def test_seven_hugin_top_occurrences(self):
        markers = parse_formation_markers(F_F11B)
        tops = [m for m in markers if m.formation_name == "Hugin Fm. VOLVE Top"]
        occs = sorted(m.occurrence for m in tops)
        assert occs == [1, 2, 3, 4, 5, 6, 7], f"Hugin Top occurrences wrong: {occs}"

    def test_seven_hugin_base_occurrences(self):
        markers = parse_formation_markers(F_F11B)
        bases = [m for m in markers if m.formation_name == "Hugin Fm. VOLVE Base"]
        occs = sorted(m.occurrence for m in bases)
        assert occs == [1, 2, 3, 4, 5, 6, 7], f"Hugin Base occurrences wrong: {occs}"


class TestNoTruncatedNamesAcrossAllFiles:
    """Guard: zero truncated/leaked names in any of the 8 marker files."""

    def test_all_files_clean_names(self):
        files = sorted(MARKERS_DIR.glob("*_Marker.txt"))
        assert len(files) == 8
        for f in files:
            markers = parse_formation_markers(f)
            assert markers, f"No markers parsed from {f.name}"
            for m in markers:
                # Real formation names start uppercase; truncation produced
                # lowercase fragments like "gin..." / "abed...".
                assert m.formation_name[:1].isupper(), \
                    f"{f.name}: truncated name '{m.formation_name}'"
                # A leaked occurrence digit shows up as a trailing integer.
                assert not re.search(r"\s\d+$", m.formation_name), \
                    f"{f.name}: leaked occurrence in '{m.formation_name}'"
                assert m.formation_name == m.formation_name.strip()
