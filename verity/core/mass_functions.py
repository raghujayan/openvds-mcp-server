"""VERITY mass function computations from real data.

Every mass function maps measured properties to Dempster-Shafer mass values.
All thresholds read from ThresholdConfig (SDD defaults, operator-configurable).

Reference: SDD Sections 5.2–5.7, DD-1 (well log), DD-2 (configurable thresholds).
"""

from __future__ import annotations

from typing import Optional

from verity.core.models import MassFunction, ThresholdConfig


_DEFAULT_CONFIG = ThresholdConfig()


# ---------------------------------------------------------------------------
# Seismic Mass Functions (SDD Sections 5.2–5.6)
# ---------------------------------------------------------------------------

def seismic_extraction_mass(
    dynamic_range_db: float,
    null_trace_ratio: float,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """SDD Section 5.2: mass from extraction data quality."""
    cfg = (config or _DEFAULT_CONFIG).seismic_extraction

    data_quality = 1.0 - null_trace_ratio

    if dynamic_range_db >= cfg.dynamic_range_excellent_db:
        signal_quality = 0.9
    elif dynamic_range_db >= cfg.dynamic_range_good_db:
        signal_quality = 0.7
    elif dynamic_range_db >= cfg.dynamic_range_fair_db:
        signal_quality = 0.5
    else:
        signal_quality = 0.3

    m_h = data_quality * signal_quality * cfg.belief_cap
    m_not_h = (1.0 - data_quality) * 0.3
    m_theta = 1.0 - m_h - m_not_h
    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=m_theta)


def amplitude_analysis_mass(
    contrast_ratio: float,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """SDD Section 5.3: mass from anomaly vs background contrast."""
    cfg = (config or _DEFAULT_CONFIG).amplitude_analysis

    if contrast_ratio >= cfg.sigma_strong:
        m_h, m_not_h = 0.60, 0.05
    elif contrast_ratio >= cfg.sigma_notable:
        m_h, m_not_h = 0.45, 0.10
    elif contrast_ratio >= cfg.sigma_marginal:
        m_h, m_not_h = 0.30, 0.15
    else:
        # Below marginal: low contrast is a neutral observation ("no anomaly"),
        # not evidence against. High ignorance, modest belief, low disbelief.
        m_h, m_not_h = 0.10, 0.10

    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=1.0 - m_h - m_not_h)


def lateral_continuity_mass(
    continuity_ratio: float,
    amplitude_correlation: float,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """SDD Section 5.4: mass from lateral continuity across adjacent lines."""
    cfg = (config or _DEFAULT_CONFIG).lateral_continuity

    if (continuity_ratio >= cfg.ratio_strong
            and amplitude_correlation >= cfg.correlation_strong):
        m_h, m_not_h = 0.55, 0.05
    elif continuity_ratio >= 0.5:
        m_h, m_not_h = 0.35, 0.25
    else:
        m_h, m_not_h = 0.15, 0.45

    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=1.0 - m_h - m_not_h)


def coherence_mass(
    coherence_drop: float,
    trace_count: int,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """SDD Section 5.5: mass from coherence drop across fault zone."""
    cfg = (config or _DEFAULT_CONFIG).coherence

    if coherence_drop >= cfg.drop_strong and trace_count >= cfg.trace_count_min:
        m_h, m_not_h = 0.55, 0.05
    elif coherence_drop >= cfg.drop_moderate:
        m_h, m_not_h = 0.40, 0.15
    else:
        m_h, m_not_h = 0.20, 0.30

    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=1.0 - m_h - m_not_h)


def spectral_decomp_mass(
    bandwidth_hz: float,
    dominant_freq_hz: float,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """Phase 4A: mass from spectral decomposition bandwidth quality."""
    cfg = (config or _DEFAULT_CONFIG).spectral_decomp

    if bandwidth_hz >= cfg.bandwidth_excellent_hz:
        m_h, m_not_h = 0.60, 0.05
    elif bandwidth_hz >= cfg.bandwidth_good_hz:
        m_h, m_not_h = 0.45, 0.10
    elif bandwidth_hz >= cfg.bandwidth_fair_hz:
        m_h, m_not_h = 0.30, 0.20
    else:
        m_h, m_not_h = 0.15, 0.35

    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=1.0 - m_h - m_not_h)


