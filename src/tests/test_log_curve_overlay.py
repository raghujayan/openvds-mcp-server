"""
Tests for Log Curve Overlay on Seismic Sections — RED PHASE

Tests rendering a well log curve (GR, RHOB, DT, etc.) alongside the
well trajectory on a seismic section. The log curve is a filled wiggle
at the well's real crossline position.
"""

import pytest
import numpy as np

from seismic_viz import SeismicVisualizer


class TestCreateInlineImageWithLogCurve:
    def setup_method(self):
        self.viz = SeismicVisualizer()
        self.data = np.random.randn(100, 200).astype(np.float32) * 1000

    def test_renders_with_log_curve(self):
        """Should render seismic with a log curve overlay."""
        log_curve = {
            "name": "GR",
            "twt_values": np.linspace(500, 3500, 100).tolist(),
            "curve_values": (np.random.rand(100) * 150).tolist(),  # 0-150 API
            "well_crossline": 7900,
            "well_name": "15/9-F-11 B",
        }
        result = self.viz.create_inline_image_with_overlays(
            data=self.data,
            inline_number=10177,
            crossline_range=(7500, 8300),
            sample_range=(0, 3990),
            formation_tops=[],
            log_curve=log_curve,
        )
        assert isinstance(result, bytes)
        assert result[:8] == b'\x89PNG\r\n\x1a\n'

    def test_renders_with_both_tops_and_curve(self):
        """Should render with formation tops AND log curve simultaneously."""
        tops = [
            {"name": "Utsira Fm", "twt_ms": 900, "_well_crossline": 7900, "_well_name": "Test"},
        ]
        log_curve = {
            "name": "GR",
            "twt_values": np.linspace(500, 3500, 50).tolist(),
            "curve_values": (np.random.rand(50) * 150).tolist(),
            "well_crossline": 7900,
            "well_name": "Test",
        }
        result = self.viz.create_inline_image_with_overlays(
            data=self.data,
            inline_number=10177,
            crossline_range=(7500, 8300),
            sample_range=(0, 3990),
            formation_tops=tops,
            log_curve=log_curve,
        )
        assert isinstance(result, bytes)
        assert len(result) > 1000

    def test_renders_without_log_curve(self):
        """Should still work when log_curve is None."""
        result = self.viz.create_inline_image_with_overlays(
            data=self.data,
            inline_number=10177,
            crossline_range=(7500, 8300),
            sample_range=(0, 3990),
            formation_tops=[],
            log_curve=None,
        )
        assert isinstance(result, bytes)

    def test_log_curve_with_empty_values(self):
        """Should handle empty curve values gracefully."""
        log_curve = {
            "name": "GR",
            "twt_values": [],
            "curve_values": [],
            "well_crossline": 7900,
            "well_name": "Test",
        }
        result = self.viz.create_inline_image_with_overlays(
            data=self.data,
            inline_number=10177,
            crossline_range=(7500, 8300),
            sample_range=(0, 3990),
            formation_tops=[],
            log_curve=log_curve,
        )
        assert isinstance(result, bytes)


class TestConvertLogDepthToTWT:
    """Test converting log depth array to TWT using checkshots."""

    def test_converts_depth_array(self):
        from seismic_viz import convert_log_to_twt

        depths = [1000.0, 1500.0, 2000.0, 2500.0, 3000.0]
        values = [50.0, 80.0, 60.0, 90.0, 70.0]
        checkshots = [
            {"md": 0.0, "twt": 0.0},
            {"md": 1000.0, "twt": 800.0},
            {"md": 2000.0, "twt": 1700.0},
            {"md": 3000.0, "twt": 2500.0},
        ]

        twt_values, filtered_values = convert_log_to_twt(depths, values, checkshots)
        assert len(twt_values) == len(filtered_values)
        assert len(twt_values) > 0
        # First depth 1000 should map to TWT 800
        assert abs(twt_values[0] - 800.0) < 1.0

    def test_filters_out_null_values(self):
        from seismic_viz import convert_log_to_twt

        depths = [1000.0, 1500.0, 2000.0]
        values = [50.0, float('nan'), 60.0]
        checkshots = [
            {"md": 0.0, "twt": 0.0},
            {"md": 3000.0, "twt": 2500.0},
        ]

        twt_values, filtered_values = convert_log_to_twt(depths, values, checkshots)
        # NaN should be filtered out
        assert len(twt_values) == 2

    def test_empty_checkshots_returns_empty(self):
        from seismic_viz import convert_log_to_twt

        twt_values, filtered_values = convert_log_to_twt([1000], [50], [])
        assert len(twt_values) == 0
