"""Tests for VERITY mass function computations.

TDD RED phase — tests define the contract for mass_functions.py.
All expected values from SDD Sections 5.2–5.7 and DD-1 (well log).
Every function takes a ThresholdConfig; tests verify both defaults and custom configs.
"""

import pytest
from verity.core.models import MassFunction, ThresholdConfig, SeismicExtractionThresholds, SNRThresholds


def _assert_valid_mass(m: MassFunction):
    """Helper: assert mass function invariant holds."""
    assert m.m_h >= 0
    assert m.m_not_h >= 0
    assert m.m_theta >= 0
    assert abs(m.m_h + m.m_not_h + m.m_theta - 1.0) < 1e-9


class TestSeismicExtractionMass:
    """SDD Section 5.2: mass from dynamic range and null trace ratio."""

    def test_scenario1_node3(self):
        """SDD 6.1 Node 3: dynamic_range_db=38, null_trace_ratio=0.0 → m(H)≈0.49."""
        from verity.core.mass_functions import seismic_extraction_mass

        m = seismic_extraction_mass(dynamic_range_db=38, null_trace_ratio=0.0)
        # data_quality=1.0, signal_quality=0.7 (25<=38<40), base=1.0*0.7*0.7=0.49
        assert abs(m.m_h - 0.49) < 0.01
        assert abs(m.m_not_h - 0.0) < 0.01
        _assert_valid_mass(m)

    def test_excellent_dynamic_range(self):
        """>=40dB: signal_quality=0.9."""
        from verity.core.mass_functions import seismic_extraction_mass

        m = seismic_extraction_mass(dynamic_range_db=42, null_trace_ratio=0.0)
        # data_quality=1.0, signal_quality=0.9, base=1.0*0.9*0.7=0.63
        assert abs(m.m_h - 0.63) < 0.01
        _assert_valid_mass(m)

    def test_fair_dynamic_range(self):
        """15<=db<25: signal_quality=0.5."""
        from verity.core.mass_functions import seismic_extraction_mass

        m = seismic_extraction_mass(dynamic_range_db=18, null_trace_ratio=0.0)
        # base=1.0*0.5*0.7=0.35
        assert abs(m.m_h - 0.35) < 0.01
        _assert_valid_mass(m)

    def test_poor_dynamic_range(self):
        """<15dB: signal_quality=0.3."""
        from verity.core.mass_functions import seismic_extraction_mass

        m = seismic_extraction_mass(dynamic_range_db=10, null_trace_ratio=0.0)
        # base=1.0*0.3*0.7=0.21
        assert abs(m.m_h - 0.21) < 0.01
        _assert_valid_mass(m)

    def test_high_null_trace_ratio(self):
        """High null traces → low data_quality → increased m(¬H)."""
        from verity.core.mass_functions import seismic_extraction_mass

        m = seismic_extraction_mass(dynamic_range_db=38, null_trace_ratio=0.5)
        # data_quality=0.5, signal_quality=0.7, base=0.5*0.7*0.7=0.245
        # m(¬H) = (1-0.5)*0.3 = 0.15
        assert abs(m.m_h - 0.245) < 0.01
        assert abs(m.m_not_h - 0.15) < 0.01
        _assert_valid_mass(m)

    def test_all_null_traces(self):
        """null_trace_ratio=1.0 → no usable data."""
        from verity.core.mass_functions import seismic_extraction_mass

        m = seismic_extraction_mass(dynamic_range_db=38, null_trace_ratio=1.0)
        assert m.m_h == 0.0
        assert abs(m.m_not_h - 0.3) < 0.01
        _assert_valid_mass(m)

    def test_custom_thresholds(self):
        """DD-2: custom config changes the mass output."""
        from verity.core.mass_functions import seismic_extraction_mass

        # Lower the excellent threshold so 38dB now qualifies as excellent
        cfg = ThresholdConfig(
            seismic_extraction=SeismicExtractionThresholds(
                dynamic_range_excellent_db=35,
                dynamic_range_good_db=20,
                dynamic_range_fair_db=10,
                belief_cap=0.8,
            )
        )
        m = seismic_extraction_mass(dynamic_range_db=38, null_trace_ratio=0.0, config=cfg)
        # signal_quality=0.9 (38>=35), belief_cap=0.8, base=1.0*0.9*0.8=0.72
        assert abs(m.m_h - 0.72) < 0.01
        _assert_valid_mass(m)


