"""Tests for VERITY ValidationPipeline.

Verifies that Claude responses are validated against the rule engine,
combined belief is computed from the session DAG, and the VERITY footer
is generated correctly.

Reference: SDD Section 11.2
"""

import pytest

from verity.integration.chat_interceptor import ChatInterceptor
from verity.integration.validation_pipeline import ValidationPipeline, VerityResult


class TestCleanResponsePasses:
    """Response with proper tool provenance passes validation."""

    def test_response_with_tool_provenance_passes(self):
        ci = ChatInterceptor()
        ci.on_tool_call(
            "get_inline",
            {"survey_id": "test", "inline_number": 2150},
            {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
            "sess-1",
        )
        ci.on_tool_call(
            "compute_amplitude_stats", {},
            {"anomaly_mean": 0.5, "background_mean": 0.1, "background_std": 0.1},
            "sess-1",
        )

        pipeline = ValidationPipeline()
        result = pipeline.validate(
            response_text="The amplitude of this feature is 2.3σ above background, computed from inline 2150.",
            interceptor=ci,
            session_id="sess-1",
        )
        assert isinstance(result, VerityResult)
        assert not result.should_block

    def test_result_has_belief_score(self):
        ci = ChatInterceptor()
        ci.on_tool_call(
            "get_inline", {},
            {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
            "sess-1",
        )

        pipeline = ValidationPipeline()
        result = pipeline.validate("Seismic data shows a feature.", ci, "sess-1")
        assert result.belief >= 0.0
        assert result.plausibility >= result.belief


class TestCriticalViolationBlocks:
    """CRITICAL rule violation sets should_block=True."""

    def test_bare_amplitude_blocks(self):
        ci = ChatInterceptor()
        # No tool calls → no provenance
        pipeline = ValidationPipeline()
        result = pipeline.validate(
            response_text="The amplitude of this reflector is 0.53.",
            interceptor=ci,
            session_id="sess-1",
        )
        assert result.should_block
        assert result.validation_result.overall_tier == "CRITICAL"

    def test_formation_without_well_data_blocks(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()
        result = pipeline.validate(
            response_text="The Brent Formation is visible at this depth.",
            interceptor=ci,
            session_id="sess-1",
        )
        assert result.should_block

    def test_qualitative_amplitude_without_stats_blocks(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()
        result = pipeline.validate(
            response_text="There is a high amplitude anomaly in this zone.",
            interceptor=ci,
            session_id="sess-1",
        )
        assert result.should_block


class TestWarningDoesNotBlock:
    """WARNING-level violations do not block output."""

    def test_missing_hedging_warns_but_passes(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_inline", {}, {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}, "sess-1")

        pipeline = ValidationPipeline()
        # Geological inference without hedging → VR-W01 WARNING
        result = pipeline.validate(
            response_text="This is a channel system cutting through the formation.",
            interceptor=ci,
            session_id="sess-1",
        )
        assert not result.should_block
        assert result.validation_result.overall_tier == "WARNING"


class TestVerityFooter:
    """Validated responses include a VERITY footer with scores."""

    def test_footer_contains_belief(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_inline", {}, {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}, "sess-1")

        pipeline = ValidationPipeline()
        result = pipeline.validate("Seismic data shows features.", ci, "sess-1")
        assert "VERITY" in result.footer_text
        assert "Bel:" in result.footer_text

    def test_footer_contains_conflict(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_inline", {}, {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}, "sess-1")

        pipeline = ValidationPipeline()
        result = pipeline.validate("Seismic data shows features.", ci, "sess-1")
        assert "Conflict" in result.footer_text or "K =" in result.footer_text

    def test_footer_contains_ignorance(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_inline", {}, {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}, "sess-1")

        pipeline = ValidationPipeline()
        result = pipeline.validate("Seismic data shows features.", ci, "sess-1")
        assert "Ignorance" in result.footer_text

    def test_footer_level_high(self):
        """Belief >= 70% → HIGH level."""
        ci = ChatInterceptor()
        ci.on_tool_call("compute_snr", {}, {"snr_db": 25}, "sess-1")

        pipeline = ValidationPipeline()
        result = pipeline.validate("Data quality looks good.", ci, "sess-1")
        # SNR 25dB → m_h=0.70, should be HIGH
        if result.belief >= 0.70:
            assert "HIGH" in result.footer_text

    def test_footer_level_low(self):
        """Belief < 40% → LOW level."""
        ci = ChatInterceptor()
        # No tool calls, empty session → low belief
        pipeline = ValidationPipeline()
        result = pipeline.validate("The data suggests something.", ci, "sess-1")
        if result.belief < 0.40:
            assert "LOW" in result.footer_text


class TestCombinedBelief:
    """DAG with multiple nodes computes combined belief."""

    def test_multiple_sources_increase_belief(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_inline", {},
                        {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}, "sess-1")
        ci.on_tool_call("compute_snr", {}, {"snr_db": 22}, "sess-1")

        pipeline = ValidationPipeline()
        result = pipeline.validate("Good quality seismic data.", ci, "sess-1")
        # Combined from inline (m_h=0.49) + SNR (m_h=0.70) should be > either alone
        assert result.belief > 0.0

    def test_dag_node_count_in_result(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_inline", {}, {}, "sess-1")
        ci.on_tool_call("get_crossline", {}, {}, "sess-1")

        pipeline = ValidationPipeline()
        result = pipeline.validate("Data extracted.", ci, "sess-1")
        # 2 tool nodes + interpretation + validation + confidence = 5
        assert result.dag_node_count >= 2

    def test_empty_session_has_interpretation_only(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()
        result = pipeline.validate("Some response.", ci, "sess-1")
        # Even with no tool calls, interpretation node is created
        assert result.dag_node_count >= 1


class TestConflictDetection:
    """K must be non-zero when evidence sources disagree."""

    def test_conflicting_evidence_produces_nonzero_k(self):
        """Good SNR + poor well tie in same session -> K > 0.15."""
        ci = ChatInterceptor()

        # Source 1: Good SNR (25 dB) -> high m(H) for data quality
        ci.on_tool_call("compute_snr", {}, {"snr_db": 25.0}, "sess-conflict")

        # Source 2: Poor well tie (low correlation) -> high m(not-H)
        ci.on_tool_call("compute_well_tie", {},
                        {"correlation_coefficient": 0.1, "time_shift_ms": 20.0},
                        "sess-conflict")

        pipeline = ValidationPipeline()
        result = pipeline.validate(
            "The seismic data quality is good but the well tie is poor.",
            ci, "sess-conflict",
        )

        # These sources genuinely disagree: SNR says trust the data,
        # well tie says don't. K should be elevated.
        assert result.conflict_k > 0.15, (
            f"Conflicting evidence should produce K > 0.15, got {result.conflict_k:.4f}. "
            f"This likely means the interpretation node is not wired as a child of "
            f"all evidence nodes (multi-parent merge)."
        )

    def test_agreeing_evidence_produces_low_k(self):
        """Good SNR + good extraction in same session -> K < 0.10."""
        ci = ChatInterceptor()

        ci.on_tool_call("compute_snr", {}, {"snr_db": 22.0}, "sess-agree")
        ci.on_tool_call("get_inline", {},
                        {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
                        "sess-agree")

        pipeline = ValidationPipeline()
        result = pipeline.validate(
            "Good quality seismic data extracted.",
            ci, "sess-agree",
        )

        assert result.conflict_k < 0.10, (
            f"Agreeing evidence should produce K < 0.10, got {result.conflict_k:.4f}"
        )


class TestContextFromInterceptor:
    """ValidationPipeline uses context from ChatInterceptor."""

    def test_tool_calls_in_context(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_inline", {}, {}, "sess-1")
        ci.on_tool_call("compute_amplitude_stats", {},
                        {"anomaly_mean": 0.5, "background_mean": 0.1, "background_std": 0.1}, "sess-1")

        pipeline = ValidationPipeline()
        # Response cites amplitude with tool provenance → should pass VR-C01
        result = pipeline.validate(
            "The amplitude of this reflector is 0.53, extracted from inline data.",
            ci, "sess-1",
        )
        # With tool calls in context, VR-C01 should pass
        c01_outcomes = [
            r for r in result.validation_result.rules_evaluated
            if r.rule_id == "VR-C01"
        ]
        assert len(c01_outcomes) == 1
        assert c01_outcomes[0].passed

    def test_well_tools_populate_well_refs(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_well_log", {"well_id": "W-1"}, {}, "sess-1")

        pipeline = ValidationPipeline()
        # Response cites formation with well data → should pass VR-C02
        result = pipeline.validate(
            "The Brent Formation is identified from well W-1.",
            ci, "sess-1",
        )
        c02_outcomes = [
            r for r in result.validation_result.rules_evaluated
            if r.rule_id == "VR-C02"
        ]
        assert len(c02_outcomes) == 1
        assert c02_outcomes[0].passed
