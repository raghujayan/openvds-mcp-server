"""
Tests for Seismic Visualization Overlays — RED PHASE

Tests formation top overlay rendering on seismic section images.
"""

import pytest
import numpy as np
from unittest.mock import MagicMock

from seismic_viz import SeismicVisualizer


class TestCreateInlineImageWithOverlays:
    def setup_method(self):
        self.viz = SeismicVisualizer()
        # Create realistic test data: 100 crosslines × 200 samples
        self.data = np.random.randn(100, 200).astype(np.float32) * 1000

    def test_returns_png_bytes(self):
        """Should return PNG image bytes."""
        result = self.viz.create_inline_image_with_overlays(
            data=self.data,
            inline_number=2150,
            crossline_range=(7500, 8300),
            sample_range=(0, 3990),
            formation_tops=[],
        )
        assert isinstance(result, bytes)
        assert result[:8] == b'\x89PNG\r\n\x1a\n'  # PNG magic bytes

    def test_renders_without_tops(self):
        """Should render normally when no formation tops provided."""
        result = self.viz.create_inline_image_with_overlays(
            data=self.data,
            inline_number=2150,
            crossline_range=(7500, 8300),
            sample_range=(0, 3990),
            formation_tops=[],
        )
        assert len(result) > 1000  # Should be a real image, not empty

    def test_renders_with_tops(self):
        """Should render with formation top overlays."""
        tops = [
            {"name": "Utsira Fm", "twt_ms": 900},
            {"name": "Draupne Fm", "twt_ms": 2500},
            {"name": "Hugin Fm", "twt_ms": 2600},
        ]
        result = self.viz.create_inline_image_with_overlays(
            data=self.data,
            inline_number=2150,
            crossline_range=(7500, 8300),
            sample_range=(0, 3990),
            formation_tops=tops,
        )
        assert isinstance(result, bytes)
        assert len(result) > 1000

    def test_tops_outside_range_handled(self):
        """Formation tops outside sample range should not crash."""
        tops = [
            {"name": "Shallow Fm", "twt_ms": -100},   # above range
            {"name": "Deep Fm", "twt_ms": 5000},       # below range
        ]
        result = self.viz.create_inline_image_with_overlays(
            data=self.data,
            inline_number=2150,
            crossline_range=(7500, 8300),
            sample_range=(0, 3990),
            formation_tops=tops,
        )
        assert isinstance(result, bytes)

    def test_image_larger_with_tops(self):
        """Image with tops should be larger than without (more content drawn)."""
        no_tops = self.viz.create_inline_image_with_overlays(
            data=self.data,
            inline_number=2150,
            crossline_range=(7500, 8300),
            sample_range=(0, 3990),
            formation_tops=[],
        )
        with_tops = self.viz.create_inline_image_with_overlays(
            data=self.data,
            inline_number=2150,
            crossline_range=(7500, 8300),
            sample_range=(0, 3990),
            formation_tops=[
                {"name": "Utsira Fm", "twt_ms": 900},
                {"name": "Draupne Fm", "twt_ms": 2500},
            ],
        )
        # Image with labels should be at least slightly larger
        assert len(with_tops) >= len(no_tops) * 0.9  # Allow some compression variance


class TestConvertMDToTWT:
    def test_basic_conversion(self):
        """Convert MD to TWT using checkshot pairs."""
        from seismic_viz import convert_md_to_twt

        checkshots = [
            {"md": 0.0, "twt": 0.0},
            {"md": 1000.0, "twt": 800.0},
            {"md": 2000.0, "twt": 1700.0},
            {"md": 3000.0, "twt": 2500.0},
        ]
        # MD 1500 should interpolate between (1000, 800) and (2000, 1700)
        twt = convert_md_to_twt(1500.0, checkshots)
        assert 1200 < twt < 1300  # linear interpolation: ~1250

    def test_at_checkshot_point(self):
        """Exact checkshot depth should return exact TWT."""
        from seismic_viz import convert_md_to_twt

        checkshots = [
            {"md": 0.0, "twt": 0.0},
            {"md": 1000.0, "twt": 800.0},
        ]
        twt = convert_md_to_twt(1000.0, checkshots)
        assert abs(twt - 800.0) < 0.1

    def test_extrapolation_below(self):
        """MD below deepest checkshot should extrapolate."""
        from seismic_viz import convert_md_to_twt

        checkshots = [
            {"md": 0.0, "twt": 0.0},
            {"md": 1000.0, "twt": 800.0},
        ]
        twt = convert_md_to_twt(2000.0, checkshots)
        assert twt > 800.0  # Should extrapolate, not crash

    def test_empty_checkshots_returns_none(self):
        """No checkshots should return None."""
        from seismic_viz import convert_md_to_twt

        twt = convert_md_to_twt(1000.0, [])
        assert twt is None

    def test_returns_none_for_negative_md(self):
        """Negative MD should return None."""
        from seismic_viz import convert_md_to_twt

        checkshots = [{"md": 0.0, "twt": 0.0}, {"md": 1000.0, "twt": 800.0}]
        twt = convert_md_to_twt(-100.0, checkshots)
        assert twt is None
