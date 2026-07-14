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
from typing import Dict, Optional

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
        self._previous_belief: Dict[str, float] = {}  # session_id → last belief

    def validate(
        self,
        response_text: str,
        interceptor: ChatInterceptor,
        session_id: str,
        trigger_query: Optional[str] = None,
        model_name: Optional[str] = None,
        is_remediation: bool = False,
    ) -> VerityResult:
        """Validate a Claude response and compute VERITY scores."""
        # Get context from interceptor
        context = interceptor.get_session_context(session_id)
        # Include the user's trigger query so rules can consider operator intent
        # (e.g., VR-W21 substitution detection on the prompt, not just the response).
        if trigger_query:
            context["trigger_query"] = trigger_query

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

        # ---- Operator Query root ------------------------------------------
        # Every USER turn anchors its lineage in a single operator_query root
        # node that captures the "why" — the operator's question. Remediation
        # retries reuse the same op_query so a single question produces one
        # root even if validate() is called multiple times.
        existing_op_id = interceptor.get_current_turn_op_id(session_id) if is_remediation else None
        if existing_op_id is not None:
            op_id = existing_op_id
            op_node = dag.get_node(op_id)
        else:
            op_id = str(uuid.uuid4())
            turn_number = interceptor.next_turn_number(session_id)
            op_node = ActivityInstance(
                id=op_id,
                template_id="operator_query",
                name=f"Query {turn_number}",
                compute_tier="local",
                parent_ids=[],
                input_refs=[],
                output_refs=[],
                parameters={
                    "description": (trigger_query or "Operator query (not recorded)"),
                    "actor": "Operator",
                    "trigger_query": trigger_query,
                    "turn_number": turn_number,
                    "_diagnostics": {
                        "template": "operator_query",
                        "inputs": {"turn": turn_number, "query": trigger_query or ""},
                        "steps": [
                            f"Turn {turn_number}: operator posed a question that triggered this lineage chain.",
                            "No belief contribution — this node captures intent, not evidence.",
                        ],
                        "result": "Passthrough (0% own confidence — anchors the chain)",
                    },
                },
                validation=ValidationResult(
                    rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False,
                ),
                mass=_PASSTHROUGH_MASS,
                timestamp_start=datetime.now(UTC),
                session_id=session_id,
                evidence_group="external",
                status="completed",
            )
            dag.add_node(op_node)
            interceptor.set_current_turn_op_id(session_id, op_id)

        new_roots = interceptor.consume_current_turn_new_roots(session_id)
        for root_id in new_roots:
            # Safe: op_node was just created and has no descendants yet,
            # or (remediation) op_node's descendants are independent of root_id.
            dag.add_edge(op_id, root_id)
            # Keep the child's parent_ids in sync with the DAG adjacency so the
            # lineage serializer (which reads node.parent_ids directly) emits
            # the op_query→root edges.
            root_node = dag.get_node(root_id)
            if op_id not in root_node.parent_ids:
                root_node.parent_ids.append(op_id)

        # Add interpretation node — multi-parent merge of LEAF evidence nodes.
        # Only connect to evidence nodes that aren't ancestors of other evidence
        # nodes, so evidence doesn't get double-counted during DS combination.
        # The DAG structure already propagates ancestor evidence correctly.
        interp_id = str(uuid.uuid4())
        evidence_ids = interceptor.get_evidence_node_ids(session_id)
        if evidence_ids:
            # Filter to leaf evidence: remove any evidence node that is an
            # ancestor of another evidence node in the list.
            evidence_set = set(evidence_ids)
            ancestor_of_any: set = set()
            for eid in evidence_ids:
                ancestor_of_any.update(dag.get_ancestors(eid) & evidence_set)
            parent_ids = [eid for eid in evidence_ids if eid not in ancestor_of_any]
        elif last_tool_id:
            parent_ids = [last_tool_id]
        else:
            parent_ids = []
        cfg = self._config or ThresholdConfig()
        failure_rate = 1.0 - pass_rate

        # Resolve actor with model name
        import os
        model_display = model_name or "Claude"
        # Shorten model ID to friendly name (e.g., "claude-sonnet-4-5-20250929" → "Claude Sonnet 4.5")
        if "opus" in model_display.lower():
            model_display = "Claude Opus"
        elif "sonnet" in model_display.lower():
            model_display = "Claude Sonnet"
        elif "haiku" in model_display.lower():
            model_display = "Claude Haiku"

        operator = os.getenv("GEOAGENT_OPERATOR", "Operator")

        interp_node = ActivityInstance(
            id=interp_id,
            template_id="interpretation",
            name="Geological Interpretation",
            compute_tier="cloud",
            parent_ids=parent_ids,
            input_refs=[],
            output_refs=[],
            parameters={
                "description": f"Validated {model_display}'s geological interpretation ({pass_count}/{total} rules passed)",
                "actor": model_display,
                "operator": operator,
                "model_name": model_name,
                "trigger_query": trigger_query,
                "response_length": len(response_text),
                "_diagnostics": {
                    "template": "interpretation",
                    "inputs": {
                        "validation_pass_rate": round(pass_rate, 3),
                        "rules_passed": pass_count,
                        "rules_total": total,
                        "failure_rate": round(failure_rate, 3),
                    },
                    "steps": [
                        f"{pass_count} of {total} validation rules passed (pass rate: {pass_rate:.0%})",
                        "Validation gate: transparent when rules pass, disbelief when rules fail",
                        f"Disbelief = failure_rate ({failure_rate:.2f}) x max_disbelief ({cfg.interpretation.max_disbelief}) = {interp_mass.m_not_h:.3f}",
                    ],
                    "validation_rules": [
                        {
                            "passed": r.passed,
                            "message": r.message,
                        }
                        for r in validation_result.rules_evaluated
                    ],
                    "result": f"Support={interp_mass.m_h:.3f}, Doubt={interp_mass.m_not_h:.3f}, Uncertainty={interp_mass.m_theta:.3f}",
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

        # If this turn introduced no new tool roots, the operator_query node
        # has no children — anchor it to the interpretation directly so the
        # "why → what was concluded" chain stays visible even for zero-tool turns.
        if not new_roots:
            dag.add_edge(op_id, interp_id)
            if op_id not in interp_node.parent_ids:
                interp_node.parent_ids.append(op_id)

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
                "description": f"Deterministic rule evaluation: {pass_count}/{total} rules passed",
                "actor": "VERITY Rule Engine",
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
            name="Evidence Combination + Final Scoring",
            compute_tier="local",
            parent_ids=[val_id],
            input_refs=[],
            output_refs=[],
            parameters={
                "description": "Weighted combination of all evidence sources with chain decay",
                "actor": "VERITY Confidence Engine",
            },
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

        # Sync pipeline nodes to OSDU. op_node is only synced on first creation
        # (remediation retries reuse the existing, already-synced op_query).
        if interceptor._sync_adapter is not None:
            pipeline_nodes = [interp_node, val_node, conf_node]
            if existing_op_id is None:
                pipeline_nodes.insert(0, op_node)
            for node in pipeline_nodes:
                interceptor._fire_and_forget_sync(node)

        # Compute combined belief from the confidence leaf
        scores = dag.compute_combined_belief(conf_id, self._config)

        belief = scores["belief"]
        plausibility = scores["plausibility"]
        conflict_k = scores["conflict_k"]
        ignorance = scores["ignorance"]
        remediation_count = scores["remediation_count"]

        # Generate footer with belief delta from previous turn
        previous_belief = self._previous_belief.get(session_id, 0.0)
        footer_text = self._generate_footer(
            belief, plausibility, conflict_k, ignorance,
            dag.node_count, remediation_count, context,
            previous_belief=previous_belief,
        )
        self._previous_belief[session_id] = belief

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
        previous_belief: float = 0.0,
    ) -> str:
        """Generate a brief VERITY prompt directing users to the panel."""
        # Level
        if belief >= 0.70:
            level = "HIGH"
        elif belief >= 0.40:
            level = "MODERATE"
        else:
            level = "LOW"

        # Belief delta from previous state
        delta = belief - previous_belief
        if previous_belief > 0.001 and abs(delta) > 0.001:
            if delta > 0:
                delta_text = f" (+{delta:.1%} from previous)"
            else:
                delta_text = f" ({delta:.1%} from previous)"
        elif previous_belief < 0.001 and belief > 0.001:
            delta_text = " (first evidence)"
        else:
            delta_text = ""

        # Why check the panel
        if belief < 0.15:
            reason = "See what evidence is needed to build confidence."
        elif ignorance > 0.30:
            reason = "Additional data sources could strengthen this assessment."
        elif conflict_k >= 0.25:
            reason = "Evidence sources show disagreement that needs resolution."
        elif belief >= 0.70:
            reason = "Strong multi-source evidence supports this interpretation."
        else:
            reason = "Review the evidence chain and what could strengthen it."

        footer = (
            f"\n\n**VERITY Confidence: {belief:.1%} {level}**{delta_text} \u2014 "
            f"Check the VERITY panel for the full evidence chain. {reason}\n"
        )

        return footer
