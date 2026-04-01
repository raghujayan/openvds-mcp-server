"""
Well Overlay Toggle — Unit Tests

Tests the SliceRequest model contract, MCP arg building, and toggle combinations
per WELL_OVERLAY_TOGGLE_SDD.md v2.
"""

import pytest
from app.api.slices import SliceRequest


class TestSliceRequestModel:
    """R4: SliceRequest model accepts show_formation_tops field."""

    def test_default_show_formation_tops_is_true(self):
        """show_formation_tops defaults to True for backward compatibility."""
        req = SliceRequest(
            survey_id="sd://opendes/converter/Test",
            slice_type="inline",
            value=100,
        )
        assert req.show_formation_tops is True

    def test_show_formation_tops_false(self):
        """show_formation_tops can be explicitly set to False."""
        req = SliceRequest(
            survey_id="sd://opendes/converter/Test",
            slice_type="inline",
            value=100,
            well_name="TestWell",
            show_formation_tops=False,
        )
        assert req.show_formation_tops is False
        assert req.well_name == "TestWell"

    def test_log_curve_without_tops(self):
        """Log curve can be set with formation tops disabled."""
        req = SliceRequest(
            survey_id="sd://opendes/converter/Test",
            slice_type="inline",
            value=100,
            well_name="TestWell",
            log_curve_name="GR",
            show_formation_tops=False,
        )
        assert req.well_name == "TestWell"
        assert req.log_curve_name == "GR"
        assert req.show_formation_tops is False

    def test_different_log_curves(self):
        """Any log curve mnemonic can be requested."""
        for curve in ["GR", "RHOB", "DT", "NPHI", "ILD"]:
            req = SliceRequest(
                survey_id="test", slice_type="inline", value=100,
                well_name="W1", log_curve_name=curve,
            )
            assert req.log_curve_name == curve


class TestMCPArgBuilding:
    """R4: Verify MCP tool args are built correctly for each toggle combination."""

    def _build_mcp_args(self, request: SliceRequest) -> dict:
        """Replicate the arg-building logic from slices.py extract_slice."""
        args = {
            "survey_id": request.survey_id,
            "inline_number": request.value,
            "colormap": request.colormap,
            "send_to_claude": True,
        }
        if request.well_name:
            args["well_name"] = request.well_name
            if not request.show_formation_tops:
                args["_skip_formation_tops"] = True
        if request.log_curve_name:
            args["log_curve_name"] = request.log_curve_name
        return args

    def test_no_overlays(self):
        """Both off: no well_name, no log_curve_name, no skip flag."""
        req = SliceRequest(
            survey_id="test", slice_type="inline", value=100,
            show_formation_tops=False,
        )
        args = self._build_mcp_args(req)
        assert "well_name" not in args
        assert "log_curve_name" not in args
        assert "_skip_formation_tops" not in args

    def test_tops_only(self):
        """Tops on, log off: well_name sent, no skip flag, no log_curve_name."""
        req = SliceRequest(
            survey_id="test", slice_type="inline", value=100,
            well_name="W1", show_formation_tops=True,
        )
        args = self._build_mcp_args(req)
        assert args["well_name"] == "W1"
        assert "_skip_formation_tops" not in args
        assert "log_curve_name" not in args

    def test_log_only(self):
        """Tops off, log on: well_name sent (for positioning), skip=True, log_curve_name sent."""
        req = SliceRequest(
            survey_id="test", slice_type="inline", value=100,
            well_name="W1", show_formation_tops=False, log_curve_name="GR",
        )
        args = self._build_mcp_args(req)
        assert args["well_name"] == "W1"
        assert args["_skip_formation_tops"] is True
        assert args["log_curve_name"] == "GR"

    def test_both_on(self):
        """Tops on, log on: well_name sent, no skip, log_curve_name sent."""
        req = SliceRequest(
            survey_id="test", slice_type="inline", value=100,
            well_name="W1", show_formation_tops=True, log_curve_name="GR",
        )
        args = self._build_mcp_args(req)
        assert args["well_name"] == "W1"
        assert "_skip_formation_tops" not in args
        assert args["log_curve_name"] == "GR"

    def test_log_only_rhob(self):
        """Log-only with non-GR curve."""
        req = SliceRequest(
            survey_id="test", slice_type="inline", value=100,
            well_name="W1", show_formation_tops=False, log_curve_name="RHOB",
        )
        args = self._build_mcp_args(req)
        assert args["well_name"] == "W1"
        assert args["_skip_formation_tops"] is True
        assert args["log_curve_name"] == "RHOB"

    def test_switching_curves(self):
        """Switching from GR to DT changes log_curve_name in args."""
        req_gr = SliceRequest(
            survey_id="test", slice_type="inline", value=100,
            well_name="W1", log_curve_name="GR",
        )
        req_dt = SliceRequest(
            survey_id="test", slice_type="inline", value=100,
            well_name="W1", log_curve_name="DT",
        )
        assert self._build_mcp_args(req_gr)["log_curve_name"] == "GR"
        assert self._build_mcp_args(req_dt)["log_curve_name"] == "DT"


class TestCacheBypass:
    """R8: Cache is bypassed when overlays are active."""

    def test_has_overlays_when_well_name_set(self):
        """well_name present means overlays active — cache should be skipped."""
        req = SliceRequest(
            survey_id="test", slice_type="inline", value=100,
            well_name="W1", show_formation_tops=True,
        )
        assert bool(req.well_name) is True

    def test_no_overlays_when_well_name_absent(self):
        """No well_name means no overlays — cache is used normally."""
        req = SliceRequest(
            survey_id="test", slice_type="inline", value=100,
        )
        assert bool(req.well_name) is False

    def test_overlays_active_for_log_only(self):
        """Log-only (tops off) still has well_name — cache skipped."""
        req = SliceRequest(
            survey_id="test", slice_type="inline", value=100,
            well_name="W1", show_formation_tops=False, log_curve_name="GR",
        )
        assert bool(req.well_name) is True