class TestAmplitudeAnalysisMass:
    """SDD Section 5.3: mass from contrast ratio (anomaly vs background)."""

    def test_scenario2_node6_strong(self):
        """SDD 6.2 Node 6: contrast_ratio=3.2 → m(H)=0.60."""
        from verity.core.mass_functions import amplitude_analysis_mass

        m = amplitude_analysis_mass(contrast_ratio=3.2)
        assert abs(m.m_h - 0.60) < 0.01
        assert abs(m.m_not_h - 0.05) < 0.01
        _assert_valid_mass(m)

    def test_notable(self):
        """2.0 <= ratio < 3.0."""
        from verity.core.mass_functions import amplitude_analysis_mass

        m = amplitude_analysis_mass(contrast_ratio=2.5)
        assert abs(m.m_h - 0.45) < 0.01
        assert abs(m.m_not_h - 0.10) < 0.01
        _assert_valid_mass(m)

    def test_marginal(self):
        """1.0 <= ratio < 2.0."""
        from verity.core.mass_functions import amplitude_analysis_mass

        m = amplitude_analysis_mass(contrast_ratio=1.5)
        assert abs(m.m_h - 0.30) < 0.01
        # Marginal contrast: modest disbelief (not strong counter-evidence)
        assert abs(m.m_not_h - 0.15) < 0.01
        _assert_valid_mass(m)

    def test_no_anomaly(self):
        """ratio < 1.0: no significant anomaly — neutral observation."""
        from verity.core.mass_functions import amplitude_analysis_mass

        m = amplitude_analysis_mass(contrast_ratio=0.5)
        # Low contrast is neutral (high ignorance), not evidence against.
        assert abs(m.m_h - 0.10) < 0.01
        assert abs(m.m_not_h - 0.10) < 0.01
        _assert_valid_mass(m)


class TestLateralContinuityMass:
    """SDD Section 5.4: mass from lateral continuity across adjacent lines."""

    def test_scenario2_node8_partial(self):
        """SDD 6.2 Node 8: ratio=0.5, correlation=0.45 → m(H)=0.35."""
        from verity.core.mass_functions import lateral_continuity_mass

        m = lateral_continuity_mass(continuity_ratio=0.5, amplitude_correlation=0.45)
        assert abs(m.m_h - 0.35) < 0.01
        assert abs(m.m_not_h - 0.25) < 0.01
        _assert_valid_mass(m)

    def test_strong_continuity(self):
        """ratio>=0.8 and correlation>=0.7."""
        from verity.core.mass_functions import lateral_continuity_mass

        m = lateral_continuity_mass(continuity_ratio=0.9, amplitude_correlation=0.8)
        assert abs(m.m_h - 0.55) < 0.01
        assert abs(m.m_not_h - 0.05) < 0.01
        _assert_valid_mass(m)

    def test_high_ratio_low_correlation(self):
        """ratio>=0.8 but correlation<0.7 → falls to partial tier."""
        from verity.core.mass_functions import lateral_continuity_mass

        m = lateral_continuity_mass(continuity_ratio=0.85, amplitude_correlation=0.4)
        # Fails the strong test (correlation too low), falls to ratio>=0.5
        assert abs(m.m_h - 0.35) < 0.01
        _assert_valid_mass(m)

    def test_poor_continuity(self):
        """ratio<0.5: likely artifact."""
        from verity.core.mass_functions import lateral_continuity_mass

        m = lateral_continuity_mass(continuity_ratio=0.2, amplitude_correlation=0.3)
        assert abs(m.m_h - 0.15) < 0.01
        assert abs(m.m_not_h - 0.45) < 0.01
        _assert_valid_mass(m)


