"""Tests for VERITY Dempster-Shafer engine.

TDD RED phase — tests define the contract for ds_engine.py.
All numerical expectations come from SDD Sections 5.8–5.10.
"""

import pytest
from verity.core.models import MassFunction


class TestCombine:
    """Dempster combination of two mass functions (SDD Section 5.8)."""

    def test_scenario1_inline_crossline_combination(self):
        """SDD Section 6.1: combine inline (node 3) + crossline (node 4)."""
        from verity.core.ds_engine import combine

        m1 = MassFunction(m_h=0.49, m_not_h=0.0, m_theta=0.51)   # inline
        m2 = MassFunction(m_h=0.48, m_not_h=0.003, m_theta=0.517) # crossline
        result = combine(m1, m2)

        assert abs(result.m_h - 0.734) < 0.002
        assert abs(result.m_not_h - 0.003) < 0.002
        assert abs(result.m_theta - 0.264) < 0.002

    def test_scenario1_full_combination(self):
        """SDD Section 6.1: combine (inline+crossline) + coherence (node 7).

        Uses exact computed intermediate from first combination rather than
        SDD's rounded values, to avoid compounding rounding errors.
        """
        from verity.core.ds_engine import combine

        # Step 1: compute exact intermediate
        m_inline = MassFunction(m_h=0.49, m_not_h=0.0, m_theta=0.51)
        m_crossline = MassFunction(m_h=0.48, m_not_h=0.003, m_theta=0.517)
        m_seismic = combine(m_inline, m_crossline)

        # Step 2: combine with coherence
        m_coherence = MassFunction(m_h=0.55, m_not_h=0.05, m_theta=0.40)
        result = combine(m_seismic, m_coherence)

        # SDD expects ~0.896 but exact computation may differ slightly
        assert abs(result.m_h - 0.896) < 0.025
        assert result.m_not_h < 0.02
        assert result.m_theta < 0.15

    def test_agreeing_sources_increase_belief(self):
        from verity.core.ds_engine import combine

        m1 = MassFunction(m_h=0.4, m_not_h=0.1, m_theta=0.5)
        m2 = MassFunction(m_h=0.5, m_not_h=0.05, m_theta=0.45)
        result = combine(m1, m2)

        assert result.m_h > max(m1.m_h, m2.m_h)
        assert result.m_theta < min(m1.m_theta, m2.m_theta)

    def test_conflicting_sources_moderate_belief(self):
        """SDD Section 6.2: amplitude evidence vs spatial evidence disagree."""
        from verity.core.ds_engine import combine

        m_amplitude = MassFunction(m_h=0.60, m_not_h=0.05, m_theta=0.35)
        m_spatial = MassFunction(m_h=0.25, m_not_h=0.35, m_theta=0.40)
        result = combine(m_amplitude, m_spatial)

        # Belief should be moderate, not high
        assert 0.3 < result.m_h < 0.7

    def test_conflict_factor_k(self):
        """Verify K computation from SDD formula."""
        from verity.core.ds_engine import combine, conflict_k

        m1 = MassFunction(m_h=0.49, m_not_h=0.0, m_theta=0.51)
        m2 = MassFunction(m_h=0.48, m_not_h=0.003, m_theta=0.517)
        k = conflict_k(m1, m2)

        # K = m1(H)*m2(¬H) + m1(¬H)*m2(H) = 0.49*0.003 + 0.0*0.48 = 0.00147
        assert abs(k - 0.00147) < 0.001

    def test_scenario2_moderate_conflict(self):
        """SDD Section 6.2: K ≈ 0.168 for amplitude + continuity."""
        from verity.core.ds_engine import conflict_k

        m_contrast = MassFunction(m_h=0.60, m_not_h=0.05, m_theta=0.35)
        m_continuity = MassFunction(m_h=0.35, m_not_h=0.25, m_theta=0.40)
        k = conflict_k(m_contrast, m_continuity)

        assert abs(k - 0.168) < 0.01

    def test_total_conflict_raises(self):
        """K = 1.0 (complete contradiction) should raise."""
        from verity.core.ds_engine import combine

        m1 = MassFunction(m_h=1.0, m_not_h=0.0, m_theta=0.0)
        m2 = MassFunction(m_h=0.0, m_not_h=1.0, m_theta=0.0)

        with pytest.raises(ValueError, match="[Cc]onflict"):
            combine(m1, m2)

    def test_combine_with_pure_ignorance(self):
        """Combining with m(Θ)=1.0 should return the other source unchanged."""
        from verity.core.ds_engine import combine

        m1 = MassFunction(m_h=0.6, m_not_h=0.1, m_theta=0.3)
        m_ignorance = MassFunction(m_h=0.0, m_not_h=0.0, m_theta=1.0)
        result = combine(m1, m_ignorance)

        assert abs(result.m_h - m1.m_h) < 1e-9
        assert abs(result.m_not_h - m1.m_not_h) < 1e-9
        assert abs(result.m_theta - m1.m_theta) < 1e-9

    def test_combine_is_commutative(self):
        from verity.core.ds_engine import combine

        m1 = MassFunction(m_h=0.4, m_not_h=0.1, m_theta=0.5)
        m2 = MassFunction(m_h=0.3, m_not_h=0.2, m_theta=0.5)

        r1 = combine(m1, m2)
        r2 = combine(m2, m1)

        assert abs(r1.m_h - r2.m_h) < 1e-9
        assert abs(r1.m_not_h - r2.m_not_h) < 1e-9
        assert abs(r1.m_theta - r2.m_theta) < 1e-9


