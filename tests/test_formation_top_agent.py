"""
Tests for FormationTopAgent — multi-curve formation top confirmation.

Tests the pure-array method (confirm_formation_tops) to validate the algorithm
without VDS or OSDU dependency. System tests with real OSDU data are in
test_well_tie_system.py.
"""

import numpy as np
import pytest


class TestFormationTopConfirmation:
    """Test gradient-based formation top confirmation."""

    def _make_agent(self):
        from src.compute_agents.formation_top_agent import FormationTopAgent
        return FormationTopAgent(vds_client=None)

    # --- Test 1: Step function detected as confirming ---

    def test_step_function_confirms_pick(self):
        """GR step at 1000m → detected as confirming curve."""
        agent = self._make_agent()

        n = 2000
        depth = np.arange(n) * 0.1524 + 500.0  # 500m to ~804m, 6-inch sampling

        # GR with a sharp step at 700m
        gr = np.full(n, 30.0)  # clean sand above
        step_idx = np.searchsorted(depth, 700.0)
        gr[step_idx:] = 120.0  # shale below

        formation_tops = [{"name": "Top Shale", "md": 700.0}]
        log_curves = {"DEPTH": depth.tolist(), "GR": gr.tolist()}

        result = agent.confirm_formation_tops(
            formation_tops=formation_tops,
            log_curves=log_curves,
            window_m=5.0,
        )

        assert len(result) == 1
        assert result[0]["name"] == "Top Shale"
        assert result[0]["num_confirming_curves"] >= 1
        assert "GR" in result[0]["confirming_curves"]

    # --- Test 2: Smooth curve does NOT confirm ---

    def test_smooth_curve_does_not_confirm(self):
        """Smooth, featureless GR → not confirming at any depth."""
        agent = self._make_agent()

        n = 2000
        depth = np.arange(n) * 0.1524 + 500.0

        # Constant GR everywhere
        gr = np.full(n, 60.0)

        formation_tops = [{"name": "Phantom Marker", "md": 700.0}]
        log_curves = {"DEPTH": depth.tolist(), "GR": gr.tolist()}

        result = agent.confirm_formation_tops(
            formation_tops=formation_tops,
            log_curves=log_curves,
            window_m=5.0,
        )

        assert len(result) == 1
        assert result[0]["num_confirming_curves"] == 0
        assert result[0]["confirming_curves"] == []

    # --- Test 3: Multiple curves, some confirm, some don't ---

    def test_multi_curve_partial_confirmation(self):
        """3 curves confirm (GR, RHOB, DT), 1 doesn't (NPHI) → num_confirming = 3."""
        agent = self._make_agent()

        n = 2000
        depth = np.arange(n) * 0.1524 + 500.0
        pick_depth = 700.0
        step_idx = np.searchsorted(depth, pick_depth)

        # GR: step from 30 to 120 (confirms)
        gr = np.full(n, 30.0)
        gr[step_idx:] = 120.0

        # RHOB: step from 2.2 to 2.6 (confirms)
        rhob = np.full(n, 2.2)
        rhob[step_idx:] = 2.6

        # DT: step from 90 to 140 (confirms)
        dt = np.full(n, 90.0)
        dt[step_idx:] = 140.0

        # NPHI: constant (does NOT confirm)
        nphi = np.full(n, 0.15)

        formation_tops = [{"name": "Top Layer", "md": pick_depth}]
        log_curves = {
            "DEPTH": depth.tolist(),
            "GR": gr.tolist(),
            "RHOB": rhob.tolist(),
            "DT": dt.tolist(),
            "NPHI": nphi.tolist(),
        }

        result = agent.confirm_formation_tops(
            formation_tops=formation_tops,
            log_curves=log_curves,
            window_m=5.0,
        )

        assert result[0]["num_confirming_curves"] == 3
        assert result[0]["total_curves_checked"] == 4
        assert set(result[0]["confirming_curves"]) == {"GR", "RHOB", "DT"}

    # --- Test 4: Pick depth outside log range ---

    def test_pick_outside_log_range_zero_confirming(self):
        """Formation top MD outside the log depth range → 0 confirming, no crash."""
        agent = self._make_agent()

        n = 1000
        depth = np.arange(n) * 0.1524 + 500.0  # 500m to ~652m

        gr = np.full(n, 60.0)

        # Pick at 2000m — way beyond log range
        formation_tops = [{"name": "Deep Marker", "md": 2000.0}]
        log_curves = {"DEPTH": depth.tolist(), "GR": gr.tolist()}

        result = agent.confirm_formation_tops(
            formation_tops=formation_tops,
            log_curves=log_curves,
            window_m=5.0,
        )

        assert len(result) == 1
        assert result[0]["num_confirming_curves"] == 0

    # --- Test 5: Multiple formation tops ---

    def test_multiple_formation_tops(self):
        """Two formation tops, one with character change, one without."""
        agent = self._make_agent()

        n = 4000
        depth = np.arange(n) * 0.1524 + 500.0

        # GR: step at 600m, nothing at 700m
        gr = np.full(n, 60.0)
        step_idx = np.searchsorted(depth, 600.0)
        gr[step_idx:] = 120.0  # step at 600m, stays at 120 through 700m

        formation_tops = [
            {"name": "Top A", "md": 600.0},
            {"name": "Top B", "md": 700.0},
        ]
        log_curves = {"DEPTH": depth.tolist(), "GR": gr.tolist()}

        result = agent.confirm_formation_tops(
            formation_tops=formation_tops,
            log_curves=log_curves,
            window_m=5.0,
        )

        assert len(result) == 2
        # Top A should be confirmed (step there)
        top_a = next(r for r in result if r["name"] == "Top A")
        assert top_a["num_confirming_curves"] >= 1

        # Top B should NOT be confirmed (no character change at 700m)
        top_b = next(r for r in result if r["name"] == "Top B")
        assert top_b["num_confirming_curves"] == 0

    # --- Test 6: Output structure ---

    def test_output_structure(self):
        """Result dicts have all required keys."""
        agent = self._make_agent()

        n = 1000
        depth = np.arange(n) * 0.1524 + 500.0
        gr = np.full(n, 60.0)

        formation_tops = [{"name": "Marker", "md": 600.0}]
        log_curves = {"DEPTH": depth.tolist(), "GR": gr.tolist()}

        result = agent.confirm_formation_tops(
            formation_tops=formation_tops,
            log_curves=log_curves,
        )

        required_keys = [
            "name", "md", "num_confirming_curves",
            "pick_method", "confirming_curves", "total_curves_checked",
        ]
        for key in required_keys:
            assert key in result[0], f"Missing required key: {key}"

        assert isinstance(result[0]["num_confirming_curves"], int)
        assert isinstance(result[0]["confirming_curves"], list)
        assert isinstance(result[0]["pick_method"], str)

    # --- Test 7: Gradual change (not a step) ---

    def test_gradual_change_confirms_if_steep_enough(self):
        """A ramp over 2m (steep gradient) should still confirm."""
        agent = self._make_agent()

        n = 2000
        depth = np.arange(n) * 0.1524 + 500.0
        pick_depth = 700.0

        # GR: ramp from 30 to 120 over 2m around pick
        gr = np.full(n, 30.0)
        ramp_start = np.searchsorted(depth, pick_depth - 1.0)
        ramp_end = np.searchsorted(depth, pick_depth + 1.0)
        gr[ramp_start:ramp_end] = np.linspace(30.0, 120.0, ramp_end - ramp_start)
        gr[ramp_end:] = 120.0

        formation_tops = [{"name": "Steep Ramp", "md": pick_depth}]
        log_curves = {"DEPTH": depth.tolist(), "GR": gr.tolist()}

        result = agent.confirm_formation_tops(
            formation_tops=formation_tops,
            log_curves=log_curves,
            window_m=5.0,
        )

        assert result[0]["num_confirming_curves"] >= 1, \
            "Steep ramp should be detected as confirming"


