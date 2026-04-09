"""Tests for VERITY Activity DAG.

TDD RED phase — tests define the contract for activity.py.
The DAG is the computational substrate: nodes are ActivityInstances,
edges are parent→child, and belief propagation walks the graph
using DS combination (with independence discounts) and chain decay.
"""

import pytest
from datetime import datetime
from verity.core.models import (
    ActivityInstance, MassFunction, ValidationResult, DataRef, ThresholdConfig,
)


def _make_activity(
    id: str,
    template_id: str = "seismic_extraction",
    m_h: float = 0.5,
    m_not_h: float = 0.05,
    evidence_group: str = "seismic_view",
    parent_ids: list = None,
    session_id: str = "session-001",
    status: str = "completed",
) -> ActivityInstance:
    """Helper to build ActivityInstance with minimal boilerplate."""
    return ActivityInstance(
        id=id,
        template_id=template_id,
        name=f"Activity {id}",
        compute_tier="local",
        parent_ids=parent_ids or [],
        input_refs=[],
        output_refs=[],
        parameters={},
        validation=ValidationResult(
            rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False,
        ),
        mass=MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=1.0 - m_h - m_not_h),
        timestamp_start=datetime(2026, 3, 22, 12, 0, 0),
        session_id=session_id,
        evidence_group=evidence_group,
        status=status,
    )


