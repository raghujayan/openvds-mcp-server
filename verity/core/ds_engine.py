"""VERITY Dempster-Shafer engine.

Implements Dempster's rule of combination, sequential propagation,
and chain decay. Pure Python, zero external deps.

Reference: SDD Sections 5.8–5.10.
"""

from __future__ import annotations

from typing import List

from verity.core.models import MassFunction


def conflict_k(m1: MassFunction, m2: MassFunction) -> float:
    """Compute conflict factor K between two mass functions.

    K = m1(H)*m2(¬H) + m1(¬H)*m2(H)
    """
    return m1.m_h * m2.m_not_h + m1.m_not_h * m2.m_h


def combine(m1: MassFunction, m2: MassFunction) -> MassFunction:
    """Dempster combination of two mass functions (SDD Section 5.8).

    Raises ValueError if K >= 1.0 (total conflict).
    """
    k = conflict_k(m1, m2)
    if k >= 1.0 - 1e-12:
        raise ValueError(
            f"Total conflict (K={k:.6f}): sources completely contradict each other"
        )

    norm = 1.0 - k

    m_h = (
        m1.m_h * m2.m_h
        + m1.m_h * m2.m_theta
        + m1.m_theta * m2.m_h
    ) / norm

    m_not_h = (
        m1.m_not_h * m2.m_not_h
        + m1.m_not_h * m2.m_theta
        + m1.m_theta * m2.m_not_h
    ) / norm

    m_theta = (m1.m_theta * m2.m_theta) / norm

    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=m_theta)


def combine_with_discount(
    m1: MassFunction, m2: MassFunction, discount: float
) -> MassFunction:
    """Discounted Dempster combination for correlated sources (SDD Section 5.8.3).

    discount=1.0 → standard Dempster (fully independent)
    discount=0.0 → no combination benefit (take max of each mass)
    Intermediate values blend between the two.
    """
    if not 0.0 <= discount <= 1.0:
        raise ValueError(f"Discount must be in [0, 1], got {discount}")

    if discount == 1.0:
        return combine(m1, m2)

    m_dempster = combine(m1, m2)

    if discount == 0.0:
        # Fully dependent: take max belief, max disbelief, remainder is ignorance
        m_h = max(m1.m_h, m2.m_h)
        m_not_h = max(m1.m_not_h, m2.m_not_h)
        m_theta = 1.0 - m_h - m_not_h
        return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=m_theta)

    m_h = m_dempster.m_h * discount + max(m1.m_h, m2.m_h) * (1.0 - discount)
    m_not_h = m_dempster.m_not_h * discount + max(m1.m_not_h, m2.m_not_h) * (1.0 - discount)
    m_theta = 1.0 - m_h - m_not_h

    # When high-conflict sources are discounted, the blend of Dempster (which
    # normalizes away conflict) and max (which doesn't) can produce m_h + m_not_h > 1.
    # Renormalize proportionally to preserve the relative strength of belief vs disbelief.
    if m_theta < 0:
        total = m_h + m_not_h
        m_h = m_h / total
        m_not_h = m_not_h / total
        m_theta = 0.0

    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=m_theta)


def combine_multiple(sources: List[MassFunction], discount: float = 1.0) -> MassFunction:
    """Iteratively combine multiple mass functions.

    discount: independence discount applied at each pairwise combination step.
    discount=1.0 (default) gives standard Dempster combination.
    """
    if not sources:
        raise ValueError("Empty source list: need at least one mass function")
    result = sources[0]
    for m in sources[1:]:
        result = combine_with_discount(result, m, discount)
    return result


def propagate_sequential(m_operation: MassFunction, bel_upstream: float) -> MassFunction:
    """Sequential propagation: downstream belief bounded by upstream (SDD Section 5.9).

    m_downstream(H) = m_operation(H) * Bel_upstream
    m_downstream(¬H) = m_operation(¬H)  (disbelief passes through)
    m_downstream(Θ) = 1.0 - m_downstream(H) - m_downstream(¬H)
    """
    m_h = m_operation.m_h * bel_upstream
    m_not_h = m_operation.m_not_h
    m_theta = 1.0 - m_h - m_not_h
    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=m_theta)


def chain_decay(belief: float, hops: int, alpha: float = 0.99) -> float:
    """Chain decay: Bel_final = Bel * α^n (SDD Section 5.10)."""
    return belief * (alpha ** hops)


def belief(m: MassFunction) -> float:
    """Bel(H) = m(H)."""
    return m.m_h


def plausibility(m: MassFunction) -> float:
    """Pl(H) = 1 - Bel(¬H) = 1 - m(¬H)."""
    return 1.0 - m.m_not_h