class TestCoherenceMass:
    """SDD Section 5.5: mass from coherence drop across fault zone."""

    def test_scenario1_node7_strong(self):
        """SDD 6.1 Node 7: drop=0.45, traces=8 → m(H)=0.55."""
        from verity.core.mass_functions import coherence_mass

        m = coherence_mass(coherence_drop=0.45, trace_count=8)
        assert abs(m.m_h - 0.55) < 0.01
        assert abs(m.m_not_h - 0.05) < 0.01
        _assert_valid_mass(m)

    def test_strong_drop_few_traces(self):
        """drop>=0.4 but trace_count<5 → moderate tier."""
        from verity.core.mass_functions import coherence_mass

        m = coherence_mass(coherence_drop=0.45, trace_count=3)
        assert abs(m.m_h - 0.40) < 0.01
        _assert_valid_mass(m)

    def test_moderate_drop(self):
        """0.2<=drop<0.4."""
        from verity.core.mass_functions import coherence_mass

        m = coherence_mass(coherence_drop=0.3, trace_count=10)
        assert abs(m.m_h - 0.40) < 0.01
        assert abs(m.m_not_h - 0.15) < 0.01
        _assert_valid_mass(m)

    def test_weak_drop(self):
        """drop<0.2: weak or absent discontinuity."""
        from verity.core.mass_functions import coherence_mass

        m = coherence_mass(coherence_drop=0.1, trace_count=10)
        assert abs(m.m_h - 0.20) < 0.01
        assert abs(m.m_not_h - 0.30) < 0.01
        _assert_valid_mass(m)


class TestSNRMass:
    """SDD Section 5.6: mass from computed signal-to-noise ratio."""

    def test_scenario3_node11_excellent(self):
        """SDD 6.3 Node 11: snr_db=22 → m(H)=0.70."""
        from verity.core.mass_functions import snr_mass

        m = snr_mass(snr_db=22)
        assert abs(m.m_h - 0.70) < 0.01
        assert abs(m.m_not_h - 0.02) < 0.01
        _assert_valid_mass(m)

    def test_scenario3_node12_good(self):
        """SDD 6.3 Node 12: snr_db=18 → m(H)=0.55."""
        from verity.core.mass_functions import snr_mass

        m = snr_mass(snr_db=18)
        assert abs(m.m_h - 0.55) < 0.01
        assert abs(m.m_not_h - 0.05) < 0.01
        _assert_valid_mass(m)

    def test_marginal(self):
        """5<=snr<10."""
        from verity.core.mass_functions import snr_mass

        m = snr_mass(snr_db=7)
        assert abs(m.m_h - 0.35) < 0.01
        assert abs(m.m_not_h - 0.15) < 0.01
        _assert_valid_mass(m)

    def test_poor(self):
        """snr<5."""
        from verity.core.mass_functions import snr_mass

        m = snr_mass(snr_db=3)
        assert abs(m.m_h - 0.15) < 0.01
        assert abs(m.m_not_h - 0.35) < 0.01
        _assert_valid_mass(m)

    def test_custom_thresholds(self):
        """DD-2: custom SNR config."""
        from verity.core.mass_functions import snr_mass

        cfg = ThresholdConfig(snr=SNRThresholds(excellent_db=15, good_db=8, marginal_db=3))
        # 18dB now qualifies as excellent (was good with default 20dB threshold)
        m = snr_mass(snr_db=18, config=cfg)
        assert abs(m.m_h - 0.70) < 0.01
        _assert_valid_mass(m)


class TestInterpretationMass:
    """Validation gate: disbelief-only mass from interpretation validation.

    Interpretation never generates positive belief (m_h=0 always).
    It produces disbelief proportional to validation failure rate.
    """

    def test_perfect_pass_is_passthrough(self):
        """pass_rate=1.0, not remediated → pure passthrough (0, 0, 1)."""
        from verity.core.mass_functions import interpretation_mass

        m = interpretation_mass(validation_pass_rate=1.0, was_remediated=False)
        assert m.m_h == 0.0, "Interpretation never generates positive belief"
        assert m.m_not_h == 0.0, "Perfect pass rate → no disbelief"
        assert abs(m.m_theta - 1.0) < 1e-9
        _assert_valid_mass(m)

    def test_perfect_pass_remediated_has_disbelief_boost(self):
        """pass_rate=1.0, remediated → residual disbelief from remediation."""
        from verity.core.mass_functions import interpretation_mass

        m = interpretation_mass(validation_pass_rate=1.0, was_remediated=True)
        assert m.m_h == 0.0, "Interpretation never generates positive belief"
        assert abs(m.m_not_h - 0.10) < 0.01, "Remediation adds disbelief boost"
        _assert_valid_mass(m)

    def test_half_pass_rate_produces_disbelief(self):
        """pass_rate=0.5 → failure_rate=0.5 → m(¬H)=0.25."""
        from verity.core.mass_functions import interpretation_mass

        m = interpretation_mass(validation_pass_rate=0.5, was_remediated=False)
        assert m.m_h == 0.0
        assert abs(m.m_not_h - 0.25) < 0.01  # 0.5 * max_disbelief(0.5)
        _assert_valid_mass(m)

    def test_zero_pass_rate_max_disbelief(self):
        """pass_rate=0.0 → full failure → m(¬H)=0.50."""
        from verity.core.mass_functions import interpretation_mass

        m = interpretation_mass(validation_pass_rate=0.0, was_remediated=False)
        assert m.m_h == 0.0
        assert abs(m.m_not_h - 0.50) < 0.01  # max_disbelief
        _assert_valid_mass(m)

    def test_disbelief_proportional_to_failure(self):
        """Higher failure rate → more disbelief."""
        from verity.core.mass_functions import interpretation_mass

        m_good = interpretation_mass(validation_pass_rate=0.9, was_remediated=False)
        m_bad = interpretation_mass(validation_pass_rate=0.5, was_remediated=False)
        assert m_bad.m_not_h > m_good.m_not_h


