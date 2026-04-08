"""VERITY ValidationPipeline.

Runs the rule engine on Claude's final response, creates interpretation +
validation ActivityInstances, computes combined DS belief from the session
DAG, and generates the VERITY footer.

Reference: SDD Section 11.2
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, UTC
from typing import Optional

from verity.core.activity import ActivityDAG
from verity.core.models import (
    ActivityInstance, MassFunction, ThresholdConfig,
    ValidationResult, RuleOutcome,
)
from verity.core.mass_functions import interpretation_mass
from verity.core.rule_engine import RuleEngine
from verity.integration.chat_interceptor import ChatInterceptor


_DEFAULT_CONFIG = ThresholdConfig()

# Passthrough mass for validation/confidence nodes
_PASSTHROUGH_MASS = MassFunction(m_h=0.0, m_not_h=0.0, m_theta=1.0)


@dataclass
class VerityResult:
    """Result of VERITY validation pipeline."""
    belief: float
    plausibility: float
    conflict_k: float
    ignorance: float
    footer_text: str
    should_block: bool
    validation_result: ValidationResult
    dag_node_count: int
    remediation_count: int


class ValidationPipeline:
    """Validates Claude responses and computes VERITY confidence scores."""

    def __init__(
        self,
        rule_engine: Optional[RuleEngine] = None,
        config: Optional[ThresholdConfig] = None,
    ):
        self._rule_engine = rule_engine or RuleEngine()
        self._config = config or _DEFAULT_CONFIG

    def validate(
        self,
        response_text: str,
        interceptor: ChatInterceptor,
        session_id: str,
    ) -> VerityResult:
        """Validate a Claude response and compute VERITY scores."""
        # Get context from interceptor
        context = interceptor.get_session_context(session_id)

        # Run rule engine
        validation_result = self._rule_engine.evaluate(response_text, context)

        # Determine if we should block
        should_block = validation_result.overall_tier == "CRITICAL"

        # Compute interpretation mass
        pass_count = sum(1 for r in validation_result.rules_evaluated if r.passed)
        total = len(validation_result.rules_evaluated)
        pass_rate = pass_count / total if total > 0 else 0.5
        interp_mass = interpretation_mass(pass_rate, was_remediated=False, config=self._config)

        # Build DAG nodes for interpretation + validation + confidence
        dag = interceptor.get_dag(session_id)
        leaves = dag.get_leaves()
        last_tool_id = leaves[-1].id if leaves else None

        # Add interpretation node — multi-parent merge of ALL evidence nodes.
        # This is where DS conflict (K) gets computed: when multiple evidence
        # sources with different mass functions are combined as parents.
        interp_id = str(uuid.uuid4())
        evidence_ids = interceptor.get_evidence_node_ids(session_id)
        if evidence_ids:
            parent_ids = evidence_ids
        elif last_tool_id:
            parent_ids = [last_tool_id]
        else:
            parent_ids = []
        cfg = self._config or ThresholdConfig()
        base_cap = cfg.interpretation.base_cap
        interp_node = ActivityInstance(
            id=interp_id,
            template_id="interpretation",
            name="Geological Interpretation",
            compute_tier="cloud",
            parent_ids=parent_ids,
            input_refs=[],
            output_refs=[],
            parameters={
                "response_length": len(response_text),
                "_diagnostics": {
                    "template": "interpretation",
                    "inputs": {
                        "validation_pass_rate": round(pass_rate, 3),
                        "rules_passed": pass_count,
                        "rules_total": total,
                        "base_cap": base_cap,
                    },
                    "steps": [
                        f"{pass_count} of {total} validation rules passed (pass rate: {pass_rate:.0%})",
                        f"AI interpretation capped at {base_cap:.0%} max (requires tool-backed evidence for higher)",
                        f"Belief = pass rate ({pass_rate:.2f}) x cap ({base_cap}) = {interp_mass.m_h:.2f}",
                    ],
                    "validation_rules": [
                        {
                            "passed": r.passed,
                            "message": r.message,
                        }
                        for r in validation_result.rules_evaluated
                    ],
                    "result": f"m(H)={interp_mass.m_h:.3f}, m(~H)={interp_mass.m_not_h:.3f}, m(Theta)={interp_mass.m_theta:.3f}",
                },
            },
            validation=validation_result,
            mass=interp_mass,
            timestamp_start=datetime.now(UTC),
            session_id=session_id,
            evidence_group="interpretation",
            status="completed",
        )
        dag.add_node(interp_node)
        for pid in parent_ids:
            dag.add_edge(pid, interp_id)

        # Add validation node (passthrough — no mass of its own)
        val_id = str(uuid.uuid4())
        failed_rules = [r for r in validation_result.rules_evaluated if not r.passed]
        val_steps = [f"{pass_count} of {total} checks passed"]
        if failed_rules:
            for r in failed_rules:
                val_steps.append(f"Flagged: {r.message}")
        else:
            val_steps.append("All validation checks passed")
        val_steps.append("Passthrough node -- does not add its own confidence")
        val_node = ActivityInstance(
            id=val_id,
            template_id="validation",
            name="Rule Engine Evaluation",
            compute_tier="local",
            parent_ids=[interp_id],
            input_refs=[],
            output_refs=[],
            parameters={
                "rules_evaluated": total,
                "rules_passed": pass_count,
                "_diagnostics": {
                    "template": "validation",
                    "inputs": {"rules_evaluated": total, "rules_passed": pass_count},
                    "steps": val_steps,
                    "result": f"passthrough (0% own confidence -- validates prior steps)",
                },
            },
            validation=validation_result,
            mass=_PASSTHROUGH_MASS,
            timestamp_start=datetime.now(UTC),
            session_id=session_id,
            evidence_group="interpretation",
            status="completed",
        )
        dag.add_node(val_node)
        dag.add_edge(interp_id, val_id)

        # Add confidence score node (passthrough — combines parents)
        conf_id = str(uuid.uuid4())
        conf_node = ActivityInstance(
            id=conf_id,
            template_id="confidence_score",
            name="DS Combination + Final Scoring",
            compute_tier="local",
            parent_ids=[val_id],
            input_refs=[],
            output_refs=[],
            parameters={},
            validation=ValidationResult(
                rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False,
            ),
            mass=_PASSTHROUGH_MASS,
            timestamp_start=datetime.now(UTC),
            session_id=session_id,
            evidence_group="interpretation",
            status="completed",
        )
        dag.add_node(conf_node)
        dag.add_edge(val_id, conf_id)

        # Compute combined belief from the confidence leaf
        scores = dag.compute_combined_belief(conf_id, self._config)

        belief = scores["belief"]
        plausibility = scores["plausibility"]
        conflict_k = scores["conflict_k"]
        ignorance = scores["ignorance"]
        remediation_count = scores["remediation_count"]

        # Generate footer
        footer_text = self._generate_footer(
            belief, plausibility, conflict_k, ignorance,
            dag.node_count, remediation_count, context,
        )

        return VerityResult(
            belief=belief,
            plausibility=plausibility,
            conflict_k=conflict_k,
            ignorance=ignorance,
            footer_text=footer_text,
            should_block=should_block,
            validation_result=validation_result,
            dag_node_count=dag.node_count,
            remediation_count=remediation_count,
        )

    def _generate_footer(
        self,
        belief: float,
        plausibility: float,
        conflict_k: float,
        ignorance: float,
        node_count: int,
        remediation_count: int,
        context: dict,
    ) -> str:
        """Generate the VERITY footer markdown."""
        # Level
        if belief >= 0.70:
            level = "HIGH"
            bar = "\u2588" * 16 + "\u2591" * 2
        elif belief >= 0.40:
            level = "MODERATE"
            bar = "\u2588" * 9 + "\u2591" * 9
        else:
            level = "LOW"
            filled = max(1, int(belief * 18))
            bar = "\u2588" * filled + "\u2591" * (18 - filled)

        # Conflict description
        if conflict_k < 0.10:
            conflict_desc = "low"
        elif conflict_k < 0.25:
            conflict_desc = "moderate"
        else:
            conflict_desc = "high"

        # Evidence summary from tool calls
        tools = context.get("tool_calls_made", [])
        if tools:
            evidence = ", ".join(tools[:5])
            if len(tools) > 5:
                evidence += f" (+{len(tools) - 5} more)"
        else:
            evidence = "no tool-backed evidence"

        # Ignorance note
        if ignorance > 0.30:
            ignorance_note = "(significant \u2014 additional data recommended)"
        elif ignorance > 0.15:
            ignorance_note = "(moderate)"
        else:
            ignorance_note = "(low)"

        footer = (
            f"\n\n--- VERITY ---\n"
            f"Confidence: [Bel: {belief:.1%}, Pl: {plausibility:.1%}]  {bar} {level}\n"
            f"Conflict: K = {conflict_k:.2f} ({conflict_desc})\n"
            f"Evidence: {evidence}\n"
            f"Ignorance: {ignorance:.1%} {ignorance_note}\n"
            f"Chain: {node_count} activities, {remediation_count} remediated\n"
            f"--------------\n"
        )

        return footer
