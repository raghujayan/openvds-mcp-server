"""Tests for VERITY core data models.

TDD RED phase — these tests define the contract for models.py.
"""

import pytest
from datetime import datetime


class TestMassFunction:
    """MassFunction: m(H) + m(¬H) + m(Θ) = 1.0, always."""

    def test_valid_construction(self):
        from verity.core.models import MassFunction

        m = MassFunction(m_h=0.49, m_not_h=0.0, m_theta=0.51)
        assert m.m_h == 0.49
        assert m.m_not_h == 0.0
        assert m.m_theta == 0.51

    def test_invariant_enforced(self):
        from verity.core.models import MassFunction

        with pytest.raises(ValueError, match="must sum to 1.0"):
            MassFunction(m_h=0.5, m_not_h=0.5, m_theta=0.5)

    def test_invariant_tolerance(self):
        """Floating point near-1.0 sums should be accepted."""
        from verity.core.models import MassFunction

        # This should NOT raise — it's within 1e-9 tolerance
        m = MassFunction(m_h=0.33, m_not_h=0.33, m_theta=0.34)
        assert abs(m.m_h + m.m_not_h + m.m_theta - 1.0) < 1e-6

    def test_rejects_negative_m_h(self):
        from verity.core.models import MassFunction

        with pytest.raises(ValueError, match="negative"):
            MassFunction(m_h=-0.1, m_not_h=0.5, m_theta=0.6)

    def test_rejects_negative_m_not_h(self):
        from verity.core.models import MassFunction

        with pytest.raises(ValueError, match="negative"):
            MassFunction(m_h=0.5, m_not_h=-0.1, m_theta=0.6)

    def test_rejects_negative_m_theta(self):
        from verity.core.models import MassFunction

        with pytest.raises(ValueError, match="negative"):
            MassFunction(m_h=0.5, m_not_h=0.5, m_theta=-0.0001)

    def test_rejects_value_greater_than_one(self):
        from verity.core.models import MassFunction

        with pytest.raises(ValueError):
            MassFunction(m_h=1.5, m_not_h=0.0, m_theta=-0.5)

    def test_pure_ignorance(self):
        from verity.core.models import MassFunction

        m = MassFunction(m_h=0.0, m_not_h=0.0, m_theta=1.0)
        assert m.m_theta == 1.0

    def test_pure_belief(self):
        from verity.core.models import MassFunction

        m = MassFunction(m_h=1.0, m_not_h=0.0, m_theta=0.0)
        assert m.m_h == 1.0

    def test_pure_disbelief(self):
        from verity.core.models import MassFunction

        m = MassFunction(m_h=0.0, m_not_h=1.0, m_theta=0.0)
        assert m.m_not_h == 1.0

    def test_to_dict(self):
        from verity.core.models import MassFunction

        m = MassFunction(m_h=0.49, m_not_h=0.01, m_theta=0.50)
        d = m.to_dict()
        assert d == {"m_h": 0.49, "m_not_h": 0.01, "m_theta": 0.50}

    def test_from_dict(self):
        from verity.core.models import MassFunction

        d = {"m_h": 0.49, "m_not_h": 0.01, "m_theta": 0.50}
        m = MassFunction.from_dict(d)
        assert m.m_h == 0.49
        assert m.m_not_h == 0.01
        assert m.m_theta == 0.50

    def test_from_dict_invalid(self):
        from verity.core.models import MassFunction

        with pytest.raises(ValueError):
            MassFunction.from_dict({"m_h": 0.5, "m_not_h": 0.5, "m_theta": 0.5})


