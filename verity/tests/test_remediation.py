"""Tests for VERITY RemediationLoop.

Verifies that CRITICAL violations are mapped to required tool calls,
constraint prompts are built correctly, retry limits are enforced,
and remediated nodes carry the proper DS penalty.

Reference: SDD Section 11.3
"""

import pytest

from verity.core.models import ValidationResult, RuleOutcome
from verity.integration.remediation import RemediationLoop, RemediationAction


def _make_validation_result(failed_rules: list[tuple[str, str]]) -> ValidationResult:
    """Helper: create a ValidationResult with specified failed rules.

    failed_rules: list of (rule_id, enforcement_tier)
    """
    outcomes = []
    for rule_id, tier in failed_rules:
        outcomes.append(RuleOutcome(
            rule_id=rule_id, passed=False, message=f"{rule_id} failed",
            enforcement_tier=tier,
        ))
    return ValidationResult(
        rules_evaluated=outcomes,
        remediation_attempted=False,
        remediation_succeeded=False,
    )


class TestAnalyzeViolations:
    """analyze_violations maps CRITICAL failures to required tools."""

    def test_vr_c01_needs_extraction(self):
        vr = _make_validation_result([("VR-C01", "CRITICAL")])
        loop = RemediationLoop()
        actions = loop.analyze_violations(vr)
        assert len(actions) == 1
        assert actions[0].rule_id == "VR-C01"
        assert actions[0].required_tool in ("get_inline", "get_crossline")

    def test_vr_c02_needs_formation_tops(self):
        vr = _make_validation_result([("VR-C02", "CRITICAL")])
        loop = RemediationLoop()
        actions = loop.analyze_violations(vr)
        assert len(actions) == 1
        assert actions[0].required_tool == "get_formation_tops"

    def test_vr_c03_needs_amplitude_stats(self):
        vr = _make_validation_result([("VR-C03", "CRITICAL")])
        loop = RemediationLoop()
        actions = loop.analyze_violations(vr)
        assert len(actions) == 1
        assert actions[0].required_tool == "extract_window"

    def test_vr_c04_needs_snr(self):
        vr = _make_validation_result([("VR-C04", "CRITICAL")])
        loop = RemediationLoop()
        actions = loop.analyze_violations(vr)
        assert len(actions) == 1
        assert actions[0].required_tool == "compute_snr"

    def test_warning_rules_not_included(self):
        vr = _make_validation_result([("VR-W01", "WARNING"), ("VR-W02", "WARNING")])
        loop = RemediationLoop()
        actions = loop.analyze_violations(vr)
        assert len(actions) == 0

    def test_multiple_critical_violations(self):
        vr = _make_validation_result([
            ("VR-C01", "CRITICAL"),
            ("VR-C04", "CRITICAL"),
        ])
        loop = RemediationLoop()
        actions = loop.analyze_violations(vr)
        assert len(actions) == 2
        rule_ids = {a.rule_id for a in actions}
        assert rule_ids == {"VR-C01", "VR-C04"}

    def test_all_pass_returns_empty(self):
        vr = ValidationResult(
            rules_evaluated=[
                RuleOutcome(rule_id="VR-C01", passed=True, message="ok", enforcement_tier="CRITICAL"),
            ],
            remediation_attempted=False,
            remediation_succeeded=False,
        )
        loop = RemediationLoop()
        actions = loop.analyze_violations(vr)
        assert len(actions) == 0


class TestConstraintPrompt:
    """build_constraint_prompt produces correct instructions."""

    def test_single_violation_prompt(self):
        actions = [
            RemediationAction(
                rule_id="VR-C04",
                required_tool="compute_snr",
                constraint_text="You MUST compute SNR before making quality claims",
            ),
        ]
        loop = RemediationLoop()
        prompt = loop.build_constraint_prompt(actions, "Compare data quality between surveys")
        assert "compute_snr" in prompt
        assert "Compare data quality" in prompt

    def test_multiple_violations_prompt(self):
        actions = [
            RemediationAction(
                rule_id="VR-C01",
                required_tool="get_inline",
                constraint_text="You MUST extract the data before citing numerical values",
            ),
            RemediationAction(
                rule_id="VR-C04",
                required_tool="compute_snr",
                constraint_text="You MUST compute SNR before making quality claims",
            ),
        ]
        loop = RemediationLoop()
        prompt = loop.build_constraint_prompt(actions, "Analyze the survey")
        assert "get_inline" in prompt
        assert "compute_snr" in prompt

    def test_empty_actions_returns_original(self):
        loop = RemediationLoop()
        prompt = loop.build_constraint_prompt([], "Original query")
        assert "Original query" in prompt


class TestRetryLimits:
    """Max 2 remediation retries."""

    def test_should_retry_attempt_0(self):
        loop = RemediationLoop()
        assert loop.should_retry(0)

    def test_should_retry_attempt_1(self):
        loop = RemediationLoop()
        assert loop.should_retry(1)

    def test_should_not_retry_attempt_2(self):
        loop = RemediationLoop()
        assert not loop.should_retry(2)

    def test_should_not_retry_attempt_3(self):
        loop = RemediationLoop()
        assert not loop.should_retry(3)


class TestRemediationActionStructure:
    """RemediationAction has expected fields."""

    def test_action_fields(self):
        action = RemediationAction(
            rule_id="VR-C01",
            required_tool="get_inline",
            constraint_text="Extract data first",
        )
        assert action.rule_id == "VR-C01"
        assert action.required_tool == "get_inline"
        assert action.constraint_text == "Extract data first"