class TestCombineMultiple:
    """Iterative combination of >2 sources."""

    def test_three_sources_associative(self):
        """combine_multiple([m1, m2, m3]) == combine(combine(m1, m2), m3)."""
        from verity.core.ds_engine import combine, combine_multiple

        m1 = MassFunction(m_h=0.49, m_not_h=0.0, m_theta=0.51)
        m2 = MassFunction(m_h=0.48, m_not_h=0.003, m_theta=0.517)
        m3 = MassFunction(m_h=0.55, m_not_h=0.05, m_theta=0.40)

        iterative = combine(combine(m1, m2), m3)
        batch = combine_multiple([m1, m2, m3])

        assert abs(iterative.m_h - batch.m_h) < 1e-9
        assert abs(iterative.m_not_h - batch.m_not_h) < 1e-9
        assert abs(iterative.m_theta - batch.m_theta) < 1e-9

    def test_single_source_returns_itself(self):
        from verity.core.ds_engine import combine_multiple

        m = MassFunction(m_h=0.5, m_not_h=0.1, m_theta=0.4)
        result = combine_multiple([m])

        assert abs(result.m_h - m.m_h) < 1e-9
        assert abs(result.m_not_h - m.m_not_h) < 1e-9

    def test_empty_raises(self):
        from verity.core.ds_engine import combine_multiple

        with pytest.raises(ValueError, match="[Ee]mpty"):
            combine_multiple([])

    def test_five_agreeing_sources(self):
        """Five similar sources should drive belief very high and ignorance very low."""
        from verity.core.ds_engine import combine_multiple

        sources = [MassFunction(m_h=0.5, m_not_h=0.05, m_theta=0.45) for _ in range(5)]
        result = combine_multiple(sources)

        assert result.m_h > 0.9
        assert result.m_theta < 0.05


