"""
Horizon Track Compute Agent — amplitude-following horizon auto-tracker.

Seeds from a REAL formation-top TWT at a well and follows the same-polarity amplitude
extremum across neighbouring traces of a real seismic section. Produces a tracked horizon
(TWT per trace) plus coverage, which feed VERITY's horizon_consistency_mass() and lineage.

No invented values: a trace where the reflector cannot be followed within the search window
is recorded as None (a gap), never interpolated or guessed (RULE #1, no fake data).

Algorithm:
1. Convert seed TWT → seed sample; snap to the strongest extremum within the search radius
   on the seed trace. Its sign defines the tracked polarity (peak/trough).
2. Walk outward (left and right). For each neighbour, search within the radius of the
   PREVIOUS trace's pick for the nearest same-polarity extremum; record its TWT, or None.
3. Stop propagating past a run of consecutive gaps (faults / data holes).

Spec: docs/PHASE_HORIZON_AUTOTRACK_SDD.md
"""

import logging
from typing import Any, Dict, List, Optional

import numpy as np

from .base import BaseComputeAgent

logger = logging.getLogger("horizon-track-agent")


class HorizonTrackAgent(BaseComputeAgent):
    """Auto-track a seismic horizon from a real seed across a 2-D section."""

    def _local_extrema(self, trace: np.ndarray, lo: int, hi: int, polarity: int) -> List[int]:
        """Return indices of local extrema of the given polarity within [lo, hi].

        polarity > 0 → local maxima with positive amplitude (peaks);
        polarity < 0 → local minima with negative amplitude (troughs).
        """
        extrema: List[int] = []
        lo = max(1, lo)
        hi = min(len(trace) - 2, hi)
        for s in range(lo, hi + 1):
            v = trace[s]
            if polarity > 0:
                if v > 0 and v >= trace[s - 1] and v > trace[s + 1]:
                    extrema.append(s)
            else:
                if v < 0 and v <= trace[s - 1] and v < trace[s + 1]:
                    extrema.append(s)
        return extrema

    def _snap_seed(self, trace: np.ndarray, seed_sample: int, radius: int):
        """Snap the seed to the strongest extremum (peak or trough) within the radius.

        Returns (sample_index, polarity_int) or (None, 0) if no extremum in window.
        """
        lo, hi = seed_sample - radius, seed_sample + radius
        peaks = self._local_extrema(trace, lo, hi, +1)
        troughs = self._local_extrema(trace, lo, hi, -1)
        candidates = [(s, +1) for s in peaks] + [(s, -1) for s in troughs]
        if not candidates:
            return None, 0
        # Strongest reflector in the window = largest |amplitude|.
        best = max(candidates, key=lambda c: abs(trace[c[0]]))
        return best[0], best[1]

    def _nearest_same_polarity(
        self, trace: np.ndarray, center: int, radius: int, polarity: int
    ) -> Optional[int]:
        """Nearest same-polarity extremum to `center` within the radius, or None."""
        cands = self._local_extrema(trace, center - radius, center + radius, polarity)
        if not cands:
            return None
        return min(cands, key=lambda s: abs(s - center))

    def track_horizon_2d(
        self,
        section: np.ndarray,
        sample_start_ms: float,
        sample_interval_ms: float,
        seed_trace_idx: int,
        seed_twt_ms: float,
        search_radius_ms: float = 12.0,
        max_gap_run: int = 3,
    ) -> Dict[str, Any]:
        """Track a horizon across a 2-D section from a real seed.

        Args:
            section: Real seismic amplitudes, shape (n_traces, n_samples).
            sample_start_ms: TWT of sample index 0 (from VDS metadata).
            sample_interval_ms: TWT spacing between samples (from VDS metadata).
            seed_trace_idx: Trace index of the well within the section.
            seed_twt_ms: Real marker TWT at the well (the seed).
            search_radius_ms: Half-window (ms) for snapping and trace-to-trace following.
            max_gap_run: Stop propagating after this many consecutive untracked traces.

        Returns:
            Dict with horizon_twt (per-trace TWT or None), polarity, seed_trace_idx,
            seed_twt_ms (snapped), tracked_count, coverage.
        """
        section = np.asarray(section, dtype=np.float64)
        if section.ndim != 2:
            raise ValueError(f"section must be 2-D (n_traces, n_samples), got {section.shape}")
        n_traces, n_samples = section.shape

        radius = max(1, int(round(search_radius_ms / sample_interval_ms)))
        seed_sample = int(round((seed_twt_ms - sample_start_ms) / sample_interval_ms))
        seed_sample = int(np.clip(seed_sample, 0, n_samples - 1))

        horizon: List[Optional[int]] = [None] * n_traces

        snapped, polarity_int = self._snap_seed(section[seed_trace_idx], seed_sample, radius)
        if snapped is None:
            logger.info("Seed has no reflector within search radius — no horizon tracked")
            return {
                "horizon_twt": [None] * n_traces,
                "polarity": "none",
                "seed_trace_idx": seed_trace_idx,
                "seed_twt_ms": float(seed_twt_ms),
                "tracked_count": 0,
                "coverage": 0.0,
            }

        horizon[seed_trace_idx] = snapped

        # Walk right, then left, carrying the last good pick as the search center.
        for direction in (+1, -1):
            center = snapped
            gap = 0
            idx = seed_trace_idx + direction
            while 0 <= idx < n_traces:
                pick = self._nearest_same_polarity(section[idx], center, radius, polarity_int)
                if pick is None:
                    horizon[idx] = None
                    gap += 1
                    if gap > max_gap_run:
                        break
                else:
                    horizon[idx] = pick
                    center = pick
                    gap = 0
                idx += direction

        horizon_twt: List[Optional[float]] = [
            (sample_start_ms + s * sample_interval_ms) if s is not None else None
            for s in horizon
        ]
        tracked_count = sum(1 for s in horizon if s is not None)

        return {
            "horizon_twt": horizon_twt,
            "polarity": "peak" if polarity_int > 0 else "trough",
            "seed_trace_idx": seed_trace_idx,
            "seed_twt_ms": float(sample_start_ms + snapped * sample_interval_ms),
            "tracked_count": tracked_count,
            "coverage": tracked_count / n_traces if n_traces else 0.0,
        }