class TestLogCurveQualityMass:
    """DD-1: mass from well log curve quality metrics."""

    def test_high_quality_log(self):
        """Low nulls, wide value range, fine sampling → high belief."""
        from verity.core.mass_functions import log_curve_quality_mass

        m = log_curve_quality_mass(
            null_ratio=0.01,
            value_range=150.0,   # e.g., GR range 0-150 API
            sampling_interval=0.1524,  # 6-inch sampling, standard
        )
        assert m.m_h > 0.5
        assert m.m_not_h < 0.1
        _assert_valid_mass(m)

    def test_high_null_ratio(self):
        """30% nulls → low belief, high ignorance."""
        from verity.core.mass_functions import log_curve_quality_mass

        m = log_curve_quality_mass(
            null_ratio=0.30,
            value_range=150.0,
            sampling_interval=0.1524,
        )
        assert m.m_h < 0.35
        assert m.m_theta > 0.4
        _assert_valid_mass(m)

    def test_zero_value_range(self):
        """Zero value range = constant or dead sensor → high disbelief."""
        from verity.core.mass_functions import log_curve_quality_mass

        m = log_curve_quality_mass(
            null_ratio=0.0,
            value_range=0.0,
            sampling_interval=0.1524,
        )
        assert m.m_not_h > 0.3
        assert m.m_h < 0.2
        _assert_valid_mass(m)

    def test_coarse_sampling(self):
        """Coarse sampling (>1m) reduces quality but doesn't kill it."""
        from verity.core.mass_functions import log_curve_quality_mass

        m_fine = log_curve_quality_mass(null_ratio=0.01, value_range=150.0, sampling_interval=0.1524)
        m_coarse = log_curve_quality_mass(null_ratio=0.01, value_range=150.0, sampling_interval=3.0)
        assert m_coarse.m_h < m_fine.m_h
        _assert_valid_mass(m_coarse)


class TestWellSeismicTieMass:
    """DD-1: mass from well-seismic tie correlation."""

    def test_strong_tie(self):
        """High correlation, small time shift → high belief."""
        from verity.core.mass_functions import well_seismic_tie_mass

        m = well_seismic_tie_mass(correlation_coefficient=0.90, time_shift_ms=2.0)
        assert m.m_h > 0.55
        assert m.m_not_h < 0.1
        _assert_valid_mass(m)

    def test_moderate_tie(self):
        """Moderate correlation."""
        from verity.core.mass_functions import well_seismic_tie_mass

        m = well_seismic_tie_mass(correlation_coefficient=0.70, time_shift_ms=8.0)
        assert 0.30 < m.m_h < 0.55
        _assert_valid_mass(m)

    def test_poor_tie(self):
        """Low correlation, large shift → low belief, meaningful disbelief."""
        from verity.core.mass_functions import well_seismic_tie_mass

        m = well_seismic_tie_mass(correlation_coefficient=0.30, time_shift_ms=25.0)
        assert m.m_h < 0.25
        assert m.m_not_h > 0.25
        _assert_valid_mass(m)

    def test_negative_correlation(self):
        """Negative correlation = polarity mismatch, strong disbelief."""
        from verity.core.mass_functions import well_seismic_tie_mass

        m = well_seismic_tie_mass(correlation_coefficient=-0.3, time_shift_ms=5.0)
        assert m.m_not_h > m.m_h
        _assert_valid_mass(m)

    def test_perfect_tie(self):
        """correlation=1.0, shift=0 → max belief (but still capped)."""
        from verity.core.mass_functions import well_seismic_tie_mass

        m = well_seismic_tie_mass(correlation_coefficient=1.0, time_shift_ms=0.0)
        assert m.m_h > 0.6
        assert m.m_h <= 0.75  # should have a reasonable cap
        _assert_valid_mass(m)