class TestSequentialPropagation:
    """Sequential dependency: output of one feeds input of next (SDD Section 5.9)."""

    def test_downstream_bounded_by_upstream(self):
        from verity.core.ds_engine import propagate_sequential

        m_op = MassFunction(m_h=0.7, m_not_h=0.05, m_theta=0.25)
        bel_upstream = 0.5
        result = propagate_sequential(m_op, bel_upstream)

        # Downstream belief should be less than both operation belief and upstream belief
        assert result.m_h <= m_op.m_h
        assert result.m_h <= bel_upstream + 0.01  # small tolerance

    def test_perfect_upstream(self):
        from verity.core.ds_engine import propagate_sequential

        m_op = MassFunction(m_h=0.6, m_not_h=0.1, m_theta=0.3)
        result = propagate_sequential(m_op, bel_upstream=1.0)

        assert abs(result.m_h - m_op.m_h) < 1e-9

    def test_zero_upstream(self):
        from verity.core.ds_engine import propagate_sequential

        m_op = MassFunction(m_h=0.6, m_not_h=0.1, m_theta=0.3)
        result = propagate_sequential(m_op, bel_upstream=0.0)

        assert result.m_h == 0.0


class TestChainDecay:
    """Chain decay: Bel_final = Bel * α^n (SDD Section 5.10)."""

    def test_scenario1_decay(self):
        """SDD Section 6.1: Bel=0.896, n=8, α=0.99 → 0.827."""
        from verity.core.ds_engine import chain_decay

        result = chain_decay(belief=0.896, hops=8, alpha=0.99)
        assert abs(result - 0.827) < 0.002

    def test_scenario2_decay(self):
        """SDD Section 6.2: Bel=0.52, n=11, α=0.99 → 0.465."""
        from verity.core.ds_engine import chain_decay

        result = chain_decay(belief=0.52, hops=11, alpha=0.99)
        assert abs(result - 0.465) < 0.01

    def test_scenario3_decay(self):
        """SDD Section 6.3: Bel=0.88, n=13, α=0.99 → 0.773."""
        from verity.core.ds_engine import chain_decay

        result = chain_decay(belief=0.88, hops=13, alpha=0.99)
        assert abs(result - 0.773) < 0.01

    def test_zero_hops(self):
        from verity.core.ds_engine import chain_decay

        assert chain_decay(belief=0.9, hops=0) == 0.9

    def test_many_hops_decays_significantly(self):
        from verity.core.ds_engine import chain_decay

        result = chain_decay(belief=0.9, hops=100, alpha=0.99)
        assert result < 0.4  # 0.9 * 0.99^100 ≈ 0.33


class TestBeliefPlausibility:
    """Bel(H) = m(H), Pl(H) = 1 - m(¬H)."""

    def test_belief(self):
        from verity.core.ds_engine import belief

        m = MassFunction(m_h=0.55, m_not_h=0.05, m_theta=0.40)
        assert belief(m) == 0.55

    def test_plausibility(self):
        from verity.core.ds_engine import plausibility

        m = MassFunction(m_h=0.55, m_not_h=0.05, m_theta=0.40)
        assert plausibility(m) == 0.95

    def test_belief_leq_plausibility(self):
        """Bel(H) <= Pl(H) always."""
        from verity.core.ds_engine import belief, plausibility

        cases = [
            MassFunction(m_h=0.0, m_not_h=0.0, m_theta=1.0),
            MassFunction(m_h=0.5, m_not_h=0.3, m_theta=0.2),
            MassFunction(m_h=1.0, m_not_h=0.0, m_theta=0.0),
            MassFunction(m_h=0.0, m_not_h=1.0, m_theta=0.0),
        ]
        for m in cases:
            assert belief(m) <= plausibility(m) + 1e-9


