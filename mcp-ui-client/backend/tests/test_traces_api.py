"""
Phase 4: Trace Extraction — Unit Tests (RED phase)

Tests the trace extraction API contract per PHASE4_TRACE_EXTRACTION_SDD.md.
"""

import pytest
from pydantic import ValidationError


class TestTraceRequestModel:
    """R5: POST /api/traces/extract request model."""

    def test_trace_request_requires_survey_id_and_well_name(self):
        """survey_id and well_name are required fields."""
        from app.api.traces import TraceRequest

        # Valid request
        req = TraceRequest(
            survey_id="sd://opendes/converter/Test",
            well_name="TestWell",
        )
        assert req.survey_id == "sd://opendes/converter/Test"
        assert req.well_name == "TestWell"
        assert req.include_logs is False  # default
        assert req.log_curves is None  # default

    def test_trace_request_missing_survey_id_raises(self):
        """Missing survey_id must raise validation error."""
        from app.api.traces import TraceRequest

        with pytest.raises(ValidationError):
            TraceRequest(well_name="TestWell")

    def test_trace_request_missing_well_name_raises(self):
        """Missing well_name must raise validation error."""
        from app.api.traces import TraceRequest

        with pytest.raises(ValidationError):
            TraceRequest(survey_id="sd://test")

    def test_trace_request_with_log_curves(self):
        """Optional log_curves field accepts a list of strings."""
        from app.api.traces import TraceRequest

        req = TraceRequest(
            survey_id="sd://test",
            well_name="W1",
            include_logs=True,
            log_curves=["GR", "DT"],
        )
        assert req.include_logs is True
        assert req.log_curves == ["GR", "DT"]


class TestTraceResponseShape:
    """R5: Response must have success, trace, well_position, image."""

    def test_trace_response_fields(self):
        """TraceResponse has all required fields."""
        from app.api.traces import TraceResponse

        resp = TraceResponse(
            success=True,
            trace={
                "sample_count": 100,
                "sample_start": 0.0,
                "sample_end": 400.0,
                "sample_interval": 4.0,
                "sample_unit": "ms",
            },
            well_position={
                "inline": 10151,
                "crossline": 2276,
                "inside_survey": True,
            },
            image="base64data",
        )
        assert resp.success is True
        assert resp.trace["sample_count"] == 100
        assert resp.trace["sample_unit"] == "ms"
        assert resp.well_position["inside_survey"] is True

    def test_trace_response_failure(self):
        """Failed extraction has success=False and error."""
        from app.api.traces import TraceResponse

        resp = TraceResponse(
            success=False,
            error="Well not found in OSDU",
        )
        assert resp.success is False
        assert resp.error == "Well not found in OSDU"


class TestNoHardcodedValues:
    """R6: No hardcoded sample intervals, EPSG codes, coordinates."""

    def test_trace_request_has_no_default_sample_interval(self):
        """TraceRequest must not have a hardcoded sample_interval field."""
        from app.api.traces import TraceRequest

        req = TraceRequest(survey_id="sd://test", well_name="W1")
        # sample_interval is NOT a request field — it comes from VDS metadata
        assert not hasattr(req, "sample_interval")

    def test_trace_request_has_no_default_coordinates(self):
        """TraceRequest must not have default inline/crossline."""
        from app.api.traces import TraceRequest

        req = TraceRequest(survey_id="sd://test", well_name="W1")
        assert not hasattr(req, "inline")
        assert not hasattr(req, "crossline")
