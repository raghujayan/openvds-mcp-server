"""
Tests for Well-to-Survey Coordinate Mapping — RED PHASE

Tests converting well XY coordinates to survey inline/crossline
using VDS CRS metadata (Origin, InlineSpacing, CrosslineSpacing).
"""

import pytest
import numpy as np

from well_positioning import xy_to_inline_crossline, WellPosition


class TestXYToInlineCrossline:
    """Test coordinate mapping using real Volve CRS parameters."""

    # Real Volve CRS from VDS metadata
    ORIGIN = (431965.79, 6348564.56)          # Metadata origin at IL=0, XL=0
    IL_SPACING = (3.0239, 12.1289)            # meters per inline step
    XL_SPACING = (-12.1287, 3.0240)           # meters per crossline step
    IL_MIN = 9985
    XL_MIN = 1932
    IL_MAX = 10369
    XL_MAX = 2536

    def test_well_f11b_inside_survey(self):
        """F-11 B (E=435049.1, N=6478568.2) should be inside VolveCompressedWithCRS."""
        pos = xy_to_inline_crossline(
            easting=435049.1, northing=6478568.2,
            origin=self.ORIGIN, il_spacing=self.IL_SPACING, xl_spacing=self.XL_SPACING,
            il_range=(self.IL_MIN, self.IL_MAX), xl_range=(self.XL_MIN, self.XL_MAX),
        )
        assert pos is not None
        assert pos.inside_survey is True
        assert self.IL_MIN <= pos.inline <= self.IL_MAX
        assert self.XL_MIN <= pos.crossline <= self.XL_MAX

    def test_well_f11b_approximate_position(self):
        """F-11 B should be near IL 10151, XL 2277 (from manual calculation)."""
        pos = xy_to_inline_crossline(
            easting=435049.1, northing=6478568.2,
            origin=self.ORIGIN, il_spacing=self.IL_SPACING, xl_spacing=self.XL_SPACING,
            il_range=(self.IL_MIN, self.IL_MAX), xl_range=(self.XL_MIN, self.XL_MAX),
        )
        assert abs(pos.inline - 10151) < 5, f"IL {pos.inline} not near expected 10151"
        assert abs(pos.crossline - 2277) < 5, f"XL {pos.crossline} not near expected 2277"

    def test_point_outside_survey(self):
        """A point far from the survey should return inside_survey=False."""
        pos = xy_to_inline_crossline(
            easting=500000.0, northing=7000000.0,  # way outside
            origin=self.ORIGIN, il_spacing=self.IL_SPACING, xl_spacing=self.XL_SPACING,
            il_range=(self.IL_MIN, self.IL_MAX), xl_range=(self.XL_MIN, self.XL_MAX),
        )
        assert pos is not None
        assert pos.inside_survey is False

    def test_returns_none_for_degenerate_spacing(self):
        """Should return None if spacing vectors are degenerate (singular matrix)."""
        pos = xy_to_inline_crossline(
            easting=435049.1, northing=6478568.2,
            origin=(0, 0), il_spacing=(0, 0), xl_spacing=(0, 0),
            il_range=(0, 100), xl_range=(0, 100),
        )
        assert pos is None

    def test_result_has_correct_fields(self):
        """WellPosition should have inline, crossline, inside_survey, distance_to_edge."""
        pos = xy_to_inline_crossline(
            easting=435049.1, northing=6478568.2,
            origin=self.ORIGIN, il_spacing=self.IL_SPACING, xl_spacing=self.XL_SPACING,
            il_range=(self.IL_MIN, self.IL_MAX), xl_range=(self.XL_MIN, self.XL_MAX),
        )
        assert hasattr(pos, 'inline')
        assert hasattr(pos, 'crossline')
        assert hasattr(pos, 'inside_survey')


class TestComputeWellSurveyPositionSignature:
    """Verify compute_well_survey_position accepts the correct parameter names.
    Regression: compute_well_tie called it with (latitude=, longitude=, survey_id=,
    vds_client=) but the actual signature is (well_lat, well_lon, vds_handle, crs_extractor)."""

    def test_accepts_positional_args(self):
        """Function signature must accept (well_lat, well_lon, vds_handle, crs_extractor)."""
        import inspect
        from well_positioning import compute_well_survey_position
        sig = inspect.signature(compute_well_survey_position)
        param_names = list(sig.parameters.keys())
        assert param_names[0] == "well_lat"
        assert param_names[1] == "well_lon"
        assert param_names[2] == "vds_handle"
        assert param_names[3] == "crs_extractor"

    def test_rejects_old_keyword_args(self):
        """Must NOT accept the old keywords (latitude, longitude, survey_id, vds_client)."""
        from well_positioning import compute_well_survey_position
        with pytest.raises(TypeError, match="unexpected keyword argument"):
            compute_well_survey_position(
                latitude=58.0, longitude=1.8,
                survey_id="test", vds_client=None,
            )
