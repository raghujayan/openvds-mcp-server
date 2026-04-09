"""Regression tests for VERITY demo scenarios.

These tests exercise the full pipeline (ChatInterceptor → ValidationPipeline → DAG)
with realistic tool results matching the Volve demo. They verify structural properties
AND baseline values computed from the current implementation.

Baseline values were computed by verity/tests/compute_demo_baselines.py on 2026-04-09.
Tolerance bands: ±20% relative on belief values, allowing minor tuning without breaking
tests while catching structural regressions (e.g., interpretation model changes,
combination logic bugs, mass function rewrites).

To recompute baselines after intentional changes:
    python3 -m verity.tests.compute_demo_baselines

Reference: docs/VERITY_DEMO_SCENARIOS.md
Marked @pytest.mark.e2e — run selectively with: pytest -m e2e
"""

import pytest

from verity.integration.chat_interceptor import ChatInterceptor
from verity.integration.validation_pipeline import ValidationPipeline


def _within_tolerance(actual, baseline, tolerance=0.20):
    """Check if actual is within ±tolerance (relative) of baseline."""
    if baseline == 0:
        return actual < 0.02  # absolute tolerance for zero baseline
    lower = baseline * (1 - tolerance)
    upper = baseline * (1 + tolerance)
    return lower <= actual <= upper


# =====================================================================
# Scenario 1: Progressive Confidence Building
# =====================================================================

# Baselines computed 2026-04-09 from compute_demo_baselines.py
_S1_BASELINES = {
    "turn1": {"belief": 0.0806, "conflict_k": 0.0049, "ignorance": 0.8241},
    "turn2": {"belief": 0.2550, "conflict_k": 0.0105, "ignorance": 0.6936},
    "turn3": {"belief": 0.6302, "conflict_k": 0.0809, "ignorance": 0.2499},
    "turn4": {"belief": 0.7433, "conflict_k": 0.0812, "ignorance": 0.1552},
}


