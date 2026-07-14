"""Tests for VERITY ChatInterceptor.

Verifies that each tool call creates an ActivityInstance, computes mass
from real tool results, and builds the session DAG correctly.

Reference: SDD Section 11.1
"""

import pytest
from datetime import datetime, UTC

from verity.integration.chat_interceptor import ChatInterceptor


class TestToolCallCreatesActivityInstance:
    """on_tool_call() creates an ActivityInstance with correct template."""

    def test_seismic_extraction_tool(self):
        ci = ChatInterceptor()
        result = {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}
        ai = ci.on_tool_call("get_inline", {"survey_id": "test", "inline_number": 2150}, result, "sess-1")
        assert ai.template_id == "seismic_extraction"
        assert ai.evidence_group == "seismic_view"
        assert ai.session_id == "sess-1"

    def test_amplitude_stats_tool(self):
        ci = ChatInterceptor()
        result = {"anomaly_mean": 0.5, "background_mean": 0.1, "background_std": 0.1}
        ai = ci.on_tool_call("compute_amplitude_stats", {}, result, "sess-1")
        assert ai.template_id == "amplitude_analysis"
        assert ai.evidence_group == "seismic_attribute"

    def test_snr_tool(self):
        ci = ChatInterceptor()
        result = {"snr_db": 22.0}
        ai = ci.on_tool_call("compute_snr", {}, result, "sess-1")
        assert ai.template_id == "snr_computation"
        assert ai.evidence_group == "seismic_attribute"

    def test_well_log_tool(self):
        ci = ChatInterceptor()
        result = {"null_ratio": 0.01, "value_range": 150.0, "sampling_interval": 0.5}
        ai = ci.on_tool_call("get_well_log", {}, result, "sess-1")
        assert ai.template_id == "log_extraction"
        assert ai.evidence_group == "well_data"

    def test_formation_tops_tool(self):
        ci = ChatInterceptor()
        result = {"num_confirming_curves": 3, "pick_method": "auto"}
        ai = ci.on_tool_call("get_formation_tops", {}, result, "sess-1")
        assert ai.template_id == "formation_pick"
        assert ai.evidence_group == "well_data"

    def test_well_tie_tool(self):
        ci = ChatInterceptor()
        result = {"correlation_coefficient": 0.9, "time_shift_ms": 2.0}
        ai = ci.on_tool_call("compute_well_tie", {}, result, "sess-1")
        assert ai.template_id == "well_seismic_tie"
        assert ai.evidence_group == "well_tie"

    def test_metadata_tool(self):
        ci = ChatInterceptor()
        result = {"survey_name": "Test", "inline_range": [1, 100]}
        ai = ci.on_tool_call("get_survey_metadata", {}, result, "sess-1")
        assert ai.template_id == "metadata_query"

    def test_crossline_maps_to_extraction(self):
        ci = ChatInterceptor()
        result = {"statistics": {"dynamic_range_db": 35, "null_trace_ratio": 0.01}}
        ai = ci.on_tool_call("get_crossline", {}, result, "sess-1")
        assert ai.template_id == "seismic_extraction"

    def test_timeslice_maps_to_extraction(self):
        ci = ChatInterceptor()
        result = {"statistics": {"dynamic_range_db": 30, "null_trace_ratio": 0.0}}
        ai = ci.on_tool_call("get_timeslice", {}, result, "sess-1")
        assert ai.template_id == "seismic_extraction"

    def test_coherence_tool(self):
        ci = ChatInterceptor()
        result = {"coherence_drop": 0.45, "trace_count": 8}
        ai = ci.on_tool_call("compute_coherence", {}, result, "sess-1")
        assert ai.template_id == "coherence_check"
        assert ai.evidence_group == "seismic_attribute"

    def test_lateral_continuity_tool(self):
        ci = ChatInterceptor()
        result = {"continuity_ratio": 0.8, "amplitude_correlation": 0.75}
        ai = ci.on_tool_call("compute_lateral_continuity", {}, result, "sess-1")
        assert ai.template_id == "spatial_analysis"
        assert ai.evidence_group == "seismic_attribute"