class TestThresholdConfig:
    """ThresholdConfig: all thresholds with SDD defaults, serializable."""

    def test_defaults_match_sdd(self):
        from verity.core.models import ThresholdConfig

        cfg = ThresholdConfig()
        # SDD Section 5.2
        assert cfg.seismic_extraction.dynamic_range_excellent_db == 40
        assert cfg.seismic_extraction.dynamic_range_good_db == 25
        assert cfg.seismic_extraction.dynamic_range_fair_db == 15
        assert cfg.seismic_extraction.belief_cap == 0.7
        # SDD Section 5.3
        assert cfg.amplitude_analysis.sigma_strong == 3.0
        assert cfg.amplitude_analysis.sigma_notable == 2.0
        assert cfg.amplitude_analysis.sigma_marginal == 1.0
        # SDD Section 5.6
        assert cfg.snr.excellent_db == 20
        assert cfg.snr.good_db == 10
        assert cfg.snr.marginal_db == 5
        # SDD Section 5.4
        assert cfg.lateral_continuity.ratio_strong == 0.8
        assert cfg.lateral_continuity.correlation_strong == 0.7
        # SDD Section 5.5
        assert cfg.coherence.drop_strong == 0.4
        assert cfg.coherence.trace_count_min == 5
        assert cfg.coherence.drop_moderate == 0.2
        # DD-1: well log
        assert cfg.well_log.null_ratio_acceptable == 0.05
        assert cfg.well_log.correlation_strong == 0.85
        assert cfg.well_log.correlation_moderate == 0.6
        assert cfg.well_log.confirming_curves_strong == 3
        assert cfg.well_log.confirming_curves_moderate == 2
        # SDD Section 5.7
        assert cfg.interpretation.base_cap == 0.5
        assert cfg.interpretation.remediation_penalty == 0.85
        # SDD Section 5.10
        assert cfg.chain_decay.alpha == 0.99

    def test_custom_thresholds(self):
        from verity.core.models import ThresholdConfig, SeismicExtractionThresholds

        custom_seismic = SeismicExtractionThresholds(
            dynamic_range_excellent_db=35,
            dynamic_range_good_db=20,
            dynamic_range_fair_db=10,
            belief_cap=0.8,
        )
        cfg = ThresholdConfig(seismic_extraction=custom_seismic)
        assert cfg.seismic_extraction.dynamic_range_excellent_db == 35
        assert cfg.seismic_extraction.belief_cap == 0.8
        # Other categories still default
        assert cfg.snr.excellent_db == 20

    def test_to_dict(self):
        from verity.core.models import ThresholdConfig

        cfg = ThresholdConfig()
        d = cfg.to_dict()
        assert d["seismic_extraction"]["dynamic_range_excellent_db"] == 40
        assert d["snr"]["excellent_db"] == 20
        assert d["well_log"]["correlation_strong"] == 0.85
        assert d["chain_decay"]["alpha"] == 0.99

    def test_from_dict_roundtrip(self):
        from verity.core.models import ThresholdConfig

        cfg = ThresholdConfig()
        d = cfg.to_dict()
        cfg2 = ThresholdConfig.from_dict(d)
        assert cfg2.to_dict() == d

    def test_from_dict_partial_override(self):
        """Partial dict should override only specified fields, rest default."""
        from verity.core.models import ThresholdConfig

        d = {"snr": {"excellent_db": 25}}
        cfg = ThresholdConfig.from_dict(d)
        assert cfg.snr.excellent_db == 25
        # Rest of SNR defaults
        assert cfg.snr.good_db == 10
        # Other categories untouched
        assert cfg.seismic_extraction.dynamic_range_excellent_db == 40


class TestDataRef:
    def test_construction(self):
        from verity.core.models import DataRef

        ref = DataRef(
            ref_type="inline",
            uri="sd://opendes/converter/Fault_Amplitude_t2.55",
            parameters={"inline_number": 2150, "sample_range": [0, 3990]},
        )
        assert ref.ref_type == "inline"
        assert ref.uri == "sd://opendes/converter/Fault_Amplitude_t2.55"
        assert ref.parameters["inline_number"] == 2150

    def test_valid_ref_types(self):
        from verity.core.models import DataRef

        valid_types = [
            "survey", "inline", "crossline", "timeslice",
            "statistics", "interpretation", "well_log", "formation_top",
        ]
        for rt in valid_types:
            ref = DataRef(ref_type=rt, uri="test://uri", parameters={})
            assert ref.ref_type == rt

    def test_invalid_ref_type(self):
        from verity.core.models import DataRef

        with pytest.raises(ValueError, match="ref_type"):
            DataRef(ref_type="invalid_type", uri="test://uri", parameters={})