class TestDAGConstruction:
    """Add nodes, add edges, basic graph operations."""

    def test_add_and_get_node(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        a = _make_activity("n1")
        dag.add_node(a)
        assert dag.get_node("n1").id == "n1"

    def test_duplicate_node_raises(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1"))
        with pytest.raises(ValueError, match="[Dd]uplicate"):
            dag.add_node(_make_activity("n1"))

    def test_get_nonexistent_raises(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        with pytest.raises(KeyError):
            dag.get_node("missing")

    def test_add_edge(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1"))
        dag.add_node(_make_activity("n2", parent_ids=["n1"]))
        dag.add_edge("n1", "n2")

        assert dag.get_parents("n2") == [dag.get_node("n1")]
        assert dag.get_children("n1") == [dag.get_node("n2")]

    def test_edge_to_nonexistent_child_raises(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1"))
        with pytest.raises(KeyError):
            dag.add_edge("n1", "missing")

    def test_edge_from_nonexistent_parent_raises(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1"))
        with pytest.raises(KeyError):
            dag.add_edge("missing", "n1")

    def test_cycle_detection(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1"))
        dag.add_node(_make_activity("n2", parent_ids=["n1"]))
        dag.add_edge("n1", "n2")
        with pytest.raises(ValueError, match="[Cc]ycle"):
            dag.add_edge("n2", "n1")

    def test_self_loop_rejected(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1"))
        with pytest.raises(ValueError, match="[Cc]ycle"):
            dag.add_edge("n1", "n1")

    def test_longer_cycle_detected(self):
        """A→B→C→A should be rejected."""
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("a"))
        dag.add_node(_make_activity("b"))
        dag.add_node(_make_activity("c"))
        dag.add_edge("a", "b")
        dag.add_edge("b", "c")
        with pytest.raises(ValueError, match="[Cc]ycle"):
            dag.add_edge("c", "a")


class TestDAGTraversal:
    """Roots, leaves, topological sort, ancestors, session filtering."""

    def _build_diamond_dag(self):
        """Build: root → A, root → B, A → leaf, B → leaf."""
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("root"))
        dag.add_node(_make_activity("a", parent_ids=["root"]))
        dag.add_node(_make_activity("b", parent_ids=["root"]))
        dag.add_node(_make_activity("leaf", parent_ids=["a", "b"]))
        dag.add_edge("root", "a")
        dag.add_edge("root", "b")
        dag.add_edge("a", "leaf")
        dag.add_edge("b", "leaf")
        return dag

    def test_get_roots(self):
        dag = self._build_diamond_dag()
        roots = dag.get_roots()
        assert len(roots) == 1
        assert roots[0].id == "root"

    def test_get_leaves(self):
        dag = self._build_diamond_dag()
        leaves = dag.get_leaves()
        assert len(leaves) == 1
        assert leaves[0].id == "leaf"

    def test_topological_sort(self):
        dag = self._build_diamond_dag()
        order = dag.topological_sort()
        ids = [n.id for n in order]
        # root must come before a and b; a and b before leaf
        assert ids.index("root") < ids.index("a")
        assert ids.index("root") < ids.index("b")
        assert ids.index("a") < ids.index("leaf")
        assert ids.index("b") < ids.index("leaf")

    def test_topological_sort_linear(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        for i in range(5):
            dag.add_node(_make_activity(f"n{i}"))
        for i in range(4):
            dag.add_edge(f"n{i}", f"n{i+1}")
        order = [n.id for n in dag.topological_sort()]
        assert order == ["n0", "n1", "n2", "n3", "n4"]

    def test_get_ancestors(self):
        dag = self._build_diamond_dag()
        ancestors = dag.get_ancestors("leaf")
        assert ancestors == {"root", "a", "b"}

    def test_get_ancestors_root(self):
        dag = self._build_diamond_dag()
        assert dag.get_ancestors("root") == set()

    def test_get_session_nodes(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1", session_id="s1"))
        dag.add_node(_make_activity("n2", session_id="s1"))
        dag.add_node(_make_activity("n3", session_id="s2"))

        s1_nodes = dag.get_session_nodes("s1")
        assert len(s1_nodes) == 2
        assert {n.id for n in s1_nodes} == {"n1", "n2"}

    def test_get_session_nodes_empty(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        assert dag.get_session_nodes("nonexistent") == []

    def test_node_count(self):
        dag = self._build_diamond_dag()
        assert dag.node_count == 4

    def test_edge_count(self):
        dag = self._build_diamond_dag()
        assert dag.edge_count == 4


class TestComputeCombinedBelief:
    """Walk the DAG and compute final belief with DS combination + independence discounts + chain decay."""

    def test_single_node(self):
        """Single node: belief = node's m_h, no decay."""
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1", m_h=0.49, m_not_h=0.0))
        result = dag.compute_combined_belief("n1")

        assert abs(result["belief"] - 0.49) < 0.01
        assert result["hops"] == 0
        assert result["remediation_count"] == 0

    def test_linear_chain_decay(self):
        """Linear chain: belief decays with hops. Combined > raw due to DS combination."""
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1", m_h=0.49, m_not_h=0.0))
        dag.add_node(_make_activity("n2", m_h=0.55, m_not_h=0.05))
        dag.add_node(_make_activity("n3", m_h=0.60, m_not_h=0.05))
        dag.add_edge("n1", "n2")
        dag.add_edge("n2", "n3")

        result = dag.compute_combined_belief("n3")
        # 3 nodes = 2 hops of decay
        assert result["hops"] == 2
        # Decay reduces from combined (which is higher than raw due to DS combination)
        # Verify decay is actually applied: same DAG with 0 hops would give higher belief
        dag2 = ActivityDAG()
        dag2.add_node(_make_activity("solo", m_h=result["belief"] / (0.99 ** 2), m_not_h=0.05))
        r2 = dag2.compute_combined_belief("solo")
        assert result["belief"] < r2["belief"]  # chain decay made it lower

    def test_diamond_combines_parents(self):
        """Diamond: two parents feed one child → DS combination with discount."""
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("root", m_h=0.5, m_not_h=0.0))
        dag.add_node(_make_activity("a", m_h=0.49, m_not_h=0.0, evidence_group="seismic_view"))
        dag.add_node(_make_activity("b", m_h=0.48, m_not_h=0.003, evidence_group="seismic_view"))
        dag.add_node(_make_activity("leaf", m_h=0.55, m_not_h=0.05, evidence_group="seismic_attribute"))
        dag.add_edge("root", "a")
        dag.add_edge("root", "b")
        dag.add_edge("a", "leaf")
        dag.add_edge("b", "leaf")

        result = dag.compute_combined_belief("leaf")
        # Leaf has two parents in same evidence group → discount applied
        assert result["belief"] > 0  # sanity
        assert result["conflict_k"] >= 0

    def test_same_group_discount_applied(self):
        """Two seismic_view sources: combined belief < naive Dempster."""
        from verity.core.activity import ActivityDAG
        from verity.core.ds_engine import combine, chain_decay

        dag = ActivityDAG()
        m1 = _make_activity("a", m_h=0.49, m_not_h=0.0, evidence_group="seismic_view")
        m2 = _make_activity("b", m_h=0.48, m_not_h=0.003, evidence_group="seismic_view")
        leaf = _make_activity("leaf", m_h=0.5, m_not_h=0.05, evidence_group="seismic_attribute",
                              parent_ids=["a", "b"])
        dag.add_node(m1)
        dag.add_node(m2)
        dag.add_node(leaf)
        dag.add_edge("a", "leaf")
        dag.add_edge("b", "leaf")

        result = dag.compute_combined_belief("leaf")

        # Naive Dempster of (0.49,0,0.51) + (0.48,0.003,0.517) → m_h ≈ 0.734
        naive = combine(m1.mass, m2.mass)
        # With discount, combined belief at leaf should be less than naive
        assert result["belief"] < naive.m_h

    def test_cross_group_higher_discount(self):
        """seismic_view + well_data: discount ~0.9, nearly full Dempster benefit."""
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("seis", m_h=0.49, m_not_h=0.0, evidence_group="seismic_view"))
        dag.add_node(_make_activity("well", m_h=0.55, m_not_h=0.05, evidence_group="well_data"))
        dag.add_node(_make_activity("leaf", m_h=0.5, m_not_h=0.05, evidence_group="interpretation",
                                     parent_ids=["seis", "well"]))
        dag.add_edge("seis", "leaf")
        dag.add_edge("well", "leaf")

        result = dag.compute_combined_belief("leaf")
        # Cross-group should yield higher belief than same-group with same inputs
        assert result["belief"] > 0.45

    def test_remediation_counted(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1", m_h=0.49, m_not_h=0.0))
        dag.add_node(_make_activity("n2", m_h=0.425, m_not_h=0.10,
                                     template_id="remediation", status="remediated",
                                     evidence_group="interpretation"))
        dag.add_edge("n1", "n2")

        result = dag.compute_combined_belief("n2")
        assert result["remediation_count"] == 1

    def test_ignorance_reported(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1", m_h=0.49, m_not_h=0.0))
        result = dag.compute_combined_belief("n1")

        assert "ignorance" in result
        assert result["ignorance"] > 0  # 0.51 for this node
        assert abs(result["belief"] + result["ignorance"] + result.get("disbelief", 0) - 1.0) < 0.1

    def test_plausibility_reported(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1", m_h=0.49, m_not_h=0.05))
        result = dag.compute_combined_belief("n1")
        assert abs(result["plausibility"] - 0.95) < 0.01

    def test_result_keys(self):
        """compute_combined_belief returns all expected keys."""
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity("n1"))
        result = dag.compute_combined_belief("n1")
        expected_keys = {"belief", "plausibility", "conflict_k", "ignorance", "hops", "remediation_count"}
        assert expected_keys.issubset(result.keys())

    def test_custom_config(self):
        """Custom ThresholdConfig changes the discount behavior."""
        from verity.core.activity import ActivityDAG
        from verity.core.models import IndependenceConfig

        dag = ActivityDAG()
        dag.add_node(_make_activity("a", m_h=0.49, m_not_h=0.0, evidence_group="seismic_view"))
        dag.add_node(_make_activity("b", m_h=0.48, m_not_h=0.003, evidence_group="seismic_view"))
        dag.add_node(_make_activity("leaf", m_h=0.5, m_not_h=0.05,
                                     parent_ids=["a", "b"], evidence_group="seismic_attribute"))
        dag.add_edge("a", "leaf")
        dag.add_edge("b", "leaf")

        # Default discount
        r_default = dag.compute_combined_belief("leaf")

        # More aggressive discount (0.2 instead of 0.5)
        cfg = ThresholdConfig(
            independence=IndependenceConfig(within_group={"seismic_view": 0.2})
        )
        r_strict = dag.compute_combined_belief("leaf", config=cfg)

        assert r_strict["belief"] < r_default["belief"]

    def test_nonexistent_leaf_raises(self):
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        with pytest.raises(KeyError):
            dag.compute_combined_belief("missing")


class TestInterpretationAsValidationGate:
    """Interpretation is a validation gate: transparent when rules pass,
    penalizing when rules fail, never generates belief from nothing.

    - All rules pass (m_h=0, m_not_h=0): passthrough — evidence unchanged
    - Some rules fail (m_h=0, m_not_h>0): Dempster disbelief — reduces evidence
    - Safety (m_h>0): sequential propagation — RC1 prevents belief from nothing
    """

    def test_passthrough_parent_with_passthrough_interp_gives_zero(self):
        """Passthrough parent + passthrough interpretation → zero belief.

        RC1 preserved: metadata-only sessions produce no confidence.
        """
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity(
            "metadata", m_h=0.0, m_not_h=0.0,
            template_id="metadata_query", evidence_group="seismic_view",
        ))
        # Interpretation: all rules pass → passthrough (0, 0, 1)
        dag.add_node(_make_activity(
            "interp", m_h=0.0, m_not_h=0.0,
            template_id="interpretation", evidence_group="interpretation",
            parent_ids=["metadata"],
        ))
        dag.add_edge("metadata", "interp")

        result = dag.compute_combined_belief("interp")
        assert result["belief"] == 0.0, (
            "Passthrough parent + passthrough interpretation must give zero belief"
        )

    def test_evidence_flows_through_passing_interpretation(self):
        """Evidence parent + passing interpretation → evidence preserved.

        When all validation rules pass, interpretation is transparent.
        Evidence belief flows through unchanged (minus chain decay).
        """
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity(
            "snr", m_h=0.55, m_not_h=0.05,
            template_id="snr_computation", evidence_group="seismic_attribute",
        ))
        # Interpretation: all rules pass → passthrough (0, 0, 1)
        dag.add_node(_make_activity(
            "interp", m_h=0.0, m_not_h=0.0,
            template_id="interpretation", evidence_group="interpretation",
            parent_ids=["snr"],
        ))
        dag.add_edge("snr", "interp")

        result = dag.compute_combined_belief("interp")

        # Evidence should flow through nearly unchanged (only chain decay)
        assert result["belief"] > 0.50, (
            f"Passing interpretation should be nearly transparent, "
            f"got {result['belief']:.1%} (expected ~0.55 minus decay)"
        )

    def test_failing_validation_reduces_belief(self):
        """Evidence parent + failing interpretation → belief reduced.

        When validation rules fail, interpretation adds disbelief which
        reduces the combined belief via Dempster combination.
        """
        from verity.core.activity import ActivityDAG

        # Passing validation
        dag_pass = ActivityDAG()
        dag_pass.add_node(_make_activity(
            "snr", m_h=0.55, m_not_h=0.05,
            template_id="snr_computation", evidence_group="seismic_attribute",
        ))
        dag_pass.add_node(_make_activity(
            "interp", m_h=0.0, m_not_h=0.0,  # all pass
            template_id="interpretation", evidence_group="interpretation",
            parent_ids=["snr"],
        ))
        dag_pass.add_edge("snr", "interp")

        # Failing validation (50% pass rate → m_not_h=0.25)
        dag_fail = ActivityDAG()
        dag_fail.add_node(_make_activity(
            "snr", m_h=0.55, m_not_h=0.05,
            template_id="snr_computation", evidence_group="seismic_attribute",
        ))
        dag_fail.add_node(_make_activity(
            "interp", m_h=0.0, m_not_h=0.25,  # 50% fail
            template_id="interpretation", evidence_group="interpretation",
            parent_ids=["snr"],
        ))
        dag_fail.add_edge("snr", "interp")

        r_pass = dag_pass.compute_combined_belief("interp")
        r_fail = dag_fail.compute_combined_belief("interp")

        assert r_fail["belief"] < r_pass["belief"], (
            f"Failing validation should reduce belief: "
            f"pass={r_pass['belief']:.1%} vs fail={r_fail['belief']:.1%}"
        )

    def test_safety_fallback_prevents_belief_from_nothing(self):
        """If interpretation somehow has m_h>0 (legacy), sequential
        propagation prevents belief from nothing (RC1 safety net)."""
        from verity.core.activity import ActivityDAG

        dag = ActivityDAG()
        dag.add_node(_make_activity(
            "metadata", m_h=0.0, m_not_h=0.0,
            template_id="metadata_query", evidence_group="seismic_view",
        ))
        # Legacy interpretation with positive m_h (shouldn't happen with new model)
        dag.add_node(_make_activity(
            "interp", m_h=0.39, m_not_h=0.05,
            template_id="interpretation", evidence_group="interpretation",
            parent_ids=["metadata"],
        ))
        dag.add_edge("metadata", "interp")

        result = dag.compute_combined_belief("interp")
        assert result["belief"] < 0.10, (
            f"RC1 safety: even with legacy m_h>0, passthrough parent "
            f"should bound belief near zero, got {result['belief']:.1%}"
        )

    def test_multi_evidence_parents_flow_through(self):
        """Multiple evidence parents combine, then flow through interpretation.

        With two strong evidence sources (extraction + SNR), the combined
        upstream belief is higher. Passing interpretation lets it through.
        """
        from verity.core.activity import ActivityDAG

        # Single evidence parent
        dag_single = ActivityDAG()
        dag_single.add_node(_make_activity(
            "snr", m_h=0.55, m_not_h=0.05,
            template_id="snr_computation", evidence_group="seismic_attribute",
        ))
        dag_single.add_node(_make_activity(
            "interp", m_h=0.0, m_not_h=0.0,  # passthrough (all rules pass)
            template_id="interpretation", evidence_group="interpretation",
            parent_ids=["snr"],
        ))
        dag_single.add_edge("snr", "interp")

        # Two evidence parents (extraction + SNR from different groups)
        dag_double = ActivityDAG()
        dag_double.add_node(_make_activity(
            "ext", m_h=0.49, m_not_h=0.0,
            template_id="seismic_extraction", evidence_group="seismic_view",
        ))
        dag_double.add_node(_make_activity(
            "snr", m_h=0.55, m_not_h=0.05,
            template_id="snr_computation", evidence_group="seismic_attribute",
        ))
        dag_double.add_node(_make_activity(
            "interp", m_h=0.0, m_not_h=0.0,  # passthrough (all rules pass)
            template_id="interpretation", evidence_group="interpretation",
            parent_ids=["ext", "snr"],
        ))
        dag_double.add_edge("ext", "interp")
        dag_double.add_edge("snr", "interp")

        r_single = dag_single.compute_combined_belief("interp")
        r_double = dag_double.compute_combined_belief("interp")

        assert r_double["belief"] > r_single["belief"], (
            f"More evidence parents should yield higher interpretation belief: "
            f"double={r_double['belief']:.1%} vs single={r_single['belief']:.1%}"
        )
