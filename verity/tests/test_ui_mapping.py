"""Tests for VERITY Phase 6 UI Humanization mapping logic.

Maps DS engine internals to plain-language UI elements:
- Conflict badges (green/yellow/red)
- Disbelief indicator (hidden/shown)
- Recommendations from missing evidence groups
- Validation display (verified/flagged/failed)
- Remediation indicator
- Template → plain-language name mapping
"""

import pytest

from verity.core.ui_mapping import (
    conflict_badge,
    disbelief_indicator,
    compute_recommendations,
    validation_display,
    remediation_indicator,
    template_plain_name,
    TEMPLATE_PLAIN_NAMES,
)


class TestConflictBadge:
    """Conflict K → source agreement badge."""

    def test_conflict_badge_green(self):
        result = conflict_badge(0.10)
        assert result["level"] == "green"
        assert result["label"] == "Sources agree"

    def test_conflict_badge_yellow(self):
        result = conflict_badge(0.20)
        assert result["level"] == "yellow"
        assert result["label"] == "Sources partially disagree"

    def test_conflict_badge_red(self):
        result = conflict_badge(0.40)
        assert result["level"] == "red"
        assert result["label"] == "Sources conflict"

    def test_conflict_badge_boundary_015(self):
        """K exactly 0.15 is yellow, not green."""
        result = conflict_badge(0.15)
        assert result["level"] == "yellow"

    def test_conflict_badge_boundary_035(self):
        """K exactly 0.35 is red, not yellow."""
        result = conflict_badge(0.35)
        assert result["level"] == "red"

    def test_conflict_badge_zero(self):
        result = conflict_badge(0.0)
        assert result["level"] == "green"


class TestDisbeliefIndicator:
    """m(not-H) → evidence-against visibility."""

    def test_disbelief_hidden_when_low(self):
        result = disbelief_indicator(0.10)
        assert result["visible"] is False

    def test_disbelief_shown_when_high(self):
        result = disbelief_indicator(0.20)
        assert result["visible"] is True
        assert result["label"] == "Evidence against this exists"

    def test_disbelief_boundary_015(self):
        """Exactly 0.15 is hidden (threshold is >0.15)."""
        result = disbelief_indicator(0.15)
        assert result["visible"] is False

    def test_disbelief_just_above(self):
        result = disbelief_indicator(0.151)
        assert result["visible"] is True


class TestRecommendations:
    """Missing evidence groups → actionable recommendations."""

    def test_recommendations_missing_well_data_with_well_tools(self):
        """DAG with well tools present → recommends more well data."""
        present_groups = {"seismic_view", "seismic_attribute"}
        # User has log_extraction — well data is relevant context
        present_templates = {"seismic_extraction", "amplitude_analysis", "log_extraction",
                             "interpretation", "validation", "confidence_score"}
        recs = compute_recommendations(present_groups, present_templates)
        actions = [r["action"] for r in recs]
        assert any("well-seismic tie" in a.lower() for a in actions)

    def test_recommendations_data_quality_no_well_suggestion(self):
        """Data quality query should NOT recommend well logs.

        Structural templates (interpretation, validation, confidence_score) are
        always present in the DAG but should not trigger well recommendations.
        """
        present_groups = {"seismic_view"}
        # Typical data quality query: seismic tools + structural templates
        present_templates = {"metadata_query", "seismic_extraction", "amplitude_analysis",
                             "interpretation", "validation", "confidence_score"}
        recs = compute_recommendations(present_groups, present_templates)
        actions = [r["action"] for r in recs]
        # Should recommend SNR/coherence, NOT well logs or well-seismic tie
        assert any("attribute" in a.lower() or "snr" in a.lower() for a in actions)
        assert not any("well log" in a.lower() for a in actions)
        assert not any("well-seismic" in a.lower() for a in actions)

    def test_recommendations_missing_attributes(self):
        """DAG with extraction only → recommends SNR, coherence."""
        present_groups = {"seismic_view"}
        recs = compute_recommendations(present_groups)
        actions = [r["action"] for r in recs]
        assert any("attribute" in a.lower() or "coherence" in a.lower() or "snr" in a.lower()
                    for a in actions)

    def test_recommendations_all_groups_present_no_belief(self):
        """Full DAG without belief → no missing-group recommendations."""
        present_groups = {"seismic_view", "seismic_attribute", "well_data", "well_tie"}
        recs = compute_recommendations(present_groups)
        assert len(recs) == 0

    def test_recommendations_have_expected_boost(self):
        """Each recommendation includes an expected_boost percentage."""
        present_groups = {"seismic_view"}
        recs = compute_recommendations(present_groups)
        for rec in recs:
            assert "expected_boost" in rec
            assert isinstance(rec["expected_boost"], (int, float))
            assert rec["expected_boost"] > 0

    def test_recommendations_have_reason(self):
        """Each recommendation includes a reason explaining why it helps."""
        present_groups = {"seismic_view"}
        recs = compute_recommendations(present_groups)
        for rec in recs:
            assert "reason" in rec
            assert len(rec["reason"]) > 10  # non-trivial explanation

    def test_recommendations_sorted_by_impact(self):
        """Recommendations are sorted by expected_boost descending."""
        present_groups = set()  # nothing present
        recs = compute_recommendations(present_groups)
        if len(recs) > 1:
            boosts = [r["expected_boost"] for r in recs]
            assert boosts == sorted(boosts, reverse=True)

    def test_recommendations_no_templates_shows_all(self):
        """Without template context, all missing groups are recommended."""
        present_groups = set()
        recs = compute_recommendations(present_groups)  # no present_templates
        assert len(recs) == 4  # all 4 actionable groups

    def test_strengthening_recs_fire_when_belief_moderate(self):
        """All groups present + moderate belief → strengthening recommendations."""
        present_groups = {"seismic_view", "seismic_attribute", "well_data", "well_tie"}
        present_templates = {
            "metadata_query", "seismic_extraction", "amplitude_analysis",
            "snr_computation", "formation_pick", "well_seismic_tie",
            "interpretation", "validation", "confidence_score",
        }
        recs = compute_recommendations(present_groups, present_templates, current_belief=0.53)
        assert len(recs) > 0, "Should suggest improvements when belief is moderate"
        actions = [r["action"] for r in recs]
        # Should suggest AVO, tie improvement, additional attributes, multi-well
        assert any("avo" in a.lower() or "offset" in a.lower() for a in actions)

    def test_strengthening_recs_not_fired_when_belief_high(self):
        """All groups present + high belief → no recommendations."""
        present_groups = {"seismic_view", "seismic_attribute", "well_data", "well_tie"}
        present_templates = {
            "metadata_query", "seismic_extraction", "amplitude_analysis",
            "snr_computation", "formation_pick", "well_seismic_tie",
            "interpretation", "validation", "confidence_score",
        }
        recs = compute_recommendations(present_groups, present_templates, current_belief=0.85)
        assert len(recs) == 0, "No recommendations needed at high belief"

    def test_strengthening_excludes_already_done(self):
        """Don't recommend additional attributes if spectral decomp already done."""
        present_groups = {"seismic_view", "seismic_attribute", "well_data", "well_tie"}
        present_templates = {
            "metadata_query", "seismic_extraction", "amplitude_analysis",
            "snr_computation", "spectral_decomposition", "formation_pick",
            "well_seismic_tie", "interpretation", "validation",
        }
        recs = compute_recommendations(present_groups, present_templates, current_belief=0.53)
        actions = [r["action"] for r in recs]
        assert not any("additional attribute" in a.lower() or "spectral" in a.lower()
                        for a in actions), "Should not recommend attributes already computed"

    def test_strengthening_log_curves_when_only_tops(self):
        """Formation tops present but no log curves → recommend loading curves."""
        present_groups = {"seismic_view", "seismic_attribute", "well_data"}
        present_templates = {
            "metadata_query", "seismic_extraction", "amplitude_analysis",
            "snr_computation", "formation_pick",
            "interpretation", "validation",
        }
        recs = compute_recommendations(present_groups, present_templates, current_belief=0.55)
        actions = [r["action"] for r in recs]
        assert any("log" in a.lower() and "curve" in a.lower() for a in actions)