class TestMassComputationFromResult:
    """on_tool_call() computes mass function from real tool result data."""

    def test_seismic_extraction_discovery_is_passthrough(self):
        """Image display tools (discovery intent) produce zero belief."""
        ci = ChatInterceptor()
        result = {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}
        ai = ci.on_tool_call("get_inline", {}, result, "sess-1")
        # Discovery tools → passthrough mass (viewing is not evidence)
        assert ai.mass.m_h == 0.0
        assert ai.mass.m_not_h == 0.0
        assert abs(ai.mass.m_theta - 1.0) < 1e-9

    def test_amplitude_analysis_mass_computed(self):
        ci = ChatInterceptor()
        # contrast_ratio = |0.5 - 0.1| / 0.1 = 4.0 → >= 3.0 → m(H) = 0.60
        result = {"anomaly_mean": 0.5, "background_mean": 0.1, "background_std": 0.1}
        ai = ci.on_tool_call("compute_amplitude_stats", {}, result, "sess-1")
        assert abs(ai.mass.m_h - 0.60) < 0.01

    def test_snr_mass_computed(self):
        ci = ChatInterceptor()
        result = {"snr_db": 22.0}
        ai = ci.on_tool_call("compute_snr", {}, result, "sess-1")
        # snr_db >= 20 → m(H) = 0.70
        assert abs(ai.mass.m_h - 0.70) < 0.01

    def test_coherence_mass_computed(self):
        ci = ChatInterceptor()
        result = {"coherence_drop": 0.45, "trace_count": 8}
        ai = ci.on_tool_call("compute_coherence", {}, result, "sess-1")
        # drop >= 0.4, count >= 5 → m(H) = 0.55
        assert abs(ai.mass.m_h - 0.55) < 0.01

    def test_missing_stats_gives_passthrough_mass(self):
        ci = ChatInterceptor()
        result = {"some_other_key": "value"}
        ai = ci.on_tool_call("get_inline", {}, result, "sess-1")
        # Fallback: m(H)=0, m(¬H)=0, m(Θ)=1.0
        assert ai.mass.m_h == 0.0
        assert ai.mass.m_not_h == 0.0
        assert abs(ai.mass.m_theta - 1.0) < 1e-9

    def test_well_log_discovery_is_passthrough(self):
        """Well log retrieval is discovery — passthrough mass."""
        ci = ChatInterceptor()
        result = {"null_ratio": 0.01, "value_range": 150.0, "sampling_interval": 0.5}
        ai = ci.on_tool_call("get_well_log", {}, result, "sess-1")
        assert ai.mass.m_h == 0.0
        assert abs(ai.mass.m_theta - 1.0) < 1e-9

    def test_well_tie_mass_computed(self):
        ci = ChatInterceptor()
        result = {"correlation_coefficient": 0.9, "time_shift_ms": 2.0}
        ai = ci.on_tool_call("compute_well_tie", {}, result, "sess-1")
        # Strong correlation: 0.9 * 1.0 * 0.7 cap = 0.63
        assert abs(ai.mass.m_h - 0.63) < 0.01

    def test_track_horizon_tool_maps_to_horizon_validation(self):
        ci = ChatInterceptor()
        result = {"residual_ms": 2.0, "coverage": 0.95, "polarity": "peak"}
        ai = ci.on_tool_call("track_horizon", {}, result, "sess-1")
        assert ai.template_id == "horizon_validation"
        # Correlated with the well tie (same well + section) for source-independence.
        assert ai.evidence_group == "well_tie"

    def test_track_horizon_mass_computed(self):
        ci = ChatInterceptor()
        # Tight residual + high coverage → strong belief (0.9 * 1.0 * 0.70 cap = 0.63).
        result = {"residual_ms": 2.0, "coverage": 0.95}
        ai = ci.on_tool_call("track_horizon", {}, result, "sess-1")
        assert abs(ai.mass.m_h - 0.63) < 0.01
        # Horizon far from the tie → disbelief.
        far = ci.on_tool_call("track_horizon", {}, {"residual_ms": 40.0, "coverage": 0.95}, "sess-1")
        assert far.mass.m_not_h > 0.3 and far.mass.m_h < 0.2

    def test_seismic_cop_validation_metadata_discovery_passthrough(self):
        """Discovery tools produce passthrough even with rich stats."""
        ci = ChatInterceptor()
        result = {
            "_seismic_cop_validation": {
                "dynamic_range_db": 42,
                "null_trace_ratio": 0.0,
            }
        }
        ai = ci.on_tool_call("get_inline", {}, result, "sess-1")
        # Discovery intent overrides mass computation
        assert ai.mass.m_h == 0.0
        assert abs(ai.mass.m_theta - 1.0) < 1e-9


