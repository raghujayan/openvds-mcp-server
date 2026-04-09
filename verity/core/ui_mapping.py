"""VERITY Phase 6: UI Humanization mapping logic.

Maps DS engine internals to plain-language UI elements.
Pure functions, no side effects — used by both backend API and frontend tests.

Reference: docs/VERITY_DS_to_UI_Mapping.docx, plan.md Phase 6.
"""

from __future__ import annotations

from typing import Any, Dict, List, Set


# ---------------------------------------------------------------------------
# Template → plain-language name mapping
# ---------------------------------------------------------------------------

TEMPLATE_PLAIN_NAMES: Dict[str, str] = {
    "metadata_query": "Metadata Lookup",
    "seismic_extraction": "Amplitude Extraction",
    "amplitude_analysis": "Amplitude Statistics",
    "spatial_analysis": "Lateral Continuity",
    "coherence_check": "Coherence Check",
    "snr_computation": "Signal-to-Noise Ratio",
    "spectral_decomposition": "Spectral Decomposition",
    "rms_amplitude": "RMS Amplitude",
    "instantaneous_attributes": "Instantaneous Attributes",
    "log_extraction": "Well Log Extraction",
    "well_seismic_tie": "Well-Seismic Tie",
    "formation_pick": "Formation Top Pick",
    "interpretation": "Geological Interpretation",
    "validation": "Quality Check",
    "remediation": "Auto-Correction",
    "confidence_score": "Confidence Score",
}

# Template → category badge
TEMPLATE_CATEGORIES: Dict[str, str] = {
    "metadata_query": "Seismic Data",
    "seismic_extraction": "Seismic Data",
    "amplitude_analysis": "Seismic Data",
    "spatial_analysis": "Seismic Data",
    "coherence_check": "Quality Check",
    "snr_computation": "Quality Check",
    "spectral_decomposition": "Seismic Data",
    "rms_amplitude": "Seismic Data",
    "instantaneous_attributes": "Seismic Data",
    "log_extraction": "Well Data",
    "well_seismic_tie": "Well Data",
    "formation_pick": "Well Data",
    "interpretation": "Interpretation",
    "validation": "Quality Check",
    "remediation": "Quality Check",
    "confidence_score": "Interpretation",
}


def template_plain_name(template_id: str) -> str:
    """Convert template_id to a plain-language display name."""
    if template_id in TEMPLATE_PLAIN_NAMES:
        return TEMPLATE_PLAIN_NAMES[template_id]
    return template_id.replace("_", " ").title()


def template_category(template_id: str) -> str:
    """Convert template_id to a category badge label."""
    return TEMPLATE_CATEGORIES.get(template_id, "Other")


# ---------------------------------------------------------------------------
# Conflict badge
# ---------------------------------------------------------------------------

def conflict_badge(conflict_k: float) -> Dict[str, str]:
    """Map conflict K to a source-agreement badge.

    Thresholds (from VERITY_DS_to_UI_Mapping.docx):
    - K < 0.15  → green  "Sources agree"
    - 0.15 <= K < 0.35 → yellow "Sources partially disagree"
    - K >= 0.35 → red    "Sources conflict"
    """
    if conflict_k >= 0.35:
        return {"level": "red", "label": "Sources conflict"}
    if conflict_k >= 0.15:
        return {"level": "yellow", "label": "Sources partially disagree"}
    return {"level": "green", "label": "Sources agree"}


# ---------------------------------------------------------------------------
# Disbelief indicator
# ---------------------------------------------------------------------------

def disbelief_indicator(m_not_h: float) -> Dict[str, Any]:
    """Map m(not-H) to evidence-against indicator visibility.

    Hidden when m(not-H) <= 0.15, shown otherwise.
    """
    if m_not_h > 0.15:
        return {"visible": True, "label": "Evidence against this exists"}
    return {"visible": False, "label": ""}


# ---------------------------------------------------------------------------
# Recommendations from missing evidence groups
# ---------------------------------------------------------------------------

# Templates injected automatically by the validation pipeline — these are structural,
# not user-initiated tool calls, so they should not influence context-aware filtering.
_STRUCTURAL_TEMPLATES = frozenset({
    "interpretation", "validation", "remediation", "confidence_score",
})

