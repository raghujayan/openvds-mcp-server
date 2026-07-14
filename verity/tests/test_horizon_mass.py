"""Unit tests for horizon_consistency_mass — DS mass from horizon-vs-tie residual.

Structural properties (valid mass, monotonicity) plus the intended semantics:
small residual + high coverage → belief; large residual → disbelief; low coverage →
ignorance. Spec: docs/PHASE_HORIZON_AUTOTRACK_SDD.md
"""

import pytest

from verity.core.mass_functions import horizon_consistency_mass


def _valid(m):
    assert m.m_h >= 0 and m.m_not_h >= 0 and m.m_theta >= 0
    assert m.m_h + m.m_not_h + m.m_theta == pytest.approx(1.0)


class TestHorizonConsistencyMass:
    def test_mass_is_valid_distribution(self):
        for residual in (0.0, 4.0, 10.0, 30.0):
            for cov in (0.2, 0.6, 0.95):
                _valid(horizon_consistency_mass(residual_ms=residual, coverage=cov))

    def test_small_residual_high_coverage_gives_belief(self):
        m = horizon_consistency_mass(residual_ms=1.0, coverage=0.95)
        assert m.m_h > 0.4, f"tight tie should give belief, got m_h={m.m_h}"
        assert m.m_not_h < 0.1

    def test_large_residual_gives_disbelief(self):
        m = horizon_consistency_mass(residual_ms=40.0, coverage=0.95)
        assert m.m_not_h > 0.3, f"horizon far from tie should give disbelief, got m_not_h={m.m_not_h}"
        assert m.m_h < 0.2

    def test_belief_monotonically_decreases_with_residual(self):
        residuals = [0.0, 5.0, 12.0, 25.0, 50.0]
        beliefs = [horizon_consistency_mass(residual_ms=r, coverage=0.95).m_h for r in residuals]
        assert beliefs == sorted(beliefs, reverse=True), f"m_h should fall as residual grows: {beliefs}"

    def test_low_coverage_increases_ignorance(self):
        high = horizon_consistency_mass(residual_ms=2.0, coverage=0.95)
        low = horizon_consistency_mass(residual_ms=2.0, coverage=0.3)
        assert low.m_theta > high.m_theta, "sparse tracking should be more ignorant"
        assert low.m_h < high.m_h