class TestValidationDisplay:
    """Validation rule outcomes → plain-language display."""

    def test_validation_display_all_pass(self):
        rules = [
            {"rule_id": "VR-C01", "passed": True, "message": "ok", "enforcement_tier": "CRITICAL"},
            {"rule_id": "VR-W01", "passed": True, "message": "ok", "enforcement_tier": "WARNING"},
        ]
        result = validation_display(rules)
        assert result["status"] == "verified"
        assert result["label"] == "Verified -- all checks passed"

    def test_validation_display_warnings(self):
        rules = [
            {"rule_id": "VR-C01", "passed": True, "message": "ok", "enforcement_tier": "CRITICAL"},
            {"rule_id": "VR-W01", "passed": False, "message": "Missing hedging", "enforcement_tier": "WARNING"},
            {"rule_id": "VR-W02", "passed": False, "message": "No uncertainty", "enforcement_tier": "WARNING"},
        ]
        result = validation_display(rules)
        assert result["status"] == "warning"
        assert "2 items flagged" in result["label"]
        # Should have plain-language descriptions, no rule IDs
        for item in result["items"]:
            assert "VR-" not in item

    def test_validation_display_critical_unresolved(self):
        rules = [
            {"rule_id": "VR-C01", "passed": False, "message": "No tool evidence", "enforcement_tier": "CRITICAL"},
        ]
        result = validation_display(rules, remediation_succeeded=False)
        assert result["status"] == "failed"
        assert "could not verify" in result["label"].lower()


class TestRemediationIndicator:
    """Remediation count → self-correction indicator."""

    def test_remediation_indicator_zero(self):
        result = remediation_indicator(0)
        assert result["visible"] is False

    def test_remediation_indicator_one(self):
        result = remediation_indicator(1)
        assert result["visible"] is True
        assert "1 issue" in result["label"]

    def test_remediation_indicator_multiple(self):
        result = remediation_indicator(3)
        assert result["visible"] is True
        assert "3 issues" in result["label"]


class TestTemplatePlainNames:
    """template_id → plain-language name for timeline display."""

    @pytest.mark.parametrize("template_id,expected", [
        ("seismic_extraction", "Amplitude Extraction"),
        ("metadata_query", "Metadata Lookup"),
        ("amplitude_analysis", "Amplitude Statistics"),
        ("coherence_check", "Coherence Check"),
        ("snr_computation", "Signal-to-Noise Ratio"),
        ("log_extraction", "Well Log Extraction"),
        ("well_seismic_tie", "Well-Seismic Tie"),
        ("formation_pick", "Formation Top Pick"),
        ("interpretation", "Geological Interpretation"),
        ("validation", "Quality Check"),
        ("remediation", "Auto-Correction"),
        ("confidence_score", "Confidence Score"),
        ("spatial_analysis", "Lateral Continuity"),
    ])
    def test_template_to_plain_language(self, template_id, expected):
        assert template_plain_name(template_id) == expected

    def test_unknown_template_returns_formatted(self):
        """Unknown template_id → title-cased with underscores replaced."""
        assert template_plain_name("some_new_template") == "Some New Template"
