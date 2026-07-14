"""
Tests for HorizonTrackAgent.track_horizon_2d — amplitude horizon auto-tracker.

Pure-numpy tests on constructed sections with a KNOWN reflector geometry, so we can
assert the tracker follows the real amplitude extrema. System tests against real Volve
seismic live in test_horizon_system.py.

Spec: docs/PHASE_HORIZON_AUTOTRACK_SDD.md
"""

import numpy as np
import pytest


def _agent():
    from src.compute_agents.horizon_track_agent import HorizonTrackAgent
    return HorizonTrackAgent(vds_client=None)


def _dipping_section(n_traces=50, n_samples=200, base_sample=60.0, dip=0.5, polarity=1.0):
    """Build a section whose reflector dips linearly: sample = base + dip*trace.

    The reflector is a narrow symmetric bump (positive if polarity=+1, else negative),
    on a low-amplitude noise-free background.
    """
    section = np.zeros((n_traces, n_samples), dtype=np.float64)
    t = np.arange(n_samples)
    for i in range(n_traces):
        center = base_sample + dip * i
        section[i] = polarity * np.exp(-0.5 * ((t - center) / 2.0) ** 2)
    return section


class TestSnapAndTrack:
    def test_tracks_dipping_reflector(self):
        sec = _dipping_section()
        sample_start, interval = 2000.0, 2.0
        seed_trace = 25
        seed_sample_true = 60.0 + 0.5 * seed_trace
        seed_twt = sample_start + seed_sample_true * interval

        out = _agent().track_horizon_2d(
            section=sec,
            sample_start_ms=sample_start,
            sample_interval_ms=interval,
            seed_trace_idx=seed_trace,
            seed_twt_ms=seed_twt,
            search_radius_ms=12.0,
        )

        assert out["polarity"] == "peak"
        assert out["coverage"] == pytest.approx(1.0, abs=0.02)
        # Tracked TWT must follow the known dip (within one sample).
        for i in (0, 10, 25, 40, 49):
            expected_twt = sample_start + (60.0 + 0.5 * i) * interval
            assert out["horizon_twt"][i] is not None
            assert abs(out["horizon_twt"][i] - expected_twt) <= interval, \
                f"trace {i}: tracked {out['horizon_twt'][i]} vs expected {expected_twt}"

    def test_detects_trough_polarity(self):
        sec = _dipping_section(polarity=-1.0)
        sample_start, interval = 0.0, 2.0
        seed_trace = 25
        seed_twt = sample_start + (60.0 + 0.5 * seed_trace) * interval
        out = _agent().track_horizon_2d(
            section=sec, sample_start_ms=sample_start, sample_interval_ms=interval,
            seed_trace_idx=seed_trace, seed_twt_ms=seed_twt, search_radius_ms=12.0,
        )
        assert out["polarity"] == "trough"
        assert out["coverage"] > 0.9

    def test_seed_snaps_to_extremum_when_offset(self):
        """A seed TWT a couple samples off the reflector still snaps onto it."""
        sec = _dipping_section()
        sample_start, interval = 2000.0, 2.0
        seed_trace = 25
        true_twt = sample_start + (60.0 + 0.5 * seed_trace) * interval
        out = _agent().track_horizon_2d(
            section=sec, sample_start_ms=sample_start, sample_interval_ms=interval,
            seed_trace_idx=seed_trace, seed_twt_ms=true_twt + 5.0,  # 2.5 samples high
            search_radius_ms=12.0,
        )
        assert out["seed_twt_ms"] == pytest.approx(true_twt, abs=interval)


class TestGapsAndCoverage:
    def test_isolated_gaps_recorded_as_none_but_continues(self):
        sec = _dipping_section()
        # Blank three scattered traces — tracker should record None there, continue.
        for g in (10, 30, 45):
            sec[g] = 0.0
        sample_start, interval = 2000.0, 2.0
        seed_trace = 25
        seed_twt = sample_start + (60.0 + 0.5 * seed_trace) * interval
        out = _agent().track_horizon_2d(
            section=sec, sample_start_ms=sample_start, sample_interval_ms=interval,
            seed_trace_idx=seed_trace, seed_twt_ms=seed_twt, search_radius_ms=12.0,
        )
        for g in (10, 30, 45):
            assert out["horizon_twt"][g] is None
        # Still tracked the rest.
        assert out["coverage"] > 0.85
        assert out["tracked_count"] == out["horizon_twt"].__len__() - 3

    def test_seed_with_no_reflector_yields_no_track(self):
        sec = np.zeros((30, 150), dtype=np.float64)  # flat: nothing to snap to
        out = _agent().track_horizon_2d(
            section=sec, sample_start_ms=0.0, sample_interval_ms=2.0,
            seed_trace_idx=15, seed_twt_ms=100.0, search_radius_ms=12.0,
        )
        assert out["coverage"] == 0.0
        assert out["tracked_count"] == 0