class TestTimesliceExtractionMass:
    """Timeslice image extraction is discovery — produces passthrough mass.

    Image display tools do not generate evidence. Only analysis tools
    (compute_snr, extract_window, etc.) produce belief.
    """

    def test_timeslice_discovery_is_passthrough(self):
        """Image extraction is discovery — passthrough even with rich stats."""
        ci = ChatInterceptor()
        result = {
            "statistics": {
                "amplitude_range": [-5000.0, 5000.0],
                "mean_amplitude": 0.0,
                "std_amplitude": 100.0,
                "null_traces": 0,
                "null_trace_ratio": 0.0,
                "dynamic_range_db": 34.0,
            },
            "dimensions": {"inlines": 100, "crosslines": 200},
        }
        ai = ci.on_tool_call("extract_timeslice_image", {}, result, "sess-1")
        assert ai.template_id == "seismic_extraction"
        assert ai.mass.m_h == 0.0, "Discovery tools produce zero belief"
        assert abs(ai.mass.m_theta - 1.0) < 1e-9

    def test_timeslice_without_dr_is_passthrough(self):
        """If tool doesn't provide dynamic_range_db, interceptor does NOT estimate it."""
        ci = ChatInterceptor()
        result = {
            "statistics": {
                "amplitude_range": [-2000.0, 8000.0],
                "mean_amplitude": 100.0,
                "std_amplitude": 500.0,
            }
        }
        ai = ci.on_tool_call("extract_timeslice_image", {}, result, "sess-1")
        assert ai.template_id == "seismic_extraction"
        assert ai.mass.m_h == 0.0
        assert abs(ai.mass.m_theta - 1.0) < 1e-9

    def test_high_dr_still_passthrough_for_discovery(self):
        """Even excellent dynamic range doesn't produce belief for display tools."""
        ci = ChatInterceptor()
        result = {"statistics": {"dynamic_range_db": 45.0, "null_trace_ratio": 0.0}}
        ai = ci.on_tool_call("extract_timeslice_image", {}, result, "sess-1")
        assert ai.mass.m_h == 0.0, "Discovery overrides mass computation"

    def test_low_dr_passthrough_for_discovery(self):
        """Low dynamic range display tool is still passthrough."""
        ci = ChatInterceptor()
        result = {"statistics": {"dynamic_range_db": 6.35, "null_trace_ratio": 0.0}}
        ai = ci.on_tool_call("extract_timeslice_image", {}, result, "sess-1")
        assert ai.mass.m_h == 0.0