# Evidence groups that contribute actionable evidence (excludes interpretation/external).
# Each has a reason explaining WHY it matters, and a relevance set listing which
# USER-INITIATED template_ids (already in the DAG) make this recommendation relevant.
# If relevance is empty, the recommendation is always relevant when the group is missing.
_ACTIONABLE_GROUPS: Dict[str, Dict[str, Any]] = {
    "seismic_view": {
        "action": "Extract seismic sections",
        "reason": "Direct observation of seismic data provides the foundation for any interpretation",
        "impact": "moderate",
        "expected_boost": 15,
        "relevant_when": set(),  # always relevant
    },
    "seismic_attribute": {
        "action": "Compute seismic attributes (SNR, coherence)",
        "reason": "Quantitative quality metrics verify the data is reliable enough to interpret",
        "impact": "moderate",
        "expected_boost": 12,
        "relevant_when": set(),  # always relevant for any seismic workflow
    },
    "well_data": {
        "action": "Acquire well logs",
        "reason": "Well data provides ground-truth calibration for seismic observations",
        "impact": "high",
        "expected_boost": 24,
        # Only suggest when user already has well-related tools in the DAG
        "relevant_when": {"log_extraction", "formation_pick", "well_seismic_tie"},
    },
    "well_tie": {
        "action": "Perform well-seismic tie",
        "reason": "Ties seismic reflections to known geological boundaries from wells",
        "impact": "high",
        "expected_boost": 20,
        # Only suggest when user already has well data in the DAG
        "relevant_when": {"log_extraction", "formation_pick"},
    },
}


def compute_recommendations(
    present_groups: Set[str],
    present_templates: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    """Compute actionable recommendations from missing evidence groups.

    Args:
        present_groups: Set of evidence_group values present in the DAG.
        present_templates: Set of template_ids present in the DAG (for context-aware
            filtering). Structural templates (interpretation, validation, remediation,
            confidence_score) are stripped — only user-initiated tool templates count.
            If None, all missing groups are recommended.

    Returns:
        List of recommendations sorted by expected_boost descending.
        Each has: action, reason, impact, expected_boost.
    """
    # Strip structural templates so they don't trigger irrelevant recommendations
    user_templates = None
    if present_templates is not None:
        user_templates = present_templates - _STRUCTURAL_TEMPLATES

    recs = []
    for group, rec_template in _ACTIONABLE_GROUPS.items():
        if group in present_groups:
            continue

        # Context filter: only recommend if the workflow context makes it relevant
        relevant_when = rec_template.get("relevant_when", set())
        if relevant_when and user_templates is not None:
            if not relevant_when.intersection(user_templates):
                continue

        recs.append({
            "action": rec_template["action"],
            "reason": rec_template["reason"],
            "impact": rec_template["impact"],
            "expected_boost": rec_template["expected_boost"],
        })
    recs.sort(key=lambda r: r["expected_boost"], reverse=True)
    return recs


# ---------------------------------------------------------------------------
# Validation display
# ---------------------------------------------------------------------------

def validation_display(
    rules: List[Dict[str, Any]],
    remediation_succeeded: bool = True,
) -> Dict[str, Any]:
    """Map validation rule outcomes to plain-language display.

    Args:
        rules: List of rule outcome dicts with rule_id, passed, message, enforcement_tier.
        remediation_succeeded: Whether auto-remediation succeeded (if attempted).

    Returns:
        Dict with status, label, and items (plain-language descriptions of failures).
    """
    failed_rules = [r for r in rules if not r["passed"]]
    has_critical = any(r["enforcement_tier"] == "CRITICAL" for r in failed_rules)

    if not failed_rules:
        return {
            "status": "verified",
            "label": "Verified -- all checks passed",
            "items": [],
        }

    if has_critical and not remediation_succeeded:
        return {
            "status": "failed",
            "label": "Could not verify -- missing data",
            "items": [r["message"] for r in failed_rules],
        }

    # Warnings only (or critical that was remediated)
    warning_count = len(failed_rules)
    return {
        "status": "warning",
        "label": f"{warning_count} items flagged",
        "items": [r["message"] for r in failed_rules],
    }


# ---------------------------------------------------------------------------
# Remediation indicator
# ---------------------------------------------------------------------------

def remediation_indicator(count: int) -> Dict[str, Any]:
    """Map remediation count to self-correction indicator.

    Hidden when count == 0.
    """
    if count == 0:
        return {"visible": False, "label": ""}
    noun = "issue" if count == 1 else "issues"
    return {
        "visible": True,
        "label": f"System caught and corrected {count} {noun}",
    }