class TestFormationTopMass:
    """DD-1: mass from formation top pick confidence."""

    def test_strong_pick(self):
        """Multiple confirming curves, auto pick."""
        from verity.core.mass_functions import formation_top_mass

        m = formation_top_mass(num_confirming_curves=4, pick_method="auto")
        assert m.m_h > 0.4
        _assert_valid_mass(m)

    def test_single_curve_manual(self):
        """Single curve, manual pick → moderate belief."""
        from verity.core.mass_functions import formation_top_mass

        m = formation_top_mass(num_confirming_curves=1, pick_method="manual")
        assert 0.15 < m.m_h < 0.40
        _assert_valid_mass(m)

    def test_many_confirming_curves(self):
        """Many confirming curves → higher belief."""
        from verity.core.mass_functions import formation_top_mass

        m_few = formation_top_mass(num_confirming_curves=1, pick_method="auto")
        m_many = formation_top_mass(num_confirming_curves=5, pick_method="auto")
        assert m_many.m_h > m_few.m_h
        _assert_valid_mass(m_many)

    def test_zero_confirming_curves(self):
        """No confirming curves → high ignorance."""
        from verity.core.mass_functions import formation_top_mass

        m = formation_top_mass(num_confirming_curves=0, pick_method="manual")
        assert m.m_h < 0.15
        assert m.m_theta > 0.6
        _assert_valid_mass(m)


class TestAllMassFunctionsReturnValidMass:
    """Every mass function must produce a valid MassFunction in all cases."""

    def test_seismic_extraction_boundary_values(self):
        from verity.core.mass_functions import seismic_extraction_mass

        for dr in [0, 5, 15, 25, 40, 60]:
            for ntr in [0.0, 0.5, 1.0]:
                _assert_valid_mass(seismic_extraction_mass(dr, ntr))

    def test_amplitude_analysis_boundary_values(self):
        from verity.core.mass_functions import amplitude_analysis_mass

        for cr in [0.0, 0.5, 1.0, 2.0, 3.0, 5.0]:
            _assert_valid_mass(amplitude_analysis_mass(cr))

    def test_snr_boundary_values(self):
        from verity.core.mass_functions import snr_mass

        for db in [0, 3, 5, 10, 20, 40]:
            _assert_valid_mass(snr_mass(db))

    def test_coherence_boundary_values(self):
        from verity.core.mass_functions import coherence_mass

        for drop in [0.0, 0.1, 0.2, 0.4, 0.6]:
            for tc in [1, 3, 5, 10]:
                _assert_valid_mass(coherence_mass(drop, tc))

    def test_lateral_continuity_boundary_values(self):
        from verity.core.mass_functions import lateral_continuity_mass

        for ratio in [0.0, 0.3, 0.5, 0.8, 1.0]:
            for corr in [0.0, 0.3, 0.7, 1.0]:
                _assert_valid_mass(lateral_continuity_mass(ratio, corr))

    def test_interpretation_boundary_values(self):
        from verity.core.mass_functions import interpretation_mass

        for pr in [0.0, 0.25, 0.5, 0.75, 1.0]:
            for rem in [False, True]:
                _assert_valid_mass(interpretation_mass(pr, rem))

    def test_log_curve_quality_boundary_values(self):
        from verity.core.mass_functions import log_curve_quality_mass

        for nr in [0.0, 0.05, 0.3, 0.8, 1.0]:
            for vr in [0.0, 50.0, 150.0]:
                for si in [0.1, 0.5, 3.0]:
                    _assert_valid_mass(log_curve_quality_mass(nr, vr, si))

    def test_well_seismic_tie_boundary_values(self):
        from verity.core.mass_functions import well_seismic_tie_mass

        for cc in [-0.5, 0.0, 0.3, 0.6, 0.85, 1.0]:
            for ts in [0.0, 5.0, 15.0, 30.0]:
                _assert_valid_mass(well_seismic_tie_mass(cc, ts))

    def test_formation_top_boundary_values(self):
        from verity.core.mass_functions import formation_top_mass

        for nc in [0, 1, 2, 3, 5]:
            for pm in ["auto", "manual"]:
                _assert_valid_mass(formation_top_mass(nc, pm))
