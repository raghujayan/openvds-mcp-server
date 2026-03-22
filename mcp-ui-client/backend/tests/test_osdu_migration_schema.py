"""
Tests for OSDU Migration Record Schema — RED PHASE

Validates that migration records use correct OSDU schema fields,
not arbitrary fields that get silently ignored.
"""

import pytest
from app.osdu_migration import build_survey_record, build_trace_data_record


class TestSurveyRecordSchema:
    def test_name_in_virtual_properties(self):
        """Survey name must be in VirtualProperties.DefaultName (OSDU indexed field)."""
        record = build_survey_record(
            name="Volve3D",
            subproject="converter",
            partition="opendes",
        )
        assert record["data"].get("VirtualProperties.DefaultName") == "Volve3D"

    def test_deterministic_id(self):
        """Survey record must have a deterministic ID based on name+subproject.
        This prevents duplicates on re-runs."""
        record = build_survey_record(
            name="Volve3D",
            subproject="converter",
            partition="opendes",
        )
        assert "id" in record
        assert "opendes:" in record["id"]
        assert "Volve3D" in record["id"] or "volve3d" in record["id"]

    def test_same_input_produces_same_id(self):
        """Two calls with same name+subproject must produce the same record ID."""
        r1 = build_survey_record(name="Volve3D", subproject="converter", partition="opendes")
        r2 = build_survey_record(name="Volve3D", subproject="converter", partition="opendes")
        assert r1["id"] == r2["id"]


class TestTraceDataRecordSchema:
    def test_deterministic_id(self):
        """Trace data must have a deterministic ID to prevent duplicates."""
        record = build_trace_data_record(
            name="Volve3D",
            sd_url="sd://opendes/converter/Volve3D",
            survey_id="opendes:survey:1",
            partition="opendes",
        )
        assert "id" in record
        assert "opendes:" in record["id"]

    def test_same_input_produces_same_id(self):
        """Two calls with same inputs must produce the same trace data ID."""
        r1 = build_trace_data_record(
            name="Volve3D", sd_url="sd://opendes/converter/Volve3D",
            survey_id="opendes:survey:1", partition="opendes",
        )
        r2 = build_trace_data_record(
            name="Volve3D", sd_url="sd://opendes/converter/Volve3D",
            survey_id="opendes:survey:1", partition="opendes",
        )
        assert r1["id"] == r2["id"]


class TestIdempotencyByDeterministicId:
    def test_osdu_storage_upserts_by_id(self):
        """With a deterministic ID, OSDU Storage PUT is an upsert — no duplicates."""
        r1 = build_survey_record(name="Volve3D", subproject="converter", partition="opendes")
        r2 = build_survey_record(name="Volve3D", subproject="converter", partition="opendes")
        # Same ID means Storage will update, not create a second record
        assert r1["id"] == r2["id"]
        assert r1["kind"] == r2["kind"]
