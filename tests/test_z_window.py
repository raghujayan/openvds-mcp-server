"""
Tests for the Z-window domain guard — Phase 10, Step 6 (RED).

resolve_z_window_for_axis() maps a formation interval to a VDS Z-window in the VDS's OWN
sample-axis units, derived from metadata — never guessing. It refuses to crop when the
interval's domain doesn't match the VDS (e.g. feeding depth metres into a time-domain VDS),
which would otherwise produce a wrong-but-plausible crop (a data-integrity hazard).

Pure logic, no openvds dependency.
"""

import pytest

from src.z_window import resolve_z_window_for_axis


class TestTimeDomain:
    def test_uses_twt_bounds(self):
        r = resolve_z_window_for_axis(
            "Time", "ms", 0.0, 4000.0,
            twt_bounds=(2466.33, 2467.71), tvdss_bounds=(-2693.03, -2695.28),
        )
        assert r["domain"] == "time"
        assert r["z_min"] == pytest.approx(2466.33, abs=0.01)
        assert r["z_max"] == pytest.approx(2467.71, abs=0.01)
        assert r["convention"] == "as-is"
        assert r["clamped"] is False

    def test_missing_twt_bounds_errors(self):
        r = resolve_z_window_for_axis(
            "Time", "ms", 0.0, 4000.0,
            twt_bounds=None, tvdss_bounds=(-2693.0, -2695.0),
        )
        assert "error" in r

    def test_window_outside_axis_errors(self):
        r = resolve_z_window_for_axis(
            "Time", "ms", 0.0, 4000.0, twt_bounds=(5000.0, 6000.0),
        )
        assert "error" in r

    def test_partial_overlap_is_clamped(self):
        r = resolve_z_window_for_axis(
            "Time", "ms", 0.0, 4000.0, twt_bounds=(3900.0, 4200.0),
        )
        assert r["z_max"] == pytest.approx(4000.0, abs=0.01)
        assert r["clamped"] is True

    def test_bounds_get_ordered(self):
        r = resolve_z_window_for_axis(
            "TWT", "ms", 0.0, 4000.0, twt_bounds=(2600.0, 2400.0),  # reversed
        )
        assert r["z_min"] == pytest.approx(2400.0)
        assert r["z_max"] == pytest.approx(2600.0)


class TestDepthDomain:
    def test_sign_flips_tvdss_to_positive_depth_axis(self):
        """TVDSS is negative-down; a positive-down depth axis needs a sign flip,
        derived by testing overlap against the axis range — not hardcoded."""
        r = resolve_z_window_for_axis(
            "Depth", "m", 0.0, 5000.0,
            twt_bounds=None, tvdss_bounds=(-2693.03, -2695.28),
        )
        assert r["domain"] == "depth"
        assert r["convention"] == "sign-flipped"
        assert r["z_min"] == pytest.approx(2693.03, abs=0.01)
        assert r["z_max"] == pytest.approx(2695.28, abs=0.01)

    def test_as_is_when_axis_already_matches(self):
        r = resolve_z_window_for_axis(
            "TVDSS", "m", -3000.0, 0.0, tvdss_bounds=(-2693.03, -2695.28),
        )
        assert r["domain"] == "depth"
        assert r["convention"] == "as-is"
        assert r["z_min"] == pytest.approx(-2695.28, abs=0.01)

    def test_missing_tvdss_bounds_errors(self):
        r = resolve_z_window_for_axis("Depth", "m", 0.0, 5000.0, tvdss_bounds=None)
        assert "error" in r


class TestDomainDetection:
    def test_unknown_domain_errors(self):
        r = resolve_z_window_for_axis(
            "Mystery", "widgets", 0.0, 100.0, twt_bounds=(10.0, 20.0),
        )
        assert "error" in r
