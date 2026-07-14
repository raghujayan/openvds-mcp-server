"""
Tests for chat handler VERITY enforcement — blocking + auto-remediation.

Validates that when the validation pipeline returns approved=False (CRITICAL
rule violation), the chat handler either triggers auto-remediation or
delivers a blocked message — never delivers the hallucinated response.

RED PHASE: These tests should FAIL until the chat handler is fixed.
"""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from verity.core.models import ValidationResult, RuleOutcome
from verity.integration.remediation import RemediationLoop, MAX_REMEDIATION_ATTEMPTS


# =============================================================================
# RemediationLoop unit tests (these already work — verifying contract)
# =============================================================================


class TestRemediationLoopContract:
    """Verify RemediationLoop produces correct actions for VR-C03."""

    def test_vr_c03_maps_to_extract_window(self):
        """VR-C03 failure should require extract_window tool."""
        loop = RemediationLoop()
        result = ValidationResult(
            rules_evaluated=[
                RuleOutcome(
                    rule_id="VR-C03",
                    passed=False,
                    message="Amplitude described qualitatively without quantitative comparison",
                    enforcement_tier="CRITICAL",
                ),
            ],
            remediation_attempted=False,
            remediation_succeeded=False,
        )
        actions = loop.analyze_violations(result)
        assert len(actions) == 1
        assert actions[0].rule_id == "VR-C03"
        assert actions[0].required_tool == "extract_window"

    def test_constraint_prompt_includes_original_query(self):
        """Constraint prompt must include the original user query."""
        loop = RemediationLoop()
        result = ValidationResult(
            rules_evaluated=[
                RuleOutcome(
                    rule_id="VR-C03",
                    passed=False,
                    message="Amplitude qualitative",
                    enforcement_tier="CRITICAL",
                ),
            ],
            remediation_attempted=False,
            remediation_succeeded=False,
        )
        actions = loop.analyze_violations(result)
        prompt = loop.build_constraint_prompt(
            actions, "Describe the amplitude patterns in this section"
        )
        assert "REMEDIATION REQUIRED" in prompt
        assert "extract_window" in prompt
        assert "Describe the amplitude patterns" in prompt

    def test_max_retries_is_two(self):
        """Should allow at most 2 remediation attempts."""
        loop = RemediationLoop()
        assert loop.should_retry(0) is True
        assert loop.should_retry(1) is True
        assert loop.should_retry(2) is False

    def test_warning_rules_ignored(self):
        """WARNING-tier failures should NOT trigger remediation."""
        loop = RemediationLoop()
        result = ValidationResult(
            rules_evaluated=[
                RuleOutcome(
                    rule_id="VR-W01",
                    passed=False,
                    message="No hedging",
                    enforcement_tier="WARNING",
                ),
            ],
            remediation_attempted=False,
            remediation_succeeded=False,
        )
        actions = loop.analyze_violations(result)
        assert len(actions) == 0


# =============================================================================
# Chat handler enforcement tests
# =============================================================================


class TestChatHandlerEnforcement:
    """Test that the chat handler acts on approved=False from validation.

    These test the _apply_validation_enforcement helper that the chat
    handler calls after validation returns a result.
    """

    def test_blocked_response_not_delivered_on_critical(self):
        """When validation returns approved=False, the original hallucinated
        response must NOT be in the final delivered content."""
        from app.api.chat import _apply_validation_enforcement

        original_text = (
            "There is a bright amplitude anomaly suggesting gas accumulation "
            "in the footwall of the major fault."
        )
        validation_result = {
            "validated": True,
            "approved": False,
            "verdict": "BLOCKED",
            "validated_text": original_text + "\n\nVERITY: BLOCKED",
            "report": ValidationResult(
                rules_evaluated=[
                    RuleOutcome(
                        rule_id="VR-C03",
                        passed=False,
                        message="Amplitude described qualitatively without quantitative comparison",
                        enforcement_tier="CRITICAL",
                    ),
                ],
                remediation_attempted=False,
                remediation_succeeded=False,
            ),
        }

        result = _apply_validation_enforcement(
            original_text, validation_result, user_query="Describe the amplitudes"
        )

        # The hallucinated text must NOT be in the output
        assert "bright amplitude anomaly" not in result["text"]
        assert result["blocked"] is True

    def test_approved_response_delivered_unchanged(self):
        """When validation returns approved=True, response passes through."""
        from app.api.chat import _apply_validation_enforcement

        original_text = "The RMS amplitude is 0.016 with z-score -0.04."
        validation_result = {
            "validated": True,
            "approved": True,
            "verdict": "APPROVED",
            "validated_text": original_text + "\n\nVERITY: 45%",
        }

        result = _apply_validation_enforcement(
            original_text, validation_result, user_query="Describe the amplitudes"
        )

        assert result["blocked"] is False
        assert result["text"] == original_text

    def test_blocked_message_lists_failed_rules(self):
        """Blocked message must list which CRITICAL rules failed."""
        from app.api.chat import _apply_validation_enforcement

        validation_result = {
            "validated": True,
            "approved": False,
            "verdict": "BLOCKED",
            "validated_text": "...",
            "report": ValidationResult(
                rules_evaluated=[
                    RuleOutcome(
                        rule_id="VR-C03",
                        passed=False,
                        message="Amplitude qualitative",
                        enforcement_tier="CRITICAL",
                    ),
                    RuleOutcome(
                        rule_id="VR-C04",
                        passed=False,
                        message="SNR claim without compute",
                        enforcement_tier="CRITICAL",
                    ),
                ],
                remediation_attempted=False,
                remediation_succeeded=False,
            ),
        }

        result = _apply_validation_enforcement(
            "hallucinated text", validation_result, user_query="describe"
        )

        assert "VR-C03" in result["text"]
        assert "VR-C04" in result["text"]
        assert result["blocked"] is True

    def test_remediation_prompt_built_when_blocked(self):
        """When blocked, should produce a remediation prompt for Claude retry."""
        from app.api.chat import _apply_validation_enforcement

        validation_result = {
            "validated": True,
            "approved": False,
            "verdict": "BLOCKED",
            "validated_text": "...",
            "report": ValidationResult(
                rules_evaluated=[
                    RuleOutcome(
                        rule_id="VR-C03",
                        passed=False,
                        message="Amplitude qualitative",
                        enforcement_tier="CRITICAL",
                    ),
                ],
                remediation_attempted=False,
                remediation_succeeded=False,
            ),
        }

        result = _apply_validation_enforcement(
            "hallucinated text", validation_result,
            user_query="Describe the amplitude patterns",
        )

        assert result["remediation_prompt"] is not None
        assert "extract_window" in result["remediation_prompt"]
        assert "REMEDIATION REQUIRED" in result["remediation_prompt"]

    def test_no_remediation_prompt_when_approved(self):
        """Approved responses should not produce a remediation prompt."""
        from app.api.chat import _apply_validation_enforcement

        validation_result = {
            "validated": True,
            "approved": True,
            "verdict": "APPROVED",
            "validated_text": "good response",
        }

        result = _apply_validation_enforcement(
            "good response", validation_result, user_query="describe"
        )

        assert result["remediation_prompt"] is None


