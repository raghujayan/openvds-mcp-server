"""Tests for the Operator Query root node.

Each Claude turn anchors its lineage in a single `operator_query` Activity
node that captures the operator's question. Edge rules:

  - `operator_query` parents every NEW root introduced this turn
    (tool nodes whose _resolve_parents returned []).
  - Fallback: if the turn added no new roots (Claude reasoned from prior
    evidence only), `operator_query` parents the interpretation directly.
  - `operator_query` contributes no belief — mass is passthrough (0, 0, 1).

Reference: verity/core/templates.py (operator_query template),
verity/integration/validation_pipeline.py (node creation + edge wiring).
"""

from __future__ import annotations

import pytest

from verity.integration.chat_interceptor import ChatInterceptor
from verity.integration.validation_pipeline import ValidationPipeline


def _all_nodes(dag, session_id="sess-1"):
    return dag.get_session_nodes(session_id)


def _op_query_nodes(dag, session_id="sess-1"):
    return [n for n in _all_nodes(dag, session_id) if n.template_id == "operator_query"]


def _children_of(dag, node_id):
    return [c.id for c in dag.get_children(node_id)]


class TestOperatorQueryCreation:
    """Every turn creates exactly one operator_query node."""

    def test_single_turn_creates_one_operator_query(self):
        ci = ChatInterceptor()
        ci.on_tool_call(
            "get_inline",
            {"survey_id": "s1", "inline_number": 2150},
            {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
            "sess-1",
        )
        pipeline = ValidationPipeline()
        pipeline.validate(
            "Seismic data shows a feature at inline 2150.",
            interceptor=ci,
            session_id="sess-1",
            trigger_query="What does inline 2150 show?",
        )

        dag = ci.get_dag("sess-1")
        ops = _op_query_nodes(dag)
        assert len(ops) == 1
        assert ops[0].name == "Query 1"
        assert ops[0].parameters.get("trigger_query") == "What does inline 2150 show?"

    def test_operator_query_has_no_belief(self):
        ci = ChatInterceptor()
        ci.on_tool_call(
            "get_inline", {"survey_id": "s1"},
            {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
            "sess-1",
        )
        pipeline = ValidationPipeline()
        pipeline.validate("desc", ci, "sess-1", trigger_query="Q")

        ops = _op_query_nodes(ci.get_dag("sess-1"))
        assert ops[0].mass.m_h == 0.0
        assert ops[0].mass.m_not_h == 0.0
        assert ops[0].mass.m_theta == 1.0

    def test_operator_query_is_root(self):
        ci = ChatInterceptor()
        ci.on_tool_call(
            "get_inline", {"survey_id": "s1"},
            {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
            "sess-1",
        )
        pipeline = ValidationPipeline()
        pipeline.validate("desc", ci, "sess-1", trigger_query="Q")

        dag = ci.get_dag("sess-1")
        op = _op_query_nodes(dag)[0]
        assert dag.get_parents(op.id) == []


class TestEdgesToToolRoots:
    """operator_query parents the NEW tool roots introduced this turn."""

    def test_metadata_root_is_parented_by_operator_query(self):
        ci = ChatInterceptor()
        # metadata_query for a fresh survey → root node (no parents)
        ci.on_tool_call(
            "osdu_get_survey_metadata",
            {"survey_id": "volve-1"},
            {"survey_id": "volve-1", "name": "Volve"},
            "sess-1",
        )
        pipeline = ValidationPipeline()
        pipeline.validate("Retrieved metadata for Volve.", ci, "sess-1", trigger_query="Find Volve")

        dag = ci.get_dag("sess-1")
        op = _op_query_nodes(dag)[0]
        metadata_nodes = [n for n in _all_nodes(dag) if n.template_id == "metadata_query"]
        assert len(metadata_nodes) == 1
        # op_query is now a parent of the metadata node
        assert op.id in [p.id for p in dag.get_parents(metadata_nodes[0].id)]

    def test_orphan_tool_is_parented_by_operator_query(self):
        """A tool that lands as a root (no matching metadata) still becomes a child of op_query."""
        ci = ChatInterceptor()
        # get_inline without a prior metadata_query → falls back to root
        ci.on_tool_call(
            "get_inline",
            {"survey_id": "s1", "inline_number": 2150},
            {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
            "sess-1",
        )
        pipeline = ValidationPipeline()
        pipeline.validate("Inline looks clean.", ci, "sess-1", trigger_query="Show inline")

        dag = ci.get_dag("sess-1")
        op = _op_query_nodes(dag)[0]
        ext_nodes = [n for n in _all_nodes(dag) if n.template_id == "seismic_extraction"]
        # op_query parents the extraction root
        assert op.id in [p.id for p in dag.get_parents(ext_nodes[0].id)]


class TestNoToolTurnFallback:
    """When a turn has no new tool roots, op_query falls through to the interpretation."""

    def test_no_tools_links_op_query_to_interpretation(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()
        # No tool calls at all this turn
        pipeline.validate(
            "Based on general knowledge the area is prospective.",
            ci,
            "sess-1",
            trigger_query="Is this prospective?",
        )

        dag = ci.get_dag("sess-1")
        op = _op_query_nodes(dag)[0]
        interp = [n for n in _all_nodes(dag) if n.template_id == "interpretation"][0]
        # op_query parents the interpretation directly
        assert op.id in [p.id for p in dag.get_parents(interp.id)]


class TestMultiTurn:
    """Each turn produces its own operator_query root."""

    def test_two_turns_produce_two_operator_queries(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()

        # Turn 1
        ci.on_tool_call(
            "get_inline", {"survey_id": "s1"},
            {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
            "sess-1",
        )
        pipeline.validate("Turn 1 interp.", ci, "sess-1", trigger_query="Q1")

        # Turn 2 — different survey creates a fresh root
        ci.on_tool_call(
            "get_inline", {"survey_id": "s2"},
            {"statistics": {"dynamic_range_db": 32, "null_trace_ratio": 0.02}},
            "sess-1",
        )
        pipeline.validate("Turn 2 interp.", ci, "sess-1", trigger_query="Q2")

        dag = ci.get_dag("sess-1")
        ops = _op_query_nodes(dag)
        assert len(ops) == 2
        queries = [o.parameters.get("trigger_query") for o in ops]
        assert set(queries) == {"Q1", "Q2"}

    def test_second_turn_op_query_only_parents_new_roots(self):
        """Turn-2 operator_query should NOT parent turn-1's already-adopted roots."""
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()

        # Turn 1: one survey
        ci.on_tool_call(
            "get_inline", {"survey_id": "s1"},
            {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
            "sess-1",
        )
        pipeline.validate("Turn 1.", ci, "sess-1", trigger_query="Q1")

        dag = ci.get_dag("sess-1")
        op1 = [o for o in _op_query_nodes(dag) if o.parameters.get("trigger_query") == "Q1"][0]
        turn1_children = set(_children_of(dag, op1.id))

        # Turn 2: new survey → new root
        ci.on_tool_call(
            "get_inline", {"survey_id": "s2"},
            {"statistics": {"dynamic_range_db": 32, "null_trace_ratio": 0.02}},
            "sess-1",
        )
        pipeline.validate("Turn 2.", ci, "sess-1", trigger_query="Q2")

        dag = ci.get_dag("sess-1")
        op2 = [o for o in _op_query_nodes(dag) if o.parameters.get("trigger_query") == "Q2"][0]
        turn2_children = set(_children_of(dag, op2.id))

        # The two op_query nodes parent disjoint sets of roots
        assert turn1_children.isdisjoint(turn2_children)
        assert len(turn2_children) >= 1


class TestLineageSerialization:
    """The op_query→root edges must be visible in node.parent_ids.

    The lineage API builds the UI edge list by reading each node's
    parent_ids list. The DAG's internal adjacency dict is not enough —
    the child node's parent_ids must also be updated or the UI will
    render op_query as an orphan.
    """

    def test_tool_root_parent_ids_include_op_query(self):
        ci = ChatInterceptor()
        ci.on_tool_call(
            "osdu_get_survey_metadata",
            {"survey_id": "volve"},
            {"survey_id": "volve", "name": "Volve"},
            "sess-1",
        )
        pipeline = ValidationPipeline()
        pipeline.validate("Retrieved metadata.", ci, "sess-1", trigger_query="Find Volve")

        dag = ci.get_dag("sess-1")
        op = _op_query_nodes(dag)[0]
        metadata_nodes = [n for n in _all_nodes(dag) if n.template_id == "metadata_query"]
        # The tool root's parent_ids must include op_query (used by lineage API)
        assert op.id in metadata_nodes[0].parent_ids

    def test_fallback_interp_parent_ids_include_op_query(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()
        # No tools — fallback should wire op_query -> interpretation
        pipeline.validate("No tools answer.", ci, "sess-1", trigger_query="Q")

        dag = ci.get_dag("sess-1")
        op = _op_query_nodes(dag)[0]
        interp = [n for n in _all_nodes(dag) if n.template_id == "interpretation"][0]
        assert op.id in interp.parent_ids


class TestQueryNumbering:
    """Each operator_query is labeled Query 1, Query 2, ... per session."""

    def test_single_turn_is_query_1(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()
        pipeline.validate("A", ci, "sess-1", trigger_query="Q")

        op = _op_query_nodes(ci.get_dag("sess-1"))[0]
        assert op.name == "Query 1"
        assert op.parameters.get("turn_number") == 1

    def test_multi_turn_numbers_increase(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()
        pipeline.validate("A", ci, "sess-1", trigger_query="Q1")
        pipeline.validate("B", ci, "sess-1", trigger_query="Q2")
        pipeline.validate("C", ci, "sess-1", trigger_query="Q3")

        ops = _op_query_nodes(ci.get_dag("sess-1"))
        names = sorted(o.name for o in ops)
        assert names == ["Query 1", "Query 2", "Query 3"]

    def test_counters_isolated_per_session(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()
        pipeline.validate("a", ci, "sess-1", trigger_query="Q")
        pipeline.validate("b", ci, "sess-1", trigger_query="Q")
        pipeline.validate("c", ci, "sess-2", trigger_query="Q")

        s1_names = {o.name for o in _op_query_nodes(ci.get_dag("sess-1"), "sess-1")}
        s2_names = {o.name for o in _op_query_nodes(ci.get_dag("sess-2"), "sess-2")}
        assert s1_names == {"Query 1", "Query 2"}
        assert s2_names == {"Query 1"}


class TestMultiTurnWiring:
    """Every turn's op_query must be a non-orphan — regression for the bug where
    only the first turn was wired correctly."""

    def test_three_turns_all_op_queries_connected(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()

        # Turn 1 — new survey
        ci.on_tool_call(
            "osdu_get_survey_metadata",
            {"survey_id": "s1"}, {"survey_id": "s1"}, "sess-1",
        )
        pipeline.validate("T1.", ci, "sess-1", trigger_query="Q1")

        # Turn 2 — another new survey (fresh root)
        ci.on_tool_call(
            "osdu_get_survey_metadata",
            {"survey_id": "s2"}, {"survey_id": "s2"}, "sess-1",
        )
        pipeline.validate("T2.", ci, "sess-1", trigger_query="Q2")

        # Turn 3 — no new tool calls, pure reasoning
        pipeline.validate("T3.", ci, "sess-1", trigger_query="Q3")

        dag = ci.get_dag("sess-1")
        for op in _op_query_nodes(dag):
            children = dag.get_children(op.id)
            assert len(children) > 0, f"{op.name} is orphan — has no children"

    def test_turn2_with_same_survey_falls_back_to_interp(self):
        """Turn 2 re-querying the same survey chains under existing metadata
        (no new root). Op_query_2 should fall back to parenting interpretation_2."""
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()

        # Turn 1
        ci.on_tool_call(
            "osdu_get_survey_metadata",
            {"survey_id": "same"}, {"survey_id": "same"}, "sess-1",
        )
        pipeline.validate("T1.", ci, "sess-1", trigger_query="Q1")

        # Turn 2: re-query same survey → chains, NOT a new root
        ci.on_tool_call(
            "osdu_get_survey_metadata",
            {"survey_id": "same"}, {"survey_id": "same"}, "sess-1",
        )
        pipeline.validate("T2.", ci, "sess-1", trigger_query="Q2")

        dag = ci.get_dag("sess-1")
        op2 = [o for o in _op_query_nodes(dag) if o.name == "Query 2"][0]
        # op2 must have at least one child — either the new metadata root
        # (if it became a root) or the interpretation (fallback).
        children = dag.get_children(op2.id)
        assert len(children) > 0
        # And parent_ids on whichever child must include op2 (used by lineage serializer).
        child = children[0]
        assert op2.id in child.parent_ids


class TestRemediationReusesOpQuery:
    """A single user turn produces exactly one op_query even if validate()
    is called multiple times (remediation retry)."""

    def test_remediation_retry_reuses_same_op_query(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()

        # First validate() — fresh turn
        pipeline.validate("Initial.", ci, "sess-1", trigger_query="Q1")

        # Simulated remediation retry: validate() called again for the SAME user turn
        pipeline.validate(
            "Remediated.", ci, "sess-1",
            trigger_query="Q1",
            is_remediation=True,
        )

        ops = _op_query_nodes(ci.get_dag("sess-1"))
        # Exactly one op_query despite two validate() calls
        assert len(ops) == 1
        assert ops[0].name == "Query 1"

    def test_new_turn_after_remediation_gets_fresh_op_query(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()

        pipeline.validate("First.", ci, "sess-1", trigger_query="Q1")
        pipeline.validate(
            "First retry.", ci, "sess-1",
            trigger_query="Q1", is_remediation=True,
        )
        # Now a brand-new user turn
        pipeline.validate("Second.", ci, "sess-1", trigger_query="Q2")

        ops = _op_query_nodes(ci.get_dag("sess-1"))
        names = sorted(o.name for o in ops)
        assert names == ["Query 1", "Query 2"]

    def test_remediation_roots_wire_under_existing_op_query(self):
        ci = ChatInterceptor()
        pipeline = ValidationPipeline()

        # Turn 1 — initial validate
        pipeline.validate("Initial.", ci, "sess-1", trigger_query="Q1")
        op_id_before = _op_query_nodes(ci.get_dag("sess-1"))[0].id

        # Remediation introduces a fresh tool root
        ci.on_tool_call(
            "osdu_get_survey_metadata",
            {"survey_id": "new-during-remediation"},
            {"survey_id": "new-during-remediation"},
            "sess-1",
        )
        pipeline.validate(
            "After remediation.", ci, "sess-1",
            trigger_query="Q1", is_remediation=True,
        )

        dag = ci.get_dag("sess-1")
        # Only one op_query still
        ops = _op_query_nodes(dag)
        assert len(ops) == 1
        assert ops[0].id == op_id_before
        # The new tool created during remediation is parented by the existing op_query
        new_metadata = [n for n in _all_nodes(dag)
                        if n.template_id == "metadata_query"]
        assert any(op_id_before in n.parent_ids for n in new_metadata)


class TestTurnRootsConsumed:
    """The interceptor's per-turn root list is drained after each validation."""

    def test_consume_drains_the_list(self):
        ci = ChatInterceptor()
        ci.on_tool_call(
            "get_inline", {"survey_id": "s1"},
            {"statistics": {"dynamic_range_db": 38}},
            "sess-1",
        )
        first = ci.consume_current_turn_new_roots("sess-1")
        second = ci.consume_current_turn_new_roots("sess-1")
        assert len(first) == 1
        assert second == []