class TestValidationModels:
    def test_rule_outcome(self):
        from verity.core.models import RuleOutcome

        outcome = RuleOutcome(
            rule_id="VR-C01",
            passed=False,
            message="Numerical value cited without tool call provenance",
            enforcement_tier="CRITICAL",
        )
        assert outcome.rule_id == "VR-C01"
        assert outcome.passed is False
        assert outcome.enforcement_tier == "CRITICAL"

    def test_validation_result_overall_tier_critical(self):
        from verity.core.models import RuleOutcome, ValidationResult

        outcomes = [
            RuleOutcome(rule_id="VR-C01", passed=False, message="fail", enforcement_tier="CRITICAL"),
            RuleOutcome(rule_id="VR-W01", passed=True, message="pass", enforcement_tier="WARNING"),
        ]
        result = ValidationResult(
            rules_evaluated=outcomes,
            remediation_attempted=False,
            remediation_succeeded=False,
        )
        assert result.overall_tier == "CRITICAL"

    def test_validation_result_overall_tier_warning(self):
        from verity.core.models import RuleOutcome, ValidationResult

        outcomes = [
            RuleOutcome(rule_id="VR-C01", passed=True, message="pass", enforcement_tier="CRITICAL"),
            RuleOutcome(rule_id="VR-W01", passed=False, message="fail", enforcement_tier="WARNING"),
        ]
        result = ValidationResult(
            rules_evaluated=outcomes,
            remediation_attempted=False,
            remediation_succeeded=False,
        )
        assert result.overall_tier == "WARNING"

    def test_validation_result_overall_tier_pass(self):
        from verity.core.models import RuleOutcome, ValidationResult

        outcomes = [
            RuleOutcome(rule_id="VR-C01", passed=True, message="pass", enforcement_tier="CRITICAL"),
            RuleOutcome(rule_id="VR-W01", passed=True, message="pass", enforcement_tier="WARNING"),
        ]
        result = ValidationResult(
            rules_evaluated=outcomes,
            remediation_attempted=False,
            remediation_succeeded=False,
        )
        assert result.overall_tier == "PASS"

    def test_validation_rule_construction(self):
        from verity.core.models import ValidationRule

        rule = ValidationRule(
            rule_id="VR-C01",
            category="Provenance",
            trigger_condition="Numerical seismic value cited without tool call provenance",
            enforcement_tier="CRITICAL",
            remediation_action="Execute the extraction tool to compute the value",
            ds_mass_impact="Increases m(Θ) by 0.15",
        )
        assert rule.rule_id == "VR-C01"
        assert rule.enforcement_tier == "CRITICAL"

    def test_validation_rule_invalid_tier(self):
        from verity.core.models import ValidationRule

        with pytest.raises(ValueError, match="enforcement_tier"):
            ValidationRule(
                rule_id="VR-X01",
                category="Test",
                trigger_condition="test",
                enforcement_tier="INVALID",
                remediation_action="test",
                ds_mass_impact="test",
            )


