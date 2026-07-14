"""VERITY Activity DAG.

The DAG is the computational substrate for uncertainty propagation,
staleness detection, and conflict feedback. Nodes are ActivityInstances,
edges are parent→child dependencies.

Belief computation walks the graph using DS combination with independence
discounts (DD-3) and chain decay (SDD Section 5.11).
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Dict, List, Optional, Set

from verity.core.models import ActivityInstance, MassFunction, ThresholdConfig
from verity.core.ds_engine import (
    combine_with_discount, chain_decay, belief, plausibility, conflict_k,
    propagate_sequential,
)


_DEFAULT_CONFIG = ThresholdConfig()

# Interpretation-family templates: their belief is bounded by upstream
# evidence via sequential propagation (SDD Section 5.9). These nodes
# are derived from parent evidence, not independent sources.
_INTERPRETATION_TEMPLATES = frozenset({
    "interpretation", "remediation",
})


class ActivityDAG:
    """Directed acyclic graph of ActivityInstances."""

    def __init__(self) -> None:
        self._nodes: Dict[str, ActivityInstance] = {}
        self._children: Dict[str, List[str]] = defaultdict(list)
        self._parents: Dict[str, List[str]] = defaultdict(list)

    # -------------------------------------------------------------------
    # Construction
    # -------------------------------------------------------------------

    def add_node(self, activity: ActivityInstance) -> None:
        if activity.id in self._nodes:
            raise ValueError(f"Duplicate node ID: '{activity.id}'")
        self._nodes[activity.id] = activity

    def add_edge(self, parent_id: str, child_id: str) -> None:
        if parent_id not in self._nodes:
            raise KeyError(f"Parent node '{parent_id}' not found")
        if child_id not in self._nodes:
            raise KeyError(f"Child node '{child_id}' not found")

        # Cycle detection: child must not be an ancestor of parent
        if parent_id == child_id or parent_id in self._get_descendants(child_id):
            raise ValueError(
                f"Cycle detected: adding edge {parent_id}→{child_id} would create a cycle"
            )

        self._children[parent_id].append(child_id)
        self._parents[child_id].append(parent_id)

    # -------------------------------------------------------------------
    # Queries
    # -------------------------------------------------------------------

    def get_node(self, node_id: str) -> ActivityInstance:
        return self._nodes[node_id]

    def get_parents(self, node_id: str) -> List[ActivityInstance]:
        return [self._nodes[pid] for pid in self._parents.get(node_id, [])]

    def get_children(self, node_id: str) -> List[ActivityInstance]:
        return [self._nodes[cid] for cid in self._children.get(node_id, [])]

    def get_roots(self) -> List[ActivityInstance]:
        return [n for n in self._nodes.values() if not self._parents.get(n.id)]

    def get_leaves(self) -> List[ActivityInstance]:
        return [n for n in self._nodes.values() if not self._children.get(n.id)]

    def get_session_nodes(self, session_id: str) -> List[ActivityInstance]:
        return [n for n in self._nodes.values() if n.session_id == session_id]

    def get_ancestors(self, node_id: str) -> Set[str]:
        ancestors: Set[str] = set()
        queue = deque(self._parents.get(node_id, []))
        while queue:
            pid = queue.popleft()
            if pid not in ancestors:
                ancestors.add(pid)
                queue.extend(self._parents.get(pid, []))
        return ancestors

    @property
    def node_count(self) -> int:
        return len(self._nodes)

    @property
    def edge_count(self) -> int:
        return sum(len(children) for children in self._children.values())

    # -------------------------------------------------------------------
    # Topological sort (Kahn's algorithm)
    # -------------------------------------------------------------------

    def topological_sort(self) -> List[ActivityInstance]:
        in_degree: Dict[str, int] = {nid: 0 for nid in self._nodes}
        for nid in self._nodes:
            for pid in self._parents.get(nid, []):
                in_degree[nid] += 1

        queue = deque(nid for nid, deg in in_degree.items() if deg == 0)
        result: List[ActivityInstance] = []

        while queue:
            nid = queue.popleft()
            result.append(self._nodes[nid])
            for cid in self._children.get(nid, []):
                in_degree[cid] -= 1
                if in_degree[cid] == 0:
                    queue.append(cid)

        return result

    # -------------------------------------------------------------------
    # Belief computation
    # -------------------------------------------------------------------

    def compute_combined_belief(
        self, leaf_id: str, config: Optional[ThresholdConfig] = None,
    ) -> dict:
        """Walk DAG backward from leaf, combining parent mass functions.

        Returns dict with: belief, plausibility, conflict_k, ignorance, hops, remediation_count.
        """
        cfg = config or _DEFAULT_CONFIG
        node = self.get_node(leaf_id)  # raises KeyError if missing

        # Compute combined mass bottom-up via memoized recursion
        memo: Dict[str, MassFunction] = {}
        max_k = 0.0
        max_k_pair: Optional[tuple] = None  # (node_id_a, node_id_b, k_value)

        def _resolve(nid: str) -> MassFunction:
            nonlocal max_k, max_k_pair
            if nid in memo:
                return memo[nid]

            n = self._nodes[nid]
            parent_ids = self._parents.get(nid, [])

            if not parent_ids:
                # Root node: use its own mass
                memo[nid] = n.mass
                return n.mass

            # Resolve all parents first
            parent_masses = [(pid, _resolve(pid)) for pid in parent_ids]

            if len(parent_masses) == 1:
                # Single parent: no combination needed
                combined_parent = parent_masses[0][1]
            else:
                # Multiple parents: combine with independence discounts
                combined_parent = parent_masses[0][1]
                prev_group = self._nodes[parent_masses[0][0]].evidence_group

                prev_pid = parent_masses[0][0]
                for pid, pm in parent_masses[1:]:
                    curr_group = self._nodes[pid].evidence_group
                    discount = cfg.independence.get_discount(prev_group, curr_group)

                    k = conflict_k(combined_parent, pm)
                    if k > max_k:
                        max_k = k
                        max_k_pair = (prev_pid, pid, k)

                    combined_parent = combine_with_discount(combined_parent, pm, discount)
                    # For next iteration, use the dominant group
                    # (the group that contributed most evidence)
                    if pm.m_h > combined_parent.m_h:
                        prev_group = curr_group

            # The node's own mass modulates the parent evidence
            # For passthrough nodes (validation, confidence_score), use parent mass directly
            if n.mass.m_theta == 1.0 and n.mass.m_h == 0.0:
                memo[nid] = combined_parent
            elif n.template_id in _INTERPRETATION_TEMPLATES:
                # Interpretation is a validation gate, not an evidence source.
                # Three-way handling:
                if n.mass.m_h > 0.0:
                    # Safety fallback: if interpretation somehow has positive
                    # belief, use sequential propagation (RC1 guarantee —
                    # prevents belief from nothing).
                    bel_upstream = combined_parent.m_h
                    memo[nid] = propagate_sequential(n.mass, bel_upstream)
                elif n.mass.m_not_h > 0.0:
                    # Validation found failures: Dempster-combine the
                    # disbelief into upstream evidence. This reduces belief
                    # proportionally to failure severity. Cannot create
                    # belief from nothing (m_h=0 contributes no belief term).
                    node_group = n.evidence_group
                    parent_group = (self._nodes[parent_ids[0]].evidence_group
                                    if parent_ids else node_group)
                    discount = cfg.independence.get_discount(parent_group, node_group)
                    k = conflict_k(combined_parent, n.mass)
                    if k > max_k:
                        max_k = k
                        max_k_pair = (parent_ids[0] if parent_ids else nid, nid, k)
                    memo[nid] = combine_with_discount(combined_parent, n.mass, discount)
                else:
                    # All rules passed (m_h=0, m_not_h=0): pure passthrough.
                    # Evidence flows through unchanged.
                    memo[nid] = combined_parent
            else:
                # Combine node's own evidence with parent evidence
                node_group = n.evidence_group
                # Determine discount between node and its parents' combined evidence
                if parent_ids:
                    parent_group = self._nodes[parent_ids[0]].evidence_group
                    discount = cfg.independence.get_discount(parent_group, node_group)
                else:
                    discount = 1.0
                memo[nid] = combine_with_discount(combined_parent, n.mass, discount)

            return memo[nid]

        final_mass = _resolve(leaf_id)

        # Count hops from roots to leaf
        hops = self._max_depth(leaf_id)

        # Apply chain decay
        decayed_belief = chain_decay(final_mass.m_h, hops, cfg.chain_decay.alpha)

        # Count remediations in the ancestry
        all_ancestors = self.get_ancestors(leaf_id)
        all_nodes = all_ancestors | {leaf_id}
        remediation_count = sum(
            1 for nid in all_nodes
            if self._nodes[nid].status == "remediated"
        )

        # Build conflict detail if any conflict was detected
        conflict_detail = None
        if max_k_pair is not None:
            nid_a, nid_b, k_val = max_k_pair
            node_a = self._nodes[nid_a]
            node_b = self._nodes[nid_b]
            conflict_detail = {
                "node_a": {"id": nid_a, "name": node_a.name, "evidence_group": node_a.evidence_group},
                "node_b": {"id": nid_b, "name": node_b.name, "evidence_group": node_b.evidence_group},
                "k": k_val,
            }

        return {
            "belief": decayed_belief,
            "plausibility": 1.0 - final_mass.m_not_h,
            "conflict_k": max_k,
            "conflict_detail": conflict_detail,
            "ignorance": final_mass.m_theta,
            "disbelief": final_mass.m_not_h,
            "hops": hops,
            "remediation_count": remediation_count,
        }

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    def _get_descendants(self, node_id: str) -> Set[str]:
        descendants: Set[str] = set()
        queue = deque(self._children.get(node_id, []))
        while queue:
            cid = queue.popleft()
            if cid not in descendants:
                descendants.add(cid)
                queue.extend(self._children.get(cid, []))
        return descendants

    def _max_depth(self, node_id: str) -> int:
        """Max hops from any root to this node."""
        parent_ids = self._parents.get(node_id, [])
        if not parent_ids:
            return 0
        return 1 + max(self._max_depth(pid) for pid in parent_ids)