class TestExtractTraceAtWellMass:
    """extract_trace_at_well must produce non-passthrough mass when statistics are present.

    Root Cause 2: extract_trace_at_well returns trace metadata but no
    dynamic_range_db or null_trace_ratio, so the seismic_extraction_mass
    function never fires — every trace extraction is passthrough.

    Fix: MCP server computes quality stats from the trace buffer and
    includes them under 'statistics' in the response metadata.
    """

    def test_trace_discovery_is_passthrough(self):
        """extract_trace_at_well is discovery — passthrough even with stats."""
        ci = ChatInterceptor()
        result = {
            "survey_id": "sd://test/survey",
            "well_name": "15/9-F-11 B",
            "well_position": {"inline": 10151, "crossline": 2276},
            "trace": {"sample_count": 1126, "sample_start": 0, "sample_end": 4500},
            "statistics": {
                "dynamic_range_db": 12.5,
                "null_trace_ratio": 0.0,
                "amplitude_range": [-0.057, 0.051],
                "mean_amplitude": -0.0002,
                "std_amplitude": 0.018,
            },
        }
        ai = ci.on_tool_call("extract_trace_at_well", {"survey_id": "sd://test/survey"}, result, "sess-1")
        assert ai.template_id == "seismic_extraction"
        assert ai.mass.m_h == 0.0, "Discovery tools produce zero belief"
        assert abs(ai.mass.m_theta - 1.0) < 1e-9

    def test_trace_without_statistics_is_passthrough(self):
        """Without statistics, extract_trace_at_well should still be passthrough."""
        ci = ChatInterceptor()
        result = {
            "survey_id": "sd://test/survey",
            "well_name": "15/9-F-11 B",
            "well_position": {"inline": 10151, "crossline": 2276},
            "trace": {"sample_count": 1126},
        }
        ai = ci.on_tool_call("extract_trace_at_well", {}, result, "sess-1")
        assert ai.template_id == "seismic_extraction"
        assert ai.mass.m_h == 0.0, "Without statistics, should be passthrough"

    def test_trace_discovery_not_tracked_as_evidence(self):
        """Discovery tools not counted as evidence."""
        ci = ChatInterceptor()
        result = {
            "statistics": {
                "dynamic_range_db": 12.5,
                "null_trace_ratio": 0.0,
            },
        }
        ai = ci.on_tool_call("extract_trace_at_well", {"survey_id": "s1"}, result, "sess-1")
        evidence_ids = ci.get_evidence_node_ids("sess-1")
        assert ai.id not in evidence_ids


class TestDAGBuilding:
    """Sequential tool calls build correct DAG with edges."""

    def test_sequential_calls_create_chain(self):
        ci = ChatInterceptor()
        r1 = {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}
        r2 = {"statistics": {"dynamic_range_db": 36, "null_trace_ratio": 0.01}}
        r3 = {"coherence_drop": 0.45, "trace_count": 8}

        ai1 = ci.on_tool_call("get_inline", {}, r1, "sess-1")
        ai2 = ci.on_tool_call("get_crossline", {}, r2, "sess-1")
        ai3 = ci.on_tool_call("compute_coherence", {}, r3, "sess-1")

        dag = ci.get_dag("sess-1")
        assert dag.node_count == 3
        # Check parent relationships
        parents_of_3 = [p.id for p in dag.get_parents(ai3.id)]
        assert ai2.id in parents_of_3

    def test_first_tool_call_is_root(self):
        ci = ChatInterceptor()
        ai1 = ci.on_tool_call("get_survey_metadata", {}, {}, "sess-1")
        dag = ci.get_dag("sess-1")
        roots = dag.get_roots()
        assert len(roots) == 1
        assert roots[0].id == ai1.id

    def test_dag_has_correct_edge_count(self):
        """Data-dependency edges: metadata → extraction → attribute."""
        ci = ChatInterceptor()
        ci.on_tool_call("get_survey_metadata", {"survey_id": "S1"}, {"survey_id": "S1"}, "sess-1")
        ci.on_tool_call("get_inline", {"survey_id": "S1"}, {"survey_id": "S1"}, "sess-1")
        ci.on_tool_call("compute_coherence", {"survey_id": "S1"}, {}, "sess-1")
        dag = ci.get_dag("sess-1")
        assert dag.edge_count == 2  # metadata→extraction, extraction→attribute

    def test_parallel_extractions_are_siblings(self):
        """Two extractions from the same survey share a metadata parent, not chained."""
        ci = ChatInterceptor()
        ci.on_tool_call("get_survey_metadata", {"survey_id": "S1"}, {"survey_id": "S1"}, "sess-1")
        ci.on_tool_call("get_inline", {"survey_id": "S1"}, {"survey_id": "S1"}, "sess-1")
        ci.on_tool_call("get_crossline", {"survey_id": "S1"}, {"survey_id": "S1"}, "sess-1")
        dag = ci.get_dag("sess-1")
        # Both extractions are children of metadata, not chained
        assert dag.edge_count == 2  # metadata→inline, metadata→crossline
        roots = dag.get_roots()
        assert len(roots) == 1  # single metadata root


