"""VERITY RemediationLoop.

Maps CRITICAL rule violations to required tool calls and builds constraint
prompts for Claude retry. Max 2 remediation attempts per response.

Reference: SDD Section 11.3
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from verity.core.models import ValidationResult


MAX_REMEDIATION_ATTEMPTS = 2


@dataclass
class RemediationAction:
    """A required tool call to resolve a CRITICAL violation."""
    rule_id: str
    required_tool: str
    constraint_text: str


# ---------------------------------------------------------------------------
# Rule → required tool mapping (SDD Section 11.3.1)
# ---------------------------------------------------------------------------

_RULE_TOOL_MAP: Dict[str, tuple[str, str]] = {
    "VR-C01": (
        "get_inline",
        "You MUST extract the data before citing numerical values",
    ),
    "VR-C02": (
        "get_formation_tops",
        "You MUST retrieve formation tops before citing formation names",
    ),
    "VR-C03": (
        "extract_window",
        "You MUST call extract_window with compute_background=true to get quantitative amplitude statistics before describing amplitude qualitatively",
    ),
    "VR-C04": (
        "compute_snr",
        "You MUST compute SNR before making quality claims",
    ),
}


class RemediationLoop:
    """Analyzes CRITICAL violations and builds remediation instructions."""

    def analyze_violations(
        self, validation_result: ValidationResult,
    ) -> List[RemediationAction]:
        """Map CRITICAL violations to required tool calls.

        Only CRITICAL rules that failed are included. WARNING rules
        and passed rules are ignored.
        """
        actions: List[RemediationAction] = []
        for outcome in validation_result.rules_evaluated:
            if outcome.passed:
                continue
            if outcome.enforcement_tier != "CRITICAL":
                continue
            mapping = _RULE_TOOL_MAP.get(outcome.rule_id)
            if mapping is None:
                continue
            tool, constraint = mapping
            actions.append(RemediationAction(
                rule_id=outcome.rule_id,
                required_tool=tool,
                constraint_text=constraint,
            ))
        return actions

    def build_constraint_prompt(
        self, actions: List[RemediationAction], original_query: str,
    ) -> str:
        """Build prompt with injected constraints for Claude retry.

        The returned prompt includes the original query plus mandatory
        instructions to call specific tools before making claims.
        """
        if not actions:
            return original_query

        constraints = []
        for action in actions:
            constraints.append(
                f"- {action.constraint_text} (call `{action.required_tool}`)"
            )

        constraint_block = "\n".join(constraints)

        return (
            f"REMEDIATION REQUIRED — your previous response was rejected by VERITY validation.\n"
            f"Before answering, you MUST satisfy these constraints:\n"
            f"{constraint_block}\n\n"
            f"Original query: {original_query}"
        )

    def should_retry(self, attempt: int) -> bool:
        """Return True if another remediation attempt is allowed."""
        return attempt < MAX_REMEDIATION_ATTEMPTS