class TestFormationTopMassFunctionIntegration:
    """E2E: FormationTopAgent result → formation_top_mass() → non-passthrough belief."""

    def _make_agent(self):
        from src.compute_agents.formation_top_agent import FormationTopAgent
        return FormationTopAgent(vds_client=None)

    def test_strong_confirmation_produces_nonpassthrough_mass(self):
        """3 confirming curves → meaningful m(H) from formation_top_mass."""
        from verity.core.mass_functions import formation_top_mass

        agent = self._make_agent()

        n = 2000
        depth = np.arange(n) * 0.1524 + 500.0
        pick_depth = 700.0
        step_idx = np.searchsorted(depth, pick_depth)

        gr = np.full(n, 30.0)
        gr[step_idx:] = 120.0
        rhob = np.full(n, 2.2)
        rhob[step_idx:] = 2.6
        dt = np.full(n, 90.0)
        dt[step_idx:] = 140.0

        formation_tops = [{"name": "Top Layer", "md": pick_depth}]
        log_curves = {
            "DEPTH": depth.tolist(),
            "GR": gr.tolist(),
            "RHOB": rhob.tolist(),
            "DT": dt.tolist(),
        }

        result = agent.confirm_formation_tops(
            formation_tops=formation_tops,
            log_curves=log_curves,
        )

        top = result[0]
        mass = formation_top_mass(
            num_confirming_curves=top["num_confirming_curves"],
            pick_method=top["pick_method"],
        )

        # Non-passthrough: m(H) should be meaningful
        assert mass.m_h > 0.1, f"3 confirming curves should produce m(H) > 0.1, got {mass.m_h}"
        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)
        assert mass.m_theta < 0.9, f"Should not be passthrough, m(Θ) = {mass.m_theta}"

    def test_zero_confirmation_high_ignorance(self):
        """0 confirming curves → high m(Θ), low m(H)."""
        from verity.core.mass_functions import formation_top_mass

        mass = formation_top_mass(
            num_confirming_curves=0,
            pick_method="manual",
        )

        assert mass.m_h < 0.1, f"0 confirming should give low m(H), got {mass.m_h}"
        assert mass.m_theta > 0.5, f"0 confirming should give high ignorance, got {mass.m_theta}"