class TestActivityInstance:
    def test_construction(self):
        from verity.core.models import (
            ActivityInstance, MassFunction, ValidationResult, DataRef,
        )

        now = datetime.utcnow()
        m = MassFunction(m_h=0.49, m_not_h=0.0, m_theta=0.51)
        vr = ValidationResult(
            rules_evaluated=[],
            remediation_attempted=False,
            remediation_succeeded=False,
        )
        ai = ActivityInstance(
            id="test-uuid-001",
            template_id="seismic_extraction",
            name="Extract inline 2150",
            compute_tier="local",
            parent_ids=[],
            input_refs=[
                DataRef(ref_type="survey", uri="sd://opendes/converter/Fault_Amplitude_t2.55", parameters={}),
            ],
            output_refs=[
                DataRef(ref_type="inline", uri="sd://opendes/converter/Fault_Amplitude_t2.55", parameters={"inline_number": 2150}),
            ],
            parameters={"inline_number": 2150},
            validation=vr,
            mass=m,
            timestamp_start=now,
            session_id="session-001",
        )
        assert ai.id == "test-uuid-001"
        assert ai.template_id == "seismic_extraction"
        assert ai.mass.m_h == 0.49
        assert ai.status == "completed"  # default
        assert ai.belief == m.m_h
        assert ai.plausibility == 1.0 - m.m_not_h

    def test_invalid_compute_tier(self):
        from verity.core.models import (
            ActivityInstance, MassFunction, ValidationResult,
        )

        now = datetime.utcnow()
        m = MassFunction(m_h=0.5, m_not_h=0.0, m_theta=0.5)
        vr = ValidationResult(rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False)

        with pytest.raises(ValueError, match="compute_tier"):
            ActivityInstance(
                id="test-uuid-002",
                template_id="seismic_extraction",
                name="Test",
                compute_tier="quantum",
                parent_ids=[],
                input_refs=[],
                output_refs=[],
                parameters={},
                validation=vr,
                mass=m,
                timestamp_start=now,
                session_id="session-001",
            )

    def test_invalid_status(self):
        from verity.core.models import (
            ActivityInstance, MassFunction, ValidationResult,
        )

        now = datetime.utcnow()
        m = MassFunction(m_h=0.5, m_not_h=0.0, m_theta=0.5)
        vr = ValidationResult(rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False)

        with pytest.raises(ValueError, match="status"):
            ActivityInstance(
                id="test-uuid-003",
                template_id="seismic_extraction",
                name="Test",
                compute_tier="local",
                parent_ids=[],
                input_refs=[],
                output_refs=[],
                parameters={},
                validation=vr,
                mass=m,
                timestamp_start=now,
                session_id="session-001",
                status="unknown",
            )

    def test_belief_and_plausibility_computed(self):
        from verity.core.models import (
            ActivityInstance, MassFunction, ValidationResult,
        )

        now = datetime.utcnow()
        m = MassFunction(m_h=0.55, m_not_h=0.05, m_theta=0.40)
        vr = ValidationResult(rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False)
        ai = ActivityInstance(
            id="test-uuid-004",
            template_id="coherence_check",
            name="Coherence analysis",
            compute_tier="local",
            parent_ids=["parent-001"],
            input_refs=[],
            output_refs=[],
            parameters={},
            validation=vr,
            mass=m,
            timestamp_start=now,
            session_id="session-001",
        )
        assert ai.belief == 0.55
        assert ai.plausibility == 0.95  # 1.0 - 0.05

    def test_to_dict_roundtrip(self):
        from verity.core.models import (
            ActivityInstance, MassFunction, ValidationResult, DataRef,
        )

        now = datetime(2026, 3, 22, 12, 0, 0)
        m = MassFunction(m_h=0.49, m_not_h=0.01, m_theta=0.50)
        vr = ValidationResult(rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False)
        ai = ActivityInstance(
            id="test-uuid-005",
            template_id="seismic_extraction",
            name="Test extraction",
            compute_tier="local",
            parent_ids=["parent-001"],
            input_refs=[DataRef(ref_type="survey", uri="sd://test", parameters={})],
            output_refs=[],
            parameters={"inline": 2150},
            validation=vr,
            mass=m,
            timestamp_start=now,
            session_id="session-001",
        )
        d = ai.to_dict()
        assert d["id"] == "test-uuid-005"
        assert d["mass"]["m_h"] == 0.49
        assert d["belief"] == 0.49
        assert d["plausibility"] == 0.99
        assert d["evidence_group"] == "seismic_view"  # default

    def test_evidence_group_default(self):
        from verity.core.models import (
            ActivityInstance, MassFunction, ValidationResult,
        )

        now = datetime(2026, 3, 22, 12, 0, 0)
        m = MassFunction(m_h=0.5, m_not_h=0.0, m_theta=0.5)
        vr = ValidationResult(rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False)
        ai = ActivityInstance(
            id="test-uuid-006",
            template_id="seismic_extraction",
            name="Test",
            compute_tier="local",
            parent_ids=[],
            input_refs=[],
            output_refs=[],
            parameters={},
            validation=vr,
            mass=m,
            timestamp_start=now,
            session_id="session-001",
        )
        assert ai.evidence_group == "seismic_view"

    def test_evidence_group_well_data(self):
        from verity.core.models import (
            ActivityInstance, MassFunction, ValidationResult,
        )

        now = datetime(2026, 3, 22, 12, 0, 0)
        m = MassFunction(m_h=0.6, m_not_h=0.05, m_theta=0.35)
        vr = ValidationResult(rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False)
        ai = ActivityInstance(
            id="test-uuid-007",
            template_id="log_extraction",
            name="Extract GR log",
            compute_tier="local",
            parent_ids=[],
            input_refs=[],
            output_refs=[],
            parameters={},
            validation=vr,
            mass=m,
            timestamp_start=now,
            session_id="session-001",
            evidence_group="well_data",
        )
        assert ai.evidence_group == "well_data"

    def test_invalid_evidence_group(self):
        from verity.core.models import (
            ActivityInstance, MassFunction, ValidationResult,
        )

        now = datetime(2026, 3, 22, 12, 0, 0)
        m = MassFunction(m_h=0.5, m_not_h=0.0, m_theta=0.5)
        vr = ValidationResult(rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False)

        with pytest.raises(ValueError, match="evidence_group"):
            ActivityInstance(
                id="test-uuid-008",
                template_id="seismic_extraction",
                name="Test",
                compute_tier="local",
                parent_ids=[],
                input_refs=[],
                output_refs=[],
                parameters={},
                validation=vr,
                mass=m,
                timestamp_start=now,
                session_id="session-001",
                evidence_group="made_up_group",
            )