class TestUnknownToolHandling:
    """Unknown tools get default template with passthrough mass."""

    def test_unknown_tool_passthrough(self):
        ci = ChatInterceptor()
        ai = ci.on_tool_call("some_unknown_tool", {"arg": "val"}, {"result": 42}, "sess-1")
        assert ai.template_id == "metadata_query"
        assert ai.mass.m_theta == 1.0
        assert ai.mass.m_h == 0.0

    def test_unknown_tool_still_added_to_dag(self):
        ci = ChatInterceptor()
        ci.on_tool_call("some_unknown_tool", {}, {}, "sess-1")
        dag = ci.get_dag("sess-1")
        assert dag.node_count == 1


class TestSessionScoping:
    """Different sessions maintain separate DAGs."""

    def test_separate_sessions(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_inline", {}, {}, "sess-1")
        ci.on_tool_call("get_inline", {}, {}, "sess-1")
        ci.on_tool_call("get_inline", {}, {}, "sess-2")

        dag1 = ci.get_dag("sess-1")
        dag2 = ci.get_dag("sess-2")
        assert dag1.node_count == 2
        assert dag2.node_count == 1

    def test_empty_session_returns_empty_dag(self):
        ci = ChatInterceptor()
        dag = ci.get_dag("nonexistent")
        assert dag.node_count == 0


class TestSessionContext:
    """get_session_context() builds the context dict for rule engine."""

    def test_tool_calls_tracked(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_inline", {}, {}, "sess-1")
        ci.on_tool_call("compute_snr", {}, {"snr_db": 20}, "sess-1")
        ctx = ci.get_session_context("sess-1")
        assert "get_inline" in ctx["tool_calls_made"]
        assert "compute_snr" in ctx["tool_calls_made"]

    def test_well_data_refs_tracked(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_well_log", {"well_id": "W-1"}, {}, "sess-1")
        ctx = ci.get_session_context("sess-1")
        assert len(ctx["well_data_refs"]) > 0

    def test_source_count(self):
        ci = ChatInterceptor()
        ci.on_tool_call("get_inline", {}, {}, "sess-1")
        ci.on_tool_call("get_crossline", {}, {}, "sess-1")
        ci.on_tool_call("compute_snr", {}, {}, "sess-1")
        ctx = ci.get_session_context("sess-1")
        assert ctx["source_count"] == 3

    def test_empty_session_context(self):
        ci = ChatInterceptor()
        ctx = ci.get_session_context("nonexistent")
        assert ctx["tool_calls_made"] == []
        assert ctx["source_count"] == 0


# ---------------------------------------------------------------------------
# Phase 3: Persistence wiring tests
# ---------------------------------------------------------------------------


class TestFormationTopFromWellInfo:
    """RC5: osdu_get_well_info with formation tops should create a formation_pick node.

    osdu_get_well_info returns formation tops but maps to metadata_query.
    When tops are present, the interceptor creates an additional
    formation_pick node as discovery (passthrough mass, no belief).
    Actual belief is produced only by confirm_formation_tops (analysis tool).
    """

    def test_well_info_with_tops_creates_formation_node(self):
        """osdu_get_well_info returning formation_tops should create 2 nodes:
        metadata + formation_pick (passthrough)."""
        ci = ChatInterceptor()
        result = {
            "well": {"id": "well-1", "name": "15/9-F-11 B"},
            "formation_tops": [
                {"MarkerName": "Hugin VOLVE Top", "MarkerMeasuredDepth": 3467.47},
                {"MarkerName": "Draupne Fm.", "MarkerMeasuredDepth": 3350.98},
            ],
        }
        ai = ci.on_tool_call("osdu_get_well_info", {"well_name": "15/9-F-11 B"}, result, "sess-1")

        dag = ci.get_dag("sess-1")
        # Should have 2 nodes: metadata_query + formation_pick
        assert dag.node_count == 2, (
            f"Expected 2 nodes (metadata + formation_pick), got {dag.node_count}"
        )

        # Find the formation_pick node — should be passthrough (discovery)
        formation_nodes = [n for n in dag.topological_sort()
                          if n.template_id == "formation_pick"]
        assert len(formation_nodes) == 1
        assert formation_nodes[0].evidence_group == "well_data"
        assert formation_nodes[0].mass.m_h == 0.0, (
            "Formation pick from discovery should be passthrough (0% belief)"
        )

    def test_well_info_without_tops_no_extra_node(self):
        """Without formation_tops, only the metadata node is created."""
        ci = ChatInterceptor()
        result = {
            "well": {"id": "well-1", "name": "Test"},
            "formation_tops": [],
        }
        ci.on_tool_call("osdu_get_well_info", {}, result, "sess-1")
        dag = ci.get_dag("sess-1")
        assert dag.node_count == 1  # just metadata

    def test_formation_node_is_tracked(self):
        """Formation pick node should be tracked in the DAG."""
        ci = ChatInterceptor()
        result = {
            "well": {"id": "well-1"},
            "formation_tops": [
                {"MarkerName": "Hugin", "MarkerMeasuredDepth": 3467},
            ],
        }
        ci.on_tool_call("osdu_get_well_info", {}, result, "sess-1")
        dag = ci.get_dag("sess-1")
        formation_nodes = [n for n in dag.topological_sort()
                          if n.template_id == "formation_pick"]
        assert len(formation_nodes) == 1, "Formation pick node should be in the DAG"


class TestWellLogQualityMetrics:
    """RC4: osdu_get_well_logs must produce non-passthrough mass when quality metrics present.

    The endpoint returns raw curve data. Quality metrics (null_ratio,
    value_range, sampling_interval) must be computed from the curves
    and included in the response for log_curve_quality_mass to fire.
    """

    def test_well_logs_discovery_is_passthrough(self):
        """osdu_get_well_logs is discovery — passthrough even with quality metrics."""
        ci = ChatInterceptor()
        result = {
            "well_name": "15/9-F-11 B",
            "curves": {"DEPTH": [3400, 3401], "GR": [45.2, 52.1]},
            "null_ratio": 0.02,
            "value_range": 98.5,
            "sampling_interval": 0.1,
        }
        ai = ci.on_tool_call("osdu_get_well_logs", {}, result, "sess-1")
        assert ai.template_id == "log_extraction"
        assert ai.evidence_group == "well_data"
        assert ai.mass.m_h == 0.0, "Discovery tools produce zero belief"

    def test_well_logs_without_quality_metrics_is_passthrough(self):
        """Without quality metrics, well log call should be passthrough."""
        ci = ChatInterceptor()
        result = {
            "well_name": "15/9-F-11 B",
            "curves": {"DEPTH": [3400, 3401], "GR": [45.2, 52.1]},
            "row_count": 2,
        }
        ai = ci.on_tool_call("osdu_get_well_logs", {}, result, "sess-1")
        assert ai.mass.m_h == 0.0, "Without quality metrics should be passthrough"

    def test_well_logs_discovery_not_tracked_as_evidence(self):
        """Discovery tools produce passthrough mass — not counted as evidence."""
        ci = ChatInterceptor()
        result = {
            "null_ratio": 0.01,
            "value_range": 150.0,
            "sampling_interval": 0.1,
        }
        ai = ci.on_tool_call("osdu_get_well_logs", {}, result, "sess-1")
        evidence_ids = ci.get_evidence_node_ids("sess-1")
        # Discovery nodes are in the DAG but have zero mass → not evidence
        assert ai.id not in evidence_ids


class TestExtractWindowMassFunction:
    """RC3: extract_window must produce non-passthrough mass from contrast_ratio.

    extract_window computes contrast_ratio (window vs background z-score)
    which maps to amplitude_analysis_mass. It should map to amplitude_analysis
    template and its window_stats should be accessible to _extract_stats.
    """

    def test_extract_window_with_contrast_ratio_fires_mass(self):
        """extract_window returning contrast_ratio should produce real mass."""
        ci = ChatInterceptor()
        result = {
            "contrast_ratio": 3.5,
            "window_stats": {"mean": 500.0, "std": 120.0, "rms": 515.0},
            "background_stats": {"mean": 100.0, "std": 80.0},
            "comparison": {"z_score": 5.0},
        }
        ai = ci.on_tool_call("extract_window", {"survey_id": "s1"}, result, "sess-1")
        assert ai.mass.m_h > 0.0, (
            "extract_window with contrast_ratio should produce non-passthrough mass"
        )
        assert ai.mass.m_theta < 1.0

    def test_extract_window_maps_to_seismic_attribute(self):
        """extract_window computes contrast_ratio → should be in seismic_attribute group."""
        ci = ChatInterceptor()
        result = {"contrast_ratio": 2.0}
        ai = ci.on_tool_call("extract_window", {"survey_id": "s1"}, result, "sess-1")
        assert ai.evidence_group == "seismic_attribute", (
            "extract_window computes amplitude analysis (contrast_ratio) "
            "and should be in seismic_attribute evidence group"
        )

    def test_extract_window_without_contrast_ratio_is_passthrough(self):
        """Without contrast_ratio, extract_window should be passthrough."""
        ci = ChatInterceptor()
        result = {
            "window_stats": {"mean": 500.0, "std": 120.0},
            "background_stats": None,
        }
        ai = ci.on_tool_call("extract_window", {}, result, "sess-1")
        assert ai.mass.m_h == 0.0

    def test_window_stats_accessible_to_extract_stats(self):
        """_extract_stats should find keys nested under window_stats."""
        from verity.integration.chat_interceptor import _extract_stats
        result = {
            "window_stats": {
                "dynamic_range_db": 30.0,
                "null_trace_ratio": 0.01,
            },
        }
        stats = _extract_stats(result)
        assert stats.get("dynamic_range_db") == 30.0
        assert stats.get("null_trace_ratio") == 0.01


class TestAmplitudeAnalysisContrastRatioRouting:
    """Phase 1A: detect_outliers and extract_window must produce contrast_ratio
    that flows through to amplitude_analysis_mass for non-passthrough belief."""

    def test_detect_outliers_with_contrast_ratio_fires_amplitude_mass(self):
        """detect_outliers returns contrast_ratio → amplitude_analysis_mass produces real mass."""
        ci = ChatInterceptor()
        result = {
            "contrast_ratio": 3.5,
            "outliers": [],
            "clusters": [],
            "statistics": {
                "total_outliers": 10,
                "volume_mean": 0.0,
                "volume_std": 100.0,
            },
        }
        ai = ci.on_tool_call("detect_outliers", {"survey_id": "S1"}, result, "sess-1")
        assert ai.template_id == "amplitude_analysis"
        # contrast_ratio=3.5 >= 3.0 (sigma_strong) → m(H)=0.60
        assert abs(ai.mass.m_h - 0.60) < 0.01
        assert ai.mass.m_theta < 1.0, "Should not be passthrough"

    def test_detect_outliers_with_moderate_contrast_ratio(self):
        """contrast_ratio=2.5 → notable tier → m(H)=0.45."""
        ci = ChatInterceptor()
        result = {"contrast_ratio": 2.5}
        ai = ci.on_tool_call("detect_outliers", {}, result, "sess-1")
        assert abs(ai.mass.m_h - 0.45) < 0.01

    def test_detect_outliers_without_contrast_ratio_is_passthrough(self):
        """Without contrast_ratio, amplitude_analysis_mass can't fire → passthrough."""
        ci = ChatInterceptor()
        result = {
            "outliers": [],
            "clusters": [],
            "statistics": {"total_outliers": 0, "volume_mean": 0.0, "volume_std": 100.0},
        }
        ai = ci.on_tool_call("detect_outliers", {}, result, "sess-1")
        assert ai.mass.m_h == 0.0
        assert abs(ai.mass.m_theta - 1.0) < 1e-9

    def test_extract_window_result_contains_contrast_ratio(self):
        """extract_window must include contrast_ratio at top level for downstream use."""
        # This test verifies the compute agent output format, not interceptor routing.
        # extract_window maps to seismic_extraction (not amplitude_analysis),
        # but contrast_ratio should still be present in output for other consumers.
        from verity.integration.chat_interceptor import _extract_stats

        tool_result = {
            "contrast_ratio": 2.8,
            "window_stats": {"mean": 500.0, "std": 120.0},
            "background_stats": {"mean": 100.0, "std": 80.0},
            "comparison": {"z_score": 5.0, "mean_ratio": 5.0},
        }
        stats = _extract_stats(tool_result)
        assert "contrast_ratio" in stats
        assert abs(stats["contrast_ratio"] - 2.8) < 0.01

    def test_diagnostics_include_contrast_ratio_for_detect_outliers(self):
        """Diagnostics should show contrast_ratio inputs when available."""
        ci = ChatInterceptor()
        result = {"contrast_ratio": 3.2}
        ai = ci.on_tool_call("detect_outliers", {}, result, "sess-1")
        diag = ai.parameters.get("_diagnostics", {})
        assert diag.get("inputs", {}).get("contrast_ratio") is not None


class TestPersistenceWiring:
    """ChatInterceptor persists nodes/edges to PersistenceStore when provided."""

    def test_on_tool_call_persists_to_store(self):
        from verity.persistence.memory_store import InMemoryStore

        store = InMemoryStore()
        ci = ChatInterceptor(store=store)
        result = {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}
        ci.on_tool_call("get_inline", {"inline": 2150}, result, "sess-1")

        dag = store.load_dag("sess-1")
        assert dag.node_count == 1

    def test_edges_persisted(self):
        from verity.persistence.memory_store import InMemoryStore

        store = InMemoryStore()
        ci = ChatInterceptor(store=store)
        ci.on_tool_call("get_inline", {}, {}, "sess-1")
        ci.on_tool_call("compute_snr", {}, {"snr_db": 20}, "sess-1")

        dag = store.load_dag("sess-1")
        assert dag.node_count == 2
        assert dag.edge_count == 1

    def test_interceptor_without_store_still_works(self):
        """store=None → in-memory only, backward compatible."""
        ci = ChatInterceptor()  # no store
        ci.on_tool_call("get_inline", {}, {}, "sess-1")
        dag = ci.get_dag("sess-1")
        assert dag.node_count == 1

    def test_sync_adapter_called_on_tool_call(self):
        from unittest.mock import MagicMock

        mock_sync = MagicMock()
        mock_sync.sync_node.return_value = "osdu:id:1"
        ci = ChatInterceptor(sync_adapter=mock_sync)

        ci.on_tool_call("get_inline", {}, {}, "sess-1")
        mock_sync.sync_node.assert_called_once()

    def test_sync_adapter_optional(self):
        """No sync adapter → no error."""
        ci = ChatInterceptor()  # no sync_adapter
        ci.on_tool_call("get_inline", {}, {}, "sess-1")
        # Should work fine without sync adapter