def rms_amplitude_mass(
    rms_dynamic_range_db: float,
    anomalous_trace_ratio: float,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """Phase 4B: mass from RMS amplitude dynamic range and anomaly detection."""
    cfg = (config or _DEFAULT_CONFIG).rms_amplitude

    if rms_dynamic_range_db >= cfg.dynamic_range_strong_db:
        range_quality = 0.85
        range_against = 0.05
    elif rms_dynamic_range_db >= cfg.dynamic_range_moderate_db:
        range_quality = 0.60
        range_against = 0.15
    else:
        range_quality = 0.30
        range_against = 0.30

    # Anomalous traces boost belief (they indicate real amplitude variation)
    if anomalous_trace_ratio >= cfg.anomaly_ratio_significant:
        anomaly_boost = 1.0
    else:
        anomaly_boost = 0.7

    m_h = range_quality * anomaly_boost * cfg.belief_cap
    m_h = min(m_h, cfg.belief_cap)
    m_not_h = range_against * (1.0 - anomaly_boost * 0.5)
    m_not_h = min(m_not_h, 1.0 - m_h)
    m_theta = 1.0 - m_h - m_not_h
    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=m_theta)


def instantaneous_attributes_mass(
    phase_stability: float,
    frequency_bandwidth_hz: float,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """Phase 4C: mass from instantaneous attribute quality."""
    cfg = (config or _DEFAULT_CONFIG).instantaneous

    if phase_stability >= cfg.phase_stability_strong:
        m_h, m_not_h = 0.55, 0.05
    elif phase_stability >= cfg.phase_stability_moderate:
        m_h, m_not_h = 0.35, 0.15
    else:
        m_h, m_not_h = 0.15, 0.35

    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=1.0 - m_h - m_not_h)


def snr_mass(
    snr_db: float,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """SDD Section 5.6: mass from computed signal-to-noise ratio."""
    cfg = (config or _DEFAULT_CONFIG).snr

    if snr_db >= cfg.excellent_db:
        m_h, m_not_h = 0.70, 0.02
    elif snr_db >= cfg.good_db:
        m_h, m_not_h = 0.55, 0.05
    elif snr_db >= cfg.marginal_db:
        m_h, m_not_h = 0.35, 0.15
    else:
        m_h, m_not_h = 0.15, 0.35

    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=1.0 - m_h - m_not_h)


# ---------------------------------------------------------------------------
# Interpretation Mass Function (SDD Section 5.7)
# ---------------------------------------------------------------------------

def interpretation_mass(
    validation_pass_rate: float,
    was_remediated: bool,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """Validation gate mass function.

    Interpretation is a gatekeeper, not an evidence source. It NEVER
    generates positive belief (m_h=0 always). It only generates disbelief
    when validation rules fail — proportional to the failure severity.

    - All rules pass: passthrough (0, 0, 1.0) — evidence flows unchanged
    - Some rules fail: disbelief (0, proportional, rest) — penalizes hallucination
    - Remediated: additional disbelief boost (residual uncertainty)
    """
    cfg = (config or _DEFAULT_CONFIG).interpretation

    failure_rate = 1.0 - validation_pass_rate
    m_not_h = failure_rate * cfg.max_disbelief

    if was_remediated:
        m_not_h = min(m_not_h + cfg.remediation_disbelief_boost, 0.60)

    m_h = 0.0
    m_theta = 1.0 - m_not_h
    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=m_theta)


# ---------------------------------------------------------------------------
# Well Log Mass Functions (DD-1)
# ---------------------------------------------------------------------------

def log_curve_quality_mass(
    null_ratio: float,
    value_range: float,
    sampling_interval: float,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """DD-1: mass from well log curve quality metrics.

    null_ratio: fraction of null/NaN values in the curve (0.0 = perfect)
    value_range: max - min of the curve values (0.0 = dead sensor)
    sampling_interval: distance between samples in meters (0.1524 = 6-inch standard)
    """
    cfg = (config or _DEFAULT_CONFIG).well_log

    # Data completeness factor — penalize more aggressively above acceptable threshold
    completeness = 1.0 - null_ratio
    if null_ratio > cfg.null_ratio_acceptable:
        # Above acceptable null ratio: additional penalty scales with how far over
        excess = null_ratio - cfg.null_ratio_acceptable
        completeness *= max(0.0, 1.0 - excess * 2.0)

    # Value range factor: dead sensor (range=0) is useless
    if value_range <= 0:
        range_quality = 0.0
    elif value_range < 10:
        range_quality = 0.4  # suspiciously narrow
    else:
        range_quality = 0.9  # normal log range

    # Sampling quality: standard is 0.1524m (6 inches)
    if sampling_interval <= 0.2:
        sample_quality = 1.0
    elif sampling_interval <= 0.5:
        sample_quality = 0.8
    elif sampling_interval <= 1.0:
        sample_quality = 0.6
    else:
        sample_quality = 0.4  # coarse sampling

    quality = completeness * range_quality * sample_quality
    m_h = quality * 0.7  # cap at 0.7, same philosophy as seismic

    # Disbelief: penalize missing data AND dead/narrow sensors independently
    null_penalty = (1.0 - completeness) * 0.4
    range_penalty = (1.0 - range_quality) * 0.35
    m_not_h = min(null_penalty + range_penalty, 1.0 - m_h)
    m_theta = 1.0 - m_h - m_not_h
    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=m_theta)