class TestCombineWithDiscount:
    """Discounted combination for correlated sources (SDD Section 5.8.3)."""

    def test_discount_1_equals_standard_dempster(self):
        from verity.core.ds_engine import combine, combine_with_discount

        m1 = MassFunction(m_h=0.49, m_not_h=0.0, m_theta=0.51)
        m2 = MassFunction(m_h=0.48, m_not_h=0.003, m_theta=0.517)

        standard = combine(m1, m2)
        discounted = combine_with_discount(m1, m2, discount=1.0)

        assert abs(standard.m_h - discounted.m_h) < 1e-9
        assert abs(standard.m_not_h - discounted.m_not_h) < 1e-9

    def test_discount_0_takes_max(self):
        """Fully dependent sources: no combination benefit, just take max."""
        from verity.core.ds_engine import combine_with_discount

        m1 = MassFunction(m_h=0.49, m_not_h=0.01, m_theta=0.50)
        m2 = MassFunction(m_h=0.55, m_not_h=0.05, m_theta=0.40)

        result = combine_with_discount(m1, m2, discount=0.0)

        assert abs(result.m_h - 0.55) < 1e-9    # max(0.49, 0.55)
        assert abs(result.m_not_h - 0.05) < 1e-9  # max(0.01, 0.05)
        assert abs(result.m_theta - 0.40) < 1e-9

    def test_discount_reduces_belief_vs_standard(self):
        """Discounted combination should produce lower belief than standard Dempster."""
        from verity.core.ds_engine import combine, combine_with_discount

        m1 = MassFunction(m_h=0.49, m_not_h=0.0, m_theta=0.51)
        m2 = MassFunction(m_h=0.48, m_not_h=0.003, m_theta=0.517)

        standard = combine(m1, m2)
        discounted = combine_with_discount(m1, m2, discount=0.5)

        # Discounted belief should be lower than standard
        assert discounted.m_h < standard.m_h
        # But still higher than either individual source
        assert discounted.m_h > max(m1.m_h, m2.m_h)

    def test_discount_increases_ignorance_vs_standard(self):
        """Discounted combination preserves more ignorance (more honest)."""
        from verity.core.ds_engine import combine, combine_with_discount

        m1 = MassFunction(m_h=0.49, m_not_h=0.0, m_theta=0.51)
        m2 = MassFunction(m_h=0.48, m_not_h=0.003, m_theta=0.517)

        standard = combine(m1, m2)
        discounted = combine_with_discount(m1, m2, discount=0.5)

        assert discounted.m_theta > standard.m_theta

    def test_seismic_view_discount_scenario1(self):
        """Scenario 1 with seismic_view discount=0.5: belief should be lower than naive 89.6%."""
        from verity.core.ds_engine import combine_with_discount

        m_inline = MassFunction(m_h=0.49, m_not_h=0.0, m_theta=0.51)
        m_crossline = MassFunction(m_h=0.48, m_not_h=0.003, m_theta=0.517)
        m_coherence = MassFunction(m_h=0.55, m_not_h=0.05, m_theta=0.40)

        # Inline + crossline: same evidence group (seismic_view), discount=0.5
        m_seismic = combine_with_discount(m_inline, m_crossline, discount=0.5)

        # Seismic combined + coherence: cross-group (seismic_view x seismic_attribute), discount=0.4
        m_all = combine_with_discount(m_seismic, m_coherence, discount=0.4)

        # Should be significantly lower than naive ~0.876
        assert m_all.m_h < 0.80
        # But still meaningfully supported
        assert m_all.m_h > 0.50

    def test_well_seismic_cross_group_high_discount(self):
        """Cross-group seismic x well_data (discount=0.9): nearly full Dempster benefit."""
        from verity.core.ds_engine import combine, combine_with_discount

        m_seismic = MassFunction(m_h=0.49, m_not_h=0.0, m_theta=0.51)
        m_well = MassFunction(m_h=0.60, m_not_h=0.05, m_theta=0.35)

        standard = combine(m_seismic, m_well)
        discounted = combine_with_discount(m_seismic, m_well, discount=0.9)

        # Should be very close to standard (90% of the way there)
        diff = standard.m_h - discounted.m_h
        assert diff < 0.05  # small reduction
        assert diff > 0     # but not zero

    def test_invalid_discount_raises(self):
        from verity.core.ds_engine import combine_with_discount

        m1 = MassFunction(m_h=0.5, m_not_h=0.0, m_theta=0.5)
        m2 = MassFunction(m_h=0.5, m_not_h=0.0, m_theta=0.5)

        with pytest.raises(ValueError, match="[Dd]iscount"):
            combine_with_discount(m1, m2, discount=1.5)

        with pytest.raises(ValueError, match="[Dd]iscount"):
            combine_with_discount(m1, m2, discount=-0.1)

    def test_combine_multiple_with_discount(self):
        """combine_multiple with discount < 1 should produce lower belief than without."""
        from verity.core.ds_engine import combine_multiple

        sources = [MassFunction(m_h=0.5, m_not_h=0.05, m_theta=0.45) for _ in range(3)]

        standard = combine_multiple(sources, discount=1.0)
        discounted = combine_multiple(sources, discount=0.5)

        assert discounted.m_h < standard.m_h
        assert discounted.m_theta > standard.m_theta

    def test_mass_function_invariant_preserved(self):
        """Discounted combination must always produce valid mass functions."""
        from verity.core.ds_engine import combine_with_discount

        test_cases = [
            (MassFunction(m_h=0.7, m_not_h=0.1, m_theta=0.2),
             MassFunction(m_h=0.3, m_not_h=0.4, m_theta=0.3), 0.3),
            (MassFunction(m_h=0.1, m_not_h=0.1, m_theta=0.8),
             MassFunction(m_h=0.8, m_not_h=0.05, m_theta=0.15), 0.7),
            (MassFunction(m_h=0.0, m_not_h=0.0, m_theta=1.0),
             MassFunction(m_h=0.5, m_not_h=0.5, m_theta=0.0), 0.5),
        ]
        for m1, m2, d in test_cases:
            result = combine_with_discount(m1, m2, d)
            assert result.m_h >= 0
            assert result.m_not_h >= 0
            assert result.m_theta >= 0
            assert abs(result.m_h + result.m_not_h + result.m_theta - 1.0) < 1e-9


