"""
Tests for SeismicVisualizer.create_well_tie_image — well-to-seismic tie wiggle plot.

Pure-array rendering tests (no VDS/OSDU). Validates that the tie display renders
the synthetic and real seismic traces the well-tie agent already produced.
System-level wiring (compute_well_tie returns an image vs real Volve data) lives
in test_well_tie_system.py.

Spec: docs/PHASE_WELLTIE_IMAGE_SDD.md
"""

import numpy as np
import pytest

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _viz():
    from src.seismic_viz import SeismicVisualizer
    return SeismicVisualizer()


def _representative_traces(n=120):
    """A synthetic + real-ish trace pair over a 2000-2480 ms TWT window."""
    twt = np.linspace(2000.0, 2480.0, n)
    # Two correlated wavelet trains with a small lag — stand-in for tie inputs.
    synthetic = np.sin(2 * np.pi * (twt - 2000.0) / 60.0) * np.exp(-((twt - 2240.0) / 200.0) ** 2)
    seismic = np.sin(2 * np.pi * (twt - 2008.0) / 60.0) * np.exp(-((twt - 2240.0) / 200.0) ** 2)
    return synthetic, seismic, (2000.0, 2480.0)


class TestCreateWellTieImage:
    def test_returns_png_bytes(self):
        synthetic, seismic, twt_range = _representative_traces()
        png = _viz().create_well_tie_image(
            synthetic_trace=synthetic,
            seismic_trace=seismic,
            twt_range=twt_range,
            well_name="15/9-19 A",
            correlation_coefficient=0.82,
            time_shift_ms=8.0,
            wavelet_freq_hz=25.0,
        )
        assert isinstance(png, (bytes, bytearray))
        assert png[:8] == PNG_MAGIC, "Output must be a valid PNG"
        assert len(png) > 1000, "PNG should have real content"

    def test_accepts_python_lists(self):
        synthetic, seismic, twt_range = _representative_traces()
        png = _viz().create_well_tie_image(
            synthetic_trace=synthetic.tolist(),
            seismic_trace=seismic.tolist(),
            twt_range=list(twt_range),
            well_name="W",
            correlation_coefficient=0.5,
            time_shift_ms=0.0,
        )
        assert png[:8] == PNG_MAGIC

    def test_formation_tops_overlay(self):
        synthetic, seismic, twt_range = _representative_traces()
        png = _viz().create_well_tie_image(
            synthetic_trace=synthetic,
            seismic_trace=seismic,
            twt_range=twt_range,
            well_name="15/9-19 A",
            correlation_coefficient=0.82,
            time_shift_ms=8.0,
            formation_tops=[
                {"name": "Hugin Fm. Top", "twt_ms": 2180.0},
                {"name": "Hugin Fm. Base", "twt_ms": 2210.0},
            ],
        )
        assert png[:8] == PNG_MAGIC

    def test_mismatched_lengths_are_trimmed(self):
        synthetic, seismic, twt_range = _representative_traces()
        png = _viz().create_well_tie_image(
            synthetic_trace=synthetic[:100],
            seismic_trace=seismic,  # length 120
            twt_range=twt_range,
            well_name="W",
            correlation_coefficient=0.4,
            time_shift_ms=4.0,
        )
        assert png[:8] == PNG_MAGIC

    def test_empty_traces_raise(self):
        with pytest.raises(ValueError):
            _viz().create_well_tie_image(
                synthetic_trace=[],
                seismic_trace=[],
                twt_range=(0.0, 0.0),
                well_name="W",
                correlation_coefficient=0.0,
                time_shift_ms=0.0,
            )
