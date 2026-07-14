"""
Tests for SeismicVisualizer.create_horizon_section_image — section with tracked horizon.

Renders a real inline section (reusing colormap/clip) with the auto-tracked horizon
polyline overlaid, gaps left as breaks. Spec: docs/PHASE_HORIZON_AUTOTRACK_SDD.md
"""

import numpy as np
import pytest

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _viz():
    from src.seismic_viz import SeismicVisualizer
    return SeismicVisualizer()


def _section(n_traces=40, n_samples=150):
    t = np.arange(n_samples)
    sec = np.zeros((n_traces, n_samples))
    for i in range(n_traces):
        sec[i] = np.sin((t - (50 + 0.5 * i)) / 4.0) * np.exp(-((t - (50 + 0.5 * i)) / 30.0) ** 2)
    return sec


class TestCreateHorizonSectionImage:
    def test_returns_png(self):
        sec = _section()
        n = sec.shape[0]
        horizon_twt = [2000.0 + (50 + 0.5 * i) * 2.0 for i in range(n)]
        png = _viz().create_horizon_section_image(
            data=sec,
            crossline_range=(1000, 1000 + n - 1),
            sample_range=(2000, 2000 + 150 * 2),
            horizon_twt=horizon_twt,
            well_crossline=1020,
            seed_twt_ms=2100.0,
            residual_ms=2.0,
            coverage=1.0,
            polarity="peak",
            formation_name="Hugin Fm. Top",
            well_name="15/9-19 A",
        )
        assert png[:8] == PNG_MAGIC
        assert len(png) > 2000

    def test_full_scale_section_compresses_under_mcp_limit(self):
        """Regression: a full-Volve-scale section must fit the MCP 1MB image limit.

        create_horizon_section_image returns an uncompressed PNG; the tool path must
        run it through compress_image (PNG optimize → JPEG fallback) before sending it
        to the model, exactly like the other section-image tools.
        """
        from src.seismic_viz import SeismicVisualizer
        rng = np.random.RandomState(0)
        n_traces, n_samples = 605, 1126  # real Volve inline dimensions
        sec = (rng.standard_normal((n_traces, n_samples)) * 0.02).astype(float)
        horizon_twt = [2000.0 + (700 + 0.2 * i) * 4.0 for i in range(n_traces)]

        viz = SeismicVisualizer()
        png = viz.create_horizon_section_image(
            data=sec,
            crossline_range=(2000, 2000 + n_traces - 1),
            sample_range=(0, n_samples * 4),
            horizon_twt=horizon_twt,
            well_crossline=2300,
            seed_twt_ms=2800.0,
            residual_ms=3.0,
            coverage=0.9,
            polarity="peak",
            formation_name="Hugin Fm. Top",
            well_name="15/9-F-11 B",
        )
        assert png[:8] == PNG_MAGIC
        compressed = viz.compress_image(png, max_size_kb=800)
        assert len(compressed) < 1_000_000, \
            f"compressed section is {len(compressed)} bytes — exceeds MCP 1MB limit"

    def test_handles_gaps(self):
        sec = _section()
        n = sec.shape[0]
        horizon_twt = [2000.0 + (50 + 0.5 * i) * 2.0 for i in range(n)]
        for g in (5, 6, 20):  # gaps → None
            horizon_twt[g] = None
        png = _viz().create_horizon_section_image(
            data=sec,
            crossline_range=(1000, 1000 + n - 1),
            sample_range=(2000, 2300),
            horizon_twt=horizon_twt,
            well_crossline=1020,
            seed_twt_ms=2100.0,
            residual_ms=6.0,
            coverage=0.92,
            polarity="peak",
            formation_name="Hugin Fm. Top",
            well_name="15/9-19 A",
        )
        assert png[:8] == PNG_MAGIC