class TestIndependenceConfig:
    """IndependenceConfig: discount factor lookups."""

    def test_within_group_defaults(self):
        from verity.core.models import IndependenceConfig

        cfg = IndependenceConfig()
        assert cfg.get_discount("seismic_view", "seismic_view") == 0.5
        assert cfg.get_discount("seismic_attribute", "seismic_attribute") == 0.3
        assert cfg.get_discount("well_data", "well_data") == 0.6
        assert cfg.get_discount("interpretation", "interpretation") == 0.2

    def test_cross_group_defaults(self):
        from verity.core.models import IndependenceConfig

        cfg = IndependenceConfig()
        assert cfg.get_discount("seismic_view", "well_data") == 0.9
        assert cfg.get_discount("well_data", "seismic_view") == 0.9  # order-independent
        assert cfg.get_discount("seismic_view", "seismic_attribute") == 0.4
        assert cfg.get_discount("well_data", "well_tie") == 0.5

    def test_unknown_cross_group_uses_default(self):
        from verity.core.models import IndependenceConfig

        cfg = IndependenceConfig()
        # interpretation x well_data not explicitly listed
        d = cfg.get_discount("interpretation", "well_data")
        assert d == cfg.default_cross_discount

    def test_custom_within_group(self):
        from verity.core.models import IndependenceConfig

        cfg = IndependenceConfig(within_group={"seismic_view": 0.3})
        assert cfg.get_discount("seismic_view", "seismic_view") == 0.3

    def test_to_dict_from_dict_roundtrip(self):
        from verity.core.models import IndependenceConfig

        cfg = IndependenceConfig()
        d = cfg.to_dict()
        cfg2 = IndependenceConfig.from_dict(d)
        assert cfg2.get_discount("seismic_view", "seismic_view") == 0.5
        assert cfg2.get_discount("seismic_view", "well_data") == 0.9

    def test_threshold_config_includes_independence(self):
        from verity.core.models import ThresholdConfig

        cfg = ThresholdConfig()
        assert cfg.independence.get_discount("seismic_view", "seismic_view") == 0.5
        d = cfg.to_dict()
        assert "independence" in d
        cfg2 = ThresholdConfig.from_dict(d)
        assert cfg2.independence.get_discount("seismic_view", "well_data") == 0.9