def well_seismic_tie_mass(
    correlation_coefficient: float,
    time_shift_ms: float,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """DD-1: mass from well-seismic tie quality.

    correlation_coefficient: cross-correlation between synthetic and real seismic (-1 to 1)
    time_shift_ms: optimal time shift to align well and seismic (lower = better)
    """
    cfg = (config or _DEFAULT_CONFIG).well_log

    # Correlation factor
    if correlation_coefficient >= cfg.correlation_strong:
        corr_quality = 0.9
        corr_against = 0.02
    elif correlation_coefficient >= cfg.correlation_moderate:
        corr_quality = 0.6
        corr_against = 0.10
    elif correlation_coefficient >= 0.3:
        corr_quality = 0.3
        corr_against = 0.25
    elif correlation_coefficient >= 0.0:
        corr_quality = 0.15
        corr_against = 0.35
    else:
        # Negative correlation: polarity mismatch or bad tie
        corr_quality = 0.05
        corr_against = 0.50

    # Time shift penalty: large shifts suggest misalignment
    if time_shift_ms <= 5.0:
        shift_factor = 1.0
    elif time_shift_ms <= 15.0:
        shift_factor = 0.8
    else:
        shift_factor = 0.6

    m_h = corr_quality * shift_factor * 0.7  # cap at 0.7
    m_not_h = corr_against * (2.0 - shift_factor)  # worse shift amplifies disbelief
    # Clamp
    m_not_h = min(m_not_h, 1.0 - m_h)
    m_theta = 1.0 - m_h - m_not_h
    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=m_theta)


def formation_top_mass(
    num_confirming_curves: int,
    pick_method: str,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """DD-1: mass from formation top pick confidence.

    num_confirming_curves: number of log curves that confirm the pick (e.g., GR + resistivity + density)
    pick_method: "auto" (algorithm-derived) or "manual" (interpreter-picked)
    """
    cfg = (config or _DEFAULT_CONFIG).well_log

    # Curve confirmation factor
    if num_confirming_curves >= cfg.confirming_curves_strong:
        curve_quality = 0.8
        curve_against = 0.03
    elif num_confirming_curves >= cfg.confirming_curves_moderate:
        curve_quality = 0.6
        curve_against = 0.10
    elif num_confirming_curves >= 1:
        curve_quality = 0.35
        curve_against = 0.10
    else:
        # No confirming curves: picks exist (e.g., from OSDU) but haven't
        # been cross-referenced with log curves in this session. This is
        # high ignorance (we haven't checked), not disbelief (picks are wrong).
        curve_quality = 0.15
        curve_against = 0.05

    # Method factor: auto picks are repeatable, manual picks have interpreter bias
    method_factor = 0.9 if pick_method == "auto" else 0.75

    m_h = curve_quality * method_factor * 0.65  # cap at 0.65
    m_not_h = curve_against
    m_theta = 1.0 - m_h - m_not_h
    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=m_theta)


def horizon_consistency_mass(
    residual_ms: float,
    coverage: float,
    config: Optional[ThresholdConfig] = None,
) -> MassFunction:
    """Phase B: mass from auto-tracked horizon consistency with the well tie.

    An auto-tracked horizon, seeded from a real formation-top TWT, is evidence for the
    interpretation only if it actually lands on the tie at the well and tracks coherently
    across the section.

    residual_ms: |tracked horizon TWT at the well − seed/tie TWT|. Small = consistent.
    coverage: fraction of the section successfully tracked (0..1). Auto-track quality;
        low coverage means we tracked little, so we are more ignorant (higher m_theta).
    """
    cfg = (config or _DEFAULT_CONFIG).horizon

    abs_residual = abs(residual_ms)
    if abs_residual <= cfg.residual_tight_ms:
        res_quality, res_against = 0.9, 0.02
    elif abs_residual <= cfg.residual_loose_ms:
        res_quality, res_against = 0.5, 0.15
    else:
        # Horizon sits far from the tie: the pick is inconsistent with the tie → disbelief.
        res_quality, res_against = 0.10, 0.45

    # Coverage scales belief; sparse tracking adds ignorance, not disbelief.
    if coverage >= cfg.coverage_good:
        coverage_factor = 1.0
    elif coverage >= cfg.coverage_fair:
        coverage_factor = 0.75
    else:
        coverage_factor = 0.5

    m_h = res_quality * coverage_factor * cfg.belief_cap
    m_not_h = min(res_against, 1.0 - m_h)
    m_theta = 1.0 - m_h - m_not_h
    return MassFunction(m_h=m_h, m_not_h=m_not_h, m_theta=m_theta)
