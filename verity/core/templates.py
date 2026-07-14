"""VERITY activity template registry.

Each operation type has a template defining compute tier, evidence group,
expected inputs/outputs, and which mass function derives its belief.

Reference: SDD Section 3.5, DD-1 (well log additions).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class ActivityTemplate:
    template_id: str
    name: str
    compute_tier: str          # "local", "cloud", "hpc"
    evidence_group: str        # SDD Section 5.8.2
    mass_function_name: Optional[str]  # name in mass_functions.py, None for passthrough
    expected_inputs: List[str]
    expected_outputs: List[str]
    description: str = ""

    def to_dict(self) -> dict:
        return {
            "template_id": self.template_id,
            "name": self.name,
            "compute_tier": self.compute_tier,
            "evidence_group": self.evidence_group,
            "mass_function_name": self.mass_function_name,
            "expected_inputs": self.expected_inputs,
            "expected_outputs": self.expected_outputs,
            "description": self.description,
        }


# ---------------------------------------------------------------------------
# Template Registry
# ---------------------------------------------------------------------------

_TEMPLATES: Dict[str, ActivityTemplate] = {}


def _register(t: ActivityTemplate) -> None:
    _TEMPLATES[t.template_id] = t


# --- Operator intent (DD-2: Operator Query root) ---

_register(ActivityTemplate(
    template_id="operator_query",
    name="Operator Query",
    compute_tier="local",
    evidence_group="external",
    mass_function_name=None,  # passthrough — the "why", not evidence
    expected_inputs=[],
    expected_outputs=["query"],
    description="Operator's natural-language question that triggered this turn's analysis chain.",
))


# --- Seismic templates (SDD Section 3.5) ---

_register(ActivityTemplate(
    template_id="metadata_query",
    name="Survey Metadata Retrieval",
    compute_tier="local",
    evidence_group="seismic_view",
    mass_function_name="metadata_completeness_mass",
    expected_inputs=["survey"],
    expected_outputs=["metadata"],
    description="Retrieve survey bounds, sample interval, channel count from VDS metadata.",
))

_register(ActivityTemplate(
    template_id="seismic_extraction",
    name="Inline/Crossline/Timeslice Extract",
    compute_tier="local",
    evidence_group="seismic_view",
    mass_function_name="seismic_extraction_mass",
    expected_inputs=["survey"],
    expected_outputs=["inline", "crossline", "timeslice"],
    description="Extract a 2D slice from a 3D seismic volume.",
))

_register(ActivityTemplate(
    template_id="amplitude_analysis",
    name="Amplitude Statistics Computation",
    compute_tier="local",
    evidence_group="seismic_attribute",
    mass_function_name="amplitude_analysis_mass",
    expected_inputs=["inline", "crossline", "timeslice"],
    expected_outputs=["statistics"],
    description="Compute amplitude statistics: anomaly zone vs background contrast ratio.",
))

_register(ActivityTemplate(
    template_id="spatial_analysis",
    name="Lateral Continuity / Extent Analysis",
    compute_tier="local",
    evidence_group="seismic_attribute",
    mass_function_name="lateral_continuity_mass",
    expected_inputs=["inline", "crossline"],
    expected_outputs=["statistics"],
    description="Check anomaly persistence across adjacent inlines/crosslines.",
))

_register(ActivityTemplate(
    template_id="coherence_check",
    name="Adjacent Inline Comparison",
    compute_tier="local",
    evidence_group="seismic_attribute",
    mass_function_name="coherence_mass",
    expected_inputs=["inline"],
    expected_outputs=["statistics"],
    description="Compute normalized coherence drop across suspected discontinuity zone.",
))

_register(ActivityTemplate(
    template_id="snr_computation",
    name="Signal-to-Noise Ratio Calculation",
    compute_tier="local",
    evidence_group="seismic_attribute",
    mass_function_name="snr_mass",
    expected_inputs=["inline", "crossline", "timeslice"],
    expected_outputs=["statistics"],
    description="Compute SNR from signal window / noise window ratio.",
))

# --- Phase 4: Advanced Seismic Attributes ---

_register(ActivityTemplate(
    template_id="spectral_decomposition",
    name="Spectral Decomposition Analysis",
    compute_tier="local",
    evidence_group="seismic_attribute",
    mass_function_name="spectral_decomp_mass",
    expected_inputs=["inline", "crossline", "timeslice"],
    expected_outputs=["statistics"],
    description="Short-window DFT at target frequencies: dominant frequency, spectral bandwidth.",
))

_register(ActivityTemplate(
    template_id="rms_amplitude",
    name="RMS Amplitude Computation",
    compute_tier="local",
    evidence_group="seismic_attribute",
    mass_function_name="rms_amplitude_mass",
    expected_inputs=["inline", "crossline", "timeslice"],
    expected_outputs=["statistics"],
    description="Root-mean-square amplitude in time window, anomaly detection.",
))

_register(ActivityTemplate(
    template_id="instantaneous_attributes",
    name="Instantaneous Attributes (Hilbert Transform)",
    compute_tier="local",
    evidence_group="seismic_attribute",
    mass_function_name="instantaneous_attributes_mass",
    expected_inputs=["inline", "crossline", "timeslice"],
    expected_outputs=["statistics"],
    description="Hilbert transform → envelope, phase, frequency attributes.",
))

# --- Well log templates (DD-1) ---

_register(ActivityTemplate(
    template_id="log_extraction",
    name="Well Log Curve Extraction",
    compute_tier="local",
    evidence_group="well_data",
    mass_function_name="log_curve_quality_mass",
    expected_inputs=["well_log"],
    expected_outputs=["well_log"],
    description="Extract and quality-check a well log curve (GR, resistivity, density, etc.).",
))

_register(ActivityTemplate(
    template_id="well_seismic_tie",
    name="Well-Seismic Tie Computation",
    compute_tier="local",
    evidence_group="well_tie",
    mass_function_name="well_seismic_tie_mass",
    expected_inputs=["well_log", "inline"],
    expected_outputs=["statistics"],
    description="Cross-correlate synthetic seismogram from well with actual seismic trace.",
))

_register(ActivityTemplate(
    template_id="horizon_validation",
    name="Horizon Auto-Track Validation",
    compute_tier="local",
    evidence_group="well_tie",  # correlated with the well tie (same well + section)
    mass_function_name="horizon_consistency_mass",
    expected_inputs=["well_log", "inline"],
    expected_outputs=["statistics"],
    description="Auto-track a horizon from a real formation-top seed and validate it against the tie.",
))

_register(ActivityTemplate(
    template_id="formation_pick",
    name="Formation Top Identification",
    compute_tier="local",
    evidence_group="well_data",
    mass_function_name="formation_top_mass",
    expected_inputs=["well_log"],
    expected_outputs=["formation_top"],
    description="Identify formation top from log curve breaks, confirmed by multiple curves.",
))

# --- Interpretation / validation templates (SDD Section 3.5) ---

_register(ActivityTemplate(
    template_id="interpretation",
    name="Geological Interpretation",
    compute_tier="cloud",
    evidence_group="interpretation",
    mass_function_name="interpretation_mass",
    expected_inputs=["statistics", "inline", "crossline", "well_log"],
    expected_outputs=["interpretation"],
    description="LLM-generated geological interpretation from accumulated evidence.",
))

_register(ActivityTemplate(
    template_id="validation",
    name="Rule Engine Evaluation",
    compute_tier="local",
    evidence_group="interpretation",
    mass_function_name=None,  # passthrough — validation doesn't produce its own mass
    expected_inputs=["interpretation"],
    expected_outputs=["validation_result"],
    description="Deterministic rule evaluation on interpretation text. No mass of its own.",
))

_register(ActivityTemplate(
    template_id="remediation",
    name="Auto-Remediation Attempt",
    compute_tier="cloud",
    evidence_group="interpretation",
    mass_function_name="interpretation_mass",  # same as interpretation but with remediation penalty
    expected_inputs=["interpretation", "validation_result"],
    expected_outputs=["interpretation"],
    description="Regenerate interpretation with new constraints after CRITICAL validation failure.",
))

_register(ActivityTemplate(
    template_id="confidence_score",
    name="DS Combination + Final Scoring",
    compute_tier="local",
    evidence_group="interpretation",
    mass_function_name=None,  # combined from parents, not its own mass
    expected_inputs=["interpretation", "statistics"],
    expected_outputs=["confidence_report"],
    description="Dempster-Shafer combination of all evidence sources into final belief score.",
))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_template(template_id: str) -> ActivityTemplate:
    """Get a template by ID. Raises KeyError if not found."""
    return _TEMPLATES[template_id]


def list_templates() -> list[ActivityTemplate]:
    """Return all registered templates."""
    return list(_TEMPLATES.values())