# ---------------------------------------------------------------------------
# Phase 3: Serialization round-trip tests
# ---------------------------------------------------------------------------


class TestDataRefSerialization:
    def test_from_dict_roundtrip(self):
        from verity.core.models import DataRef

        ref = DataRef(ref_type="survey", uri="sd://opendes/test", parameters={"inline": 2150})
        d = ref.to_dict()
        restored = DataRef.from_dict(d)
        assert restored.ref_type == ref.ref_type
        assert restored.uri == ref.uri
        assert restored.parameters == ref.parameters

    def test_from_dict_with_empty_params(self):
        from verity.core.models import DataRef

        d = {"ref_type": "inline", "uri": "sd://test", "parameters": {}}
        ref = DataRef.from_dict(d)
        assert ref.ref_type == "inline"
        assert ref.parameters == {}


class TestRuleOutcomeSerialization:
    def test_roundtrip(self):
        from verity.core.models import RuleOutcome

        ro = RuleOutcome(rule_id="VR-C01", passed=False, message="Missing tool call", enforcement_tier="CRITICAL")
        d = ro.to_dict()
        restored = RuleOutcome.from_dict(d)
        assert restored.rule_id == ro.rule_id
        assert restored.passed == ro.passed
        assert restored.message == ro.message
        assert restored.enforcement_tier == ro.enforcement_tier

    def test_passing_rule(self):
        from verity.core.models import RuleOutcome

        ro = RuleOutcome(rule_id="VR-W01", passed=True, message="OK", enforcement_tier="WARNING")
        d = ro.to_dict()
        restored = RuleOutcome.from_dict(d)
        assert restored.passed is True


class TestValidationResultSerialization:
    def test_roundtrip_with_rules(self):
        from verity.core.models import ValidationResult, RuleOutcome

        vr = ValidationResult(
            rules_evaluated=[
                RuleOutcome(rule_id="VR-C01", passed=False, message="Fail", enforcement_tier="CRITICAL"),
                RuleOutcome(rule_id="VR-W01", passed=True, message="OK", enforcement_tier="WARNING"),
            ],
            remediation_attempted=True,
            remediation_succeeded=False,
        )
        d = vr.to_dict()
        restored = ValidationResult.from_dict(d)
        assert len(restored.rules_evaluated) == 2
        assert restored.rules_evaluated[0].rule_id == "VR-C01"
        assert restored.rules_evaluated[0].passed is False
        assert restored.remediation_attempted is True
        assert restored.remediation_succeeded is False
        assert restored.overall_tier == "CRITICAL"

    def test_roundtrip_empty_rules(self):
        from verity.core.models import ValidationResult

        vr = ValidationResult(rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False)
        d = vr.to_dict()
        restored = ValidationResult.from_dict(d)
        assert len(restored.rules_evaluated) == 0
        assert restored.overall_tier == "PASS"


