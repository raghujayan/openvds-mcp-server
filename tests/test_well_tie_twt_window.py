"""
Tests for scoping compute_well_tie to a TWT window — Phase 10, Step 7 (RED).

Adds an optional twt_window=[min_ms, max_ms] to the pure well-tie algorithm so a tie can be
restricted to a formation interval (e.g. the Hugin top–base window in TWT). Pure-array tests
(no VDS/OSDU); the full-pipeline scoping is covered by a @system test.
"""

import numpy as np
import pytest


def _make_agent():
    from src.compute_agents.well_tie_agent import WellTieAgent
    return WellTieAgent(vds_client=None)


def _synthetic_inputs():
    """A long log + seismic pair spanning TWT 2000–3000 ms at 2 ms sampling."""
    twt = np.arange(2000.0, 3000.0, 2.0)
    rng_sonic = 200.0 + 30.0 * np.sin(twt / 50.0)      # µs/m, varying
    rng_density = 2.3 + 0.1 * np.cos(twt / 40.0)        # g/cc, varying
    seismic = np.sin(twt / 25.0)                        # arbitrary wiggly trace
    return twt, rng_sonic, rng_density, seismic


class TestTwtWindowScoping:
    def test_window_restricts_twt_range(self):
        agent = _make_agent()
        twt, sonic, density, seismic = _synthetic_inputs()
        result = agent.compute_well_tie(
            sonic_twt=twt, sonic_values=sonic,
            density_twt=twt, density_values=density,
            seismic_trace=seismic, seismic_twt=twt,
            twt_window=(2400.0, 2600.0),
        )
        lo, hi = result["twt_range"]
        assert lo >= 2400.0 - 1e-6
        assert hi <= 2600.0 + 1e-6
        # And the window is meaningfully narrower than the full span.
        assert (hi - lo) < 250.0

    def test_no_window_uses_full_overlap(self):
        agent = _make_agent()
        twt, sonic, density, seismic = _synthetic_inputs()
        result = agent.compute_well_tie(
            sonic_twt=twt, sonic_values=sonic,
            density_twt=twt, density_values=density,
            seismic_trace=seismic, seismic_twt=twt,
        )
        lo, hi = result["twt_range"]
        assert (hi - lo) > 800.0  # ~full 1000 ms span

    def test_window_outside_data_returns_empty(self):
        """A window with no overlap with the data yields an empty (no-tie) result."""
        agent = _make_agent()
        twt, sonic, density, seismic = _synthetic_inputs()
        result = agent.compute_well_tie(
            sonic_twt=twt, sonic_values=sonic,
            density_twt=twt, density_values=density,
            seismic_trace=seismic, seismic_twt=twt,
            twt_window=(100.0, 200.0),  # far above the 2000–3000 data range
        )
        assert result["n_samples"] == 0
        assert result["correlation_coefficient"] == 0.0

    def test_window_none_equivalent_to_omitted(self):
        agent = _make_agent()
        twt, sonic, density, seismic = _synthetic_inputs()
        a = agent.compute_well_tie(
            sonic_twt=twt, sonic_values=sonic, density_twt=twt, density_values=density,
            seismic_trace=seismic, seismic_twt=twt, twt_window=None,
        )
        b = agent.compute_well_tie(
            sonic_twt=twt, sonic_values=sonic, density_twt=twt, density_values=density,
            seismic_trace=seismic, seismic_twt=twt,
        )
        assert a["twt_range"] == b["twt_range"]
        assert a["n_samples"] == b["n_samples"]