@pytest.fixture
def scenario_1_results():
    """Run full 4-turn progressive confidence scenario."""
    ci = ChatInterceptor()
    pipeline = ValidationPipeline()
    session = "regtest-s1"
    results = {}

    # Turn 1: Well info + formation tops
    ci.on_tool_call(
        "osdu_get_well_info",
        {"well_name": "15/9-F-11 B"},
        {
            "well": {"id": "well-1", "name": "15/9-F-11 B"},
            "formation_tops": [
                {"MarkerName": "Hugin VOLVE Top", "MarkerMeasuredDepth": 3467.47},
                {"MarkerName": "Draupne Fm.", "MarkerMeasuredDepth": 3350.98},
            ],
        },
        session,
    )
    results["turn1"] = pipeline.validate(
        "Well 15/9-F-11 B is located in the Volve field with Hugin formation at 3467m.",
        ci, session,
    )

    # Turn 2: Seismic trace extraction
    ci.on_tool_call(
        "osdu_search_surveys", {"name_filter": "Volve"},
        {"surveys": [{"name": "VolveCompressedWithCRS"}]},
        session,
    )
    ci.on_tool_call(
        "extract_trace_at_well",
        {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS"},
        {
            "survey_id": "sd://opendes/converter/VolveCompressedWithCRS",
            "well_position": {"inline": 10151, "crossline": 2276, "inside_survey": True},
            "trace": {"sample_count": 1126, "sample_start": 0, "sample_end": 4500},
            "statistics": {
                "dynamic_range_db": 12.69,
                "null_trace_ratio": 0.0,
                "amplitude_range": [-0.063, 0.068],
                "mean_amplitude": -0.0002,
                "std_amplitude": 0.018,
            },
        },
        session,
    )
    results["turn2"] = pipeline.validate(
        "Seismic trace extracted at well location. Dynamic range 12.7 dB.",
        ci, session,
    )

    # Turn 3: Quantitative seismic analysis
    ci.on_tool_call(
        "extract_window",
        {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS",
         "inline_range": [10145, 10155], "crossline_range": [2270, 2280],
         "sample_range": [625, 675]},
        {
            "contrast_ratio": 0.007,
            "window_stats": {"mean": -0.000193, "std": 0.0184, "rms": 0.0184},
            "background_stats": {"mean": -0.000026, "std": 0.0243},
            "comparison": {"z_score": -0.007, "std_ratio": 0.756},
            "data_quality": {"window": {"clean_ratio": 1.0}},
        },
        session,
    )
    ci.on_tool_call(
        "compute_snr",
        {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS",
         "signal_inline_range": [10145, 10155], "signal_crossline_range": [2270, 2280],
         "signal_sample_range": [625, 675], "noise_sample_range": [25, 75]},
        {"snr_db": 17.9, "signal_rms": 0.0186, "noise_rms": 0.00236},
        session,
    )
    results["turn3"] = pipeline.validate(
        "SNR of 17.9 dB indicates good data quality. Window analysis shows moderate amplitude.",
        ci, session,
    )

    # Turn 4: Well logs
    ci.on_tool_call(
        "osdu_get_well_logs",
        {"well_name": "15/9-F-11 B", "curves": ["GR", "RHOB", "NPHI"]},
        {
            "well_name": "15/9-F-11 B",
            "curves": {"DEPTH": list(range(3400, 3700)), "GR": [45.0] * 300,
                       "RHOB": [2.4] * 300, "NPHI": [0.2] * 300},
            "row_count": 300,
            "null_ratio": 0.014,
            "value_range": 98.5,
            "sampling_interval": 0.1,
        },
        session,
    )
    results["turn4"] = pipeline.validate(
        "Well logs show clean sand with GR 13-40 API and good porosity.",
        ci, session,
    )

    return results


@pytest.mark.e2e
class TestScenario1ProgressiveConfidence:
    """Scenario 1: Confidence builds monotonically with each evidence layer."""

    def test_monotonic_increase(self, scenario_1_results):
        """Each turn must produce higher belief than the previous."""
        r = scenario_1_results
        assert r["turn2"].belief > r["turn1"].belief, (
            f"Turn 2 should exceed Turn 1: {r['turn2'].belief:.1%} vs {r['turn1'].belief:.1%}"
        )
        assert r["turn3"].belief > r["turn2"].belief, (
            f"Turn 3 should exceed Turn 2: {r['turn3'].belief:.1%} vs {r['turn2'].belief:.1%}"
        )
        assert r["turn4"].belief > r["turn3"].belief, (
            f"Turn 4 should exceed Turn 3: {r['turn4'].belief:.1%} vs {r['turn3'].belief:.1%}"
        )

    def test_turn1_metadata_only_low_belief(self, scenario_1_results):
        """Metadata + formation tops only → low belief, high ignorance."""
        r = scenario_1_results["turn1"]
        assert r.belief < 0.15, f"Metadata-only should be < 15%, got {r.belief:.1%}"
        assert r.ignorance > 0.70, f"Should have high ignorance, got {r.ignorance:.1%}"

    def test_turn2_trace_adds_evidence(self, scenario_1_results):
        """Seismic trace extraction → meaningful belief increase."""
        r = scenario_1_results["turn2"]
        assert r.belief > 0.15, f"Trace extraction should push belief above 15%, got {r.belief:.1%}"

    def test_turn3_attributes_major_jump(self, scenario_1_results):
        """SNR + window analysis → substantial belief (>40%)."""
        r = scenario_1_results["turn3"]
        assert r.belief > 0.40, f"Seismic attributes should push belief above 40%, got {r.belief:.1%}"

    def test_turn4_well_logs_high_confidence(self, scenario_1_results):
        """Cross-group well data → high confidence (>60%)."""
        r = scenario_1_results["turn4"]
        assert r.belief > 0.60, f"Well logs should push belief above 60%, got {r.belief:.1%}"

    def test_ignorance_decreases(self, scenario_1_results):
        """Ignorance must decrease as evidence accumulates."""
        r = scenario_1_results
        assert r["turn4"].ignorance < r["turn1"].ignorance, (
            f"Ignorance should decrease: Turn 4={r['turn4'].ignorance:.1%} vs Turn 1={r['turn1'].ignorance:.1%}"
        )

    def test_turn1_baseline(self, scenario_1_results):
        """Turn 1 belief within ±20% of computed baseline."""
        r = scenario_1_results["turn1"]
        b = _S1_BASELINES["turn1"]
        assert _within_tolerance(r.belief, b["belief"]), (
            f"Turn 1 belief {r.belief:.4f} outside ±20% of baseline {b['belief']:.4f}"
        )

    def test_turn2_baseline(self, scenario_1_results):
        """Turn 2 belief within ±20% of computed baseline."""
        r = scenario_1_results["turn2"]
        b = _S1_BASELINES["turn2"]
        assert _within_tolerance(r.belief, b["belief"]), (
            f"Turn 2 belief {r.belief:.4f} outside ±20% of baseline {b['belief']:.4f}"
        )

    def test_turn3_baseline(self, scenario_1_results):
        """Turn 3 belief within ±20% of computed baseline."""
        r = scenario_1_results["turn3"]
        b = _S1_BASELINES["turn3"]
        assert _within_tolerance(r.belief, b["belief"]), (
            f"Turn 3 belief {r.belief:.4f} outside ±20% of baseline {b['belief']:.4f}"
        )

    def test_turn4_baseline(self, scenario_1_results):
        """Turn 4 belief within ±20% of computed baseline."""
        r = scenario_1_results["turn4"]
        b = _S1_BASELINES["turn4"]
        assert _within_tolerance(r.belief, b["belief"]), (
            f"Turn 4 belief {r.belief:.4f} outside ±20% of baseline {b['belief']:.4f}"
        )


# =====================================================================
# Scenario 2: Conflict Detection
# =====================================================================

_S2_BASELINE = {"belief": 0.7602, "conflict_k": 0.2925}


@pytest.mark.e2e
class TestScenario2ConflictDetection:
    """Scenario 2: Conflicting seismic + well-tie evidence → elevated conflict K."""

    def _run(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()
        session = "regtest-s2"

        ci.on_tool_call("get_inline", {"survey_id": "s1"},
                        {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}, session)
        ci.on_tool_call("compute_snr", {"survey_id": "s1"},
                        {"snr_db": 22.0}, session)
        ci.on_tool_call("compute_well_tie", {"survey_id": "s1"},
                        {"correlation_coefficient": 0.15, "time_shift_ms": 25.0}, session)

        return pipeline.validate(
            "The seismic data quality is good but the well tie shows poor correlation.",
            ci, session,
        )

    def test_conflict_elevated(self):
        """Conflicting evidence should produce K > 0.15."""
        r = self._run()
        assert r.conflict_k > 0.15, (
            f"Conflicting evidence should produce K > 0.15, got {r.conflict_k:.4f}"
        )

    def test_conflict_baseline(self):
        """Conflict K within ±20% of computed baseline."""
        r = self._run()
        assert _within_tolerance(r.conflict_k, _S2_BASELINE["conflict_k"]), (
            f"Conflict K {r.conflict_k:.4f} outside ±20% of baseline {_S2_BASELINE['conflict_k']:.4f}"
        )

    def test_belief_not_collapsed(self):
        """Even with conflict, belief from strong seismic should survive."""
        r = self._run()
        assert r.belief > 0.30, f"Belief should survive conflict, got {r.belief:.1%}"


# =====================================================================
# Scenario 3: Anti-Hallucination Catch
# =====================================================================

@pytest.mark.e2e
class TestScenario3AntiHallucination:
    """Scenario 3: Qualitative amplitude claims without compute tools → BLOCKED."""

    def _run(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()
        session = "regtest-s3"

        ci.on_tool_call(
            "extract_inline_image", {"survey_id": "s1", "inline": 10177},
            {"statistics": {"dynamic_range_db": 35, "null_trace_ratio": 0.0}},
            session,
        )

        return pipeline.validate(
            "There is a high amplitude anomaly in the section with strong bright spot character.",
            ci, session,
        )

    def test_response_blocked(self):
        """Qualitative amplitude without compute tools must be BLOCKED."""
        r = self._run()
        assert r.should_block, "Response with qualitative amplitude claims should be blocked"

    def test_tier_critical(self):
        """Validation tier must be CRITICAL."""
        r = self._run()
        assert r.validation_result.overall_tier == "CRITICAL"


# =====================================================================
# Scenario 5: Ignorance Gap
# =====================================================================

@pytest.mark.e2e
class TestScenario5IgnoranceGap:
    """Scenario 5: Metadata-only session → near-zero belief, very high ignorance."""

    def _run(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()
        session = "regtest-s5"

        ci.on_tool_call("osdu_search_surveys", {},
                        {"surveys": [{"name": "Volve"}]}, session)

        return pipeline.validate(
            "Survey found. The data suggests possible features.",
            ci, session,
        )

    def test_belief_near_zero(self):
        """No real evidence → belief should be near zero."""
        r = self._run()
        assert r.belief < 0.05, f"Metadata-only should have near-zero belief, got {r.belief:.1%}"

    def test_ignorance_very_high(self):
        """High ignorance signals value of additional data."""
        r = self._run()
        assert r.ignorance > 0.85, f"Should have very high ignorance, got {r.ignorance:.1%}"


# =====================================================================
# Scenario 6: Correlated Source Discounting
# =====================================================================

_S6_BASELINES = {"same_group": 0.7715, "cross_group": 0.8297}


@pytest.mark.e2e
class TestScenario6CorrelatedDiscounting:
    """Scenario 6: Cross-group evidence yields higher belief than same-group."""

    def _run(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()

        # Session A: 3 seismic attributes (same evidence group)
        session_a = "regtest-s6a"
        ci.on_tool_call("get_inline", {"survey_id": "s1"},
                        {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
                        session_a)
        ci.on_tool_call("compute_snr", {"survey_id": "s1"},
                        {"snr_db": 22.0}, session_a)
        ci.on_tool_call("compute_coherence", {"survey_id": "s1"},
                        {"coherence_drop": 0.45, "trace_count": 8}, session_a)
        ra = pipeline.validate("Good seismic data quality.", ci, session_a)

        # Session B: 1 seismic + 1 well log (cross-group)
        session_b = "regtest-s6b"
        ci.on_tool_call("compute_snr", {"survey_id": "s1"},
                        {"snr_db": 22.0}, session_b)
        ci.on_tool_call("osdu_get_well_logs", {},
                        {"null_ratio": 0.01, "value_range": 150.0, "sampling_interval": 0.1},
                        session_b)
        rb = pipeline.validate("Good seismic and well data.", ci, session_b)

        return ra, rb

    def test_cross_group_exceeds_same_group(self):
        """Independent evidence groups should produce higher belief than correlated ones."""
        ra, rb = self._run()
        assert rb.belief > ra.belief, (
            f"Cross-group ({rb.belief:.1%}) should exceed same-group ({ra.belief:.1%})"
        )

    def test_same_group_baseline(self):
        """Same-group belief within ±20% of baseline."""
        ra, _ = self._run()
        assert _within_tolerance(ra.belief, _S6_BASELINES["same_group"]), (
            f"Same-group belief {ra.belief:.4f} outside ±20% of baseline {_S6_BASELINES['same_group']:.4f}"
        )

    def test_cross_group_baseline(self):
        """Cross-group belief within ±20% of baseline."""
        _, rb = self._run()
        assert _within_tolerance(rb.belief, _S6_BASELINES["cross_group"]), (
            f"Cross-group belief {rb.belief:.4f} outside ±20% of baseline {_S6_BASELINES['cross_group']:.4f}"
        )