# =============================================================================
# Intent-based validation gating tests
# =============================================================================


class TestIntentGating:
    """Test that should_validate() correctly gates based on tool intent
    and interpretive language, not just keyword presence."""

    def _make_wrapper(self):
        """Create a ValidationWrapper for testing should_validate()."""
        from app.validation_wrapper import ValidationWrapper
        return ValidationWrapper()

    def test_discovery_only_skips_validation(self):
        """Discovery tools + display language → no validation needed."""
        wrapper = self._make_wrapper()
        result = wrapper.should_validate(
            "Here are 3 available surveys in the Volve field.",
            {"get_survey_metadata": {"survey": "Volve"}},
        )
        assert result is False

    def test_display_with_seismic_keywords_skips(self):
        """Response mentioning 'survey' or 'inline' in display context should skip."""
        wrapper = self._make_wrapper()
        result = wrapper.should_validate(
            "This is inline 342 from the Volve survey. The section covers crosslines 1000-2000.",
            {"extract_inline_image": {"inline": 342}},
        )
        assert result is False

    def test_analysis_tool_triggers_validation(self):
        """Any analysis tool should trigger validation regardless of language."""
        wrapper = self._make_wrapper()
        result = wrapper.should_validate(
            "The computed SNR is 25.3 dB.",
            {"compute_snr": {"result": 25.3}},
        )
        assert result is True

    def test_interpretive_language_triggers_validation(self):
        """Interpretive language should trigger validation even without tools."""
        wrapper = self._make_wrapper()
        result = wrapper.should_validate(
            "This suggests a fault at inline 300 with evidence of fluid contact.",
            {},
        )
        assert result is True

    def test_discovery_plus_interpretation_triggers(self):
        """Discovery tools + interpretive language → validate."""
        wrapper = self._make_wrapper()
        result = wrapper.should_validate(
            "The inline shows a bright amplitude anomaly that suggests gas accumulation.",
            {"extract_inline_image": {"inline": 342}},
        )
        assert result is True

    def test_unknown_tool_defaults_to_analysis(self):
        """Unknown tools should default to analysis (conservative)."""
        wrapper = self._make_wrapper()
        result = wrapper.should_validate(
            "Results shown above.",
            {"some_future_tool": {"data": True}},
        )
        assert result is True

    def test_pure_display_no_tools_skips(self):
        """No tools + no interpretive language → skip."""
        wrapper = self._make_wrapper()
        result = wrapper.should_validate(
            "Here is the well header for TNO-1.",
            {},
        )
        assert result is False

    def test_empty_response_skips(self):
        """Empty response always skips."""
        wrapper = self._make_wrapper()
        result = wrapper.should_validate("", {"compute_snr": {}})
        assert result is False

    def test_well_log_display_skips_validation(self):
        """Well log retrieval is discovery — skip validation for display."""
        wrapper = self._make_wrapper()
        result = wrapper.should_validate(
            "Here are the GR, DT, and RHOB log curves for well F-11.",
            {"osdu_get_well_logs": {"well": "F-11"}},
        )
        assert result is False

    def test_well_tie_triggers_validation(self):
        """Well tie is an analysis operation — must validate."""
        wrapper = self._make_wrapper()
        result = wrapper.should_validate(
            "The well tie shows a correlation of 0.85.",
            {"compute_well_tie": {"well": "F-11"}},
        )
        assert result is True