class TestActivityInstanceSerialization:
    def _make_activity(self, **overrides):
        from verity.core.models import (
            ActivityInstance, MassFunction, ValidationResult, DataRef, RuleOutcome,
        )

        defaults = dict(
            id="test-serial-001",
            template_id="seismic_extraction",
            name="Extract inline 2150",
            compute_tier="local",
            parent_ids=["parent-001"],
            input_refs=[DataRef(ref_type="survey", uri="sd://test/survey", parameters={})],
            output_refs=[DataRef(ref_type="inline", uri="sd://test/survey", parameters={"inline_number": 2150})],
            parameters={"inline_number": 2150},
            validation=ValidationResult(
                rules_evaluated=[
                    RuleOutcome(rule_id="VR-C01", passed=True, message="OK", enforcement_tier="CRITICAL"),
                ],
                remediation_attempted=False,
                remediation_succeeded=False,
            ),
            mass=MassFunction(m_h=0.49, m_not_h=0.01, m_theta=0.50),
            timestamp_start=datetime(2026, 3, 22, 12, 0, 0),
            session_id="session-001",
            evidence_group="seismic_view",
            conflict_k=0.015,
            status="completed",
        )
        defaults.update(overrides)
        return ActivityInstance(**defaults)

    def test_from_dict_roundtrip(self):
        from verity.core.models import ActivityInstance

        ai = self._make_activity()
        d = ai.to_dict()
        restored = ActivityInstance.from_dict(d)

        assert restored.id == ai.id
        assert restored.template_id == ai.template_id
        assert restored.name == ai.name
        assert restored.compute_tier == ai.compute_tier
        assert restored.parent_ids == ai.parent_ids
        assert len(restored.input_refs) == len(ai.input_refs)
        assert restored.input_refs[0].uri == ai.input_refs[0].uri
        assert len(restored.output_refs) == len(ai.output_refs)
        assert restored.parameters == ai.parameters
        assert restored.mass.m_h == ai.mass.m_h
        assert restored.mass.m_not_h == ai.mass.m_not_h
        assert restored.mass.m_theta == ai.mass.m_theta
        assert restored.belief == ai.belief
        assert restored.plausibility == ai.plausibility
        assert restored.conflict_k == ai.conflict_k
        assert restored.evidence_group == ai.evidence_group
        assert restored.status == ai.status
        assert restored.session_id == ai.session_id
        assert restored.timestamp_start == ai.timestamp_start
        assert restored.validation.overall_tier == ai.validation.overall_tier
        assert restored.validation.remediation_attempted == ai.validation.remediation_attempted

    def test_from_dict_missing_optional_timestamp_end(self):
        from verity.core.models import ActivityInstance

        ai = self._make_activity(timestamp_end=None)
        d = ai.to_dict()
        restored = ActivityInstance.from_dict(d)
        assert restored.timestamp_end is None

    def test_from_dict_with_timestamp_end(self):
        from verity.core.models import ActivityInstance

        ai = self._make_activity(timestamp_end=datetime(2026, 3, 22, 12, 0, 5))
        d = ai.to_dict()
        restored = ActivityInstance.from_dict(d)
        assert restored.timestamp_end == datetime(2026, 3, 22, 12, 0, 5)

    def test_from_dict_remediated_status(self):
        from verity.core.models import ActivityInstance

        ai = self._make_activity(status="remediated")
        d = ai.to_dict()
        restored = ActivityInstance.from_dict(d)
        assert restored.status == "remediated"

    def test_to_summary_dict(self):
        ai = self._make_activity()
        summary = ai.to_summary_dict()

        # Must include these keys
        assert summary["id"] == "test-serial-001"
        assert summary["template_id"] == "seismic_extraction"
        assert summary["name"] == "Extract inline 2150"
        assert summary["belief"] == 0.49
        assert summary["plausibility"] == 0.99
        assert summary["conflict_k"] == 0.015
        assert summary["evidence_group"] == "seismic_view"
        assert summary["status"] == "completed"
        assert summary["session_id"] == "session-001"

        # Must NOT include heavy fields
        assert "parameters" not in summary
        assert "input_refs" not in summary
        assert "output_refs" not in summary

    def test_to_summary_dict_has_parent_ids(self):
        """Summary needs parent_ids for graph rendering."""
        ai = self._make_activity()
        summary = ai.to_summary_dict()
        assert summary["parent_ids"] == ["parent-001"]
