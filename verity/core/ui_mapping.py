"""VERITY Phase 6: UI Humanization mapping logic.

Maps DS engine internals to plain-language UI elements.
Pure functions, no side effects — used by both backend API and frontend tests.

Reference: docs/VERITY_DS_to_UI_Mapping.docx, plan.md Phase 6.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set


# ---------------------------------------------------------------------------
# Template → plain-language name mapping
# ---------------------------------------------------------------------------

TEMPLATE_PLAIN_NAMES: Dict[str, str] = {
    "operator_query": "Operator Query",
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
    "operator_query": "Operator",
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


# Evidence group → plain-language name (for conflict detail strings)
_EVIDENCE_GROUP_PLAIN_NAMES: Dict[str, str] = {
    "seismic_view": "Seismic Data",
    "seismic_attribute": "Seismic Attributes",
    "well_data": "Well Data",
    "well_tie": "Well-Seismic Tie",
    "interpretation": "Interpretation",
    "metadata": "Metadata",
    "external": "Operator",
}


# ---------------------------------------------------------------------------
# Conflict badge
# ---------------------------------------------------------------------------

def conflict_badge(
    conflict_k: float,
    conflict_detail: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Map conflict K to a source-agreement badge.

    Thresholds (from VERITY_DS_to_UI_Mapping.docx):
    - K < 0.15  → green  "Sources agree"
    - 0.15 <= K < 0.35 → yellow "Sources partially disagree"
    - K >= 0.35 → red    "Sources conflict"

    When conflict_detail is provided and K >= 0.15, the badge includes
    a human-readable 'detail' string identifying the conflicting sources.
    """
    detail = None
    if conflict_detail is not None and conflict_k >= 0.15:
        name_a = conflict_detail["node_a"]["name"]
        name_b = conflict_detail["node_b"]["name"]
        group_a = conflict_detail["node_a"]["evidence_group"]
        group_b = conflict_detail["node_b"]["evidence_group"]
        # Use plain-language category names instead of raw evidence_group IDs
        plain_group_a = _EVIDENCE_GROUP_PLAIN_NAMES.get(group_a, group_a.replace("_", " ").title())
        plain_group_b = _EVIDENCE_GROUP_PLAIN_NAMES.get(group_b, group_b.replace("_", " ").title())
        if group_a == group_b:
            detail = f"{name_a} vs {name_b} (both {plain_group_a})"
        else:
            detail = f"{name_a} ({plain_group_a}) vs {name_b} ({plain_group_b})"

    if conflict_k >= 0.35:
        return {"level": "red", "label": "Sources conflict", "detail": detail}
    if conflict_k >= 0.15:
        return {"level": "yellow", "label": "Sources partially disagree", "detail": detail}
    return {"level": "green", "label": "Sources agree", "detail": None}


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
    "operator_query", "interpretation", "validation", "remediation", "confidence_score",
})

# Evidence groups that contribute actionable evidence (excludes interpretation/external).
# Each has a reason explaining WHY it matters, and a relevance set listing which
# USER-INITIATED template_ids (already in the DAG) make this recommendation relevant.
# If relevance is empty, the recommendation is always relevant when the group is missing.
_ACTIONABLE_GROUPS: Dict[str, Dict[str, Any]] = {
    "seismic_view": {
        "action": "Extract seismic sections",
        "reason_template": "No seismic images in this session — interpretation is based on metadata only",
        "reason_with_context": {
            "metadata_query": "Survey metadata was retrieved but no seismic sections were extracted — the interpretation has no direct visual evidence",
        },
        "impact": "moderate",
        "expected_boost": 15,
        "relevant_when": set(),  # always relevant
    },
    "seismic_attribute": {
        "action": "Compute seismic attributes (SNR, coherence)",
        "reason_template": "No quantitative quality checks were run on the seismic data",
        "reason_with_context": {
            "seismic_extraction": "Seismic sections were extracted but no quality metrics (SNR, coherence) were computed — data quality is assumed, not verified",
        },
        "impact": "moderate",
        "expected_boost": 12,
        "relevant_when": set(),  # always relevant for any seismic workflow
    },
    "well_data": {
        "action": "Acquire well logs",
        "reason_template": "No well log data in this session",
        "reason_with_context": {
            "formation_pick": "Formation tops exist from OSDU but no actual log curves were loaded to verify them",
        },
        "impact": "high",
        "expected_boost": 24,
        # Only suggest when well-specific evidence templates are present —
        # seismic_extraction at a well location is still seismic, not well data
        "relevant_when": {"log_extraction", "formation_pick", "well_seismic_tie"},
    },
    "well_tie": {
        "action": "Perform well-seismic tie",
        "reason_template": "No well-seismic tie in this session",
        "reason_with_context": {
            "log_extraction": "Well logs were loaded but not tied to the seismic — the depth-to-time relationship is unverified",
            "formation_pick": "Formation tops are available but not correlated with seismic reflectors — a tie would confirm which reflector corresponds to which formation",
        },
        "impact": "high",
        "expected_boost": 20,
        "relevant_when": {"log_extraction", "formation_pick"},
    },
}

# ---------------------------------------------------------------------------
# Strengthening recommendations — fire when a group IS present but
# overall belief is moderate and additional analysis would help.
# ---------------------------------------------------------------------------

_STRENGTHENING_RECS: List[Dict[str, Any]] = [
    {
        "requires_groups": {"well_tie"},
        "requires_templates": {"well_seismic_tie"},
        "action": "Improve well-seismic tie quality",
        "reason": "Well-seismic tie was performed but correlation may be moderate — try adjusting wavelet frequency, applying bulk time shift, or using a different well with better sonic coverage",
        "impact": "high",
        "expected_boost": 15,
        "max_belief": 0.60,  # only suggest when belief is below this
    },
    {
        "requires_groups": {"seismic_attribute"},
        "requires_templates": {"amplitude_analysis", "snr_computation"},
        "excludes_templates": {"spectral_decomposition", "rms_amplitude", "instantaneous_attributes"},
        "action": "Add seismic attributes (spectral decomp, RMS amplitude, coherence)",
        "reason": "Only basic amplitude statistics and SNR were computed — additional attributes from independent algorithms would provide corroborating evidence",
        "impact": "moderate",
        "expected_boost": 10,
        "max_belief": 0.70,
    },
    {
        "requires_groups": {"well_data"},
        "requires_templates": {"formation_pick"},
        "excludes_templates": {"log_extraction"},
        "action": "Load well log curves (GR, RHOB, NPHI, DT)",
        "reason": "Formation tops were identified but no log curves were loaded — petrophysical analysis requires actual curve data",
        "impact": "moderate",
        "expected_boost": 10,
        "max_belief": 0.70,
    },
    {
        "requires_groups": {"well_data", "seismic_attribute"},
        "requires_templates": set(),
        "action": "Compare with nearby wells for lateral consistency",
        "reason": "Analysis is based on a single well location — comparing with nearby wells would verify lateral extent and reduce spatial uncertainty",
        "impact": "moderate",
        "expected_boost": 12,
        "max_belief": 0.75,
    },
    {
        "requires_groups": {"well_tie", "seismic_attribute"},
        "requires_templates": set(),
        "action": "Compute AVO attributes from near/far offset volumes",
        "reason": "Amplitude-vs-offset analysis provides independent fluid and lithology discrimination — a separate evidence group from standard amplitude statistics",
        "impact": "high",
        "expected_boost": 18,
        "max_belief": 0.80,
    },
]


def compute_recommendations(
    present_groups: Set[str],
    present_templates: Optional[Set[str]] = None,
    current_belief: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Compute actionable recommendations from missing AND present evidence groups.

    Two recommendation sources:
    1. **Missing groups** — evidence groups not yet in the DAG (original behavior).
    2. **Strengthening** — groups that ARE present but overall belief is still
       moderate, and additional analysis tools would help.

    Args:
        present_groups: Set of evidence_group values present in the DAG.
        present_templates: Set of template_ids present in the DAG (for context-aware
            filtering). Structural templates (interpretation, validation, remediation,
            confidence_score) are stripped — only user-initiated tool templates count.
            If None, all missing groups are recommended.
        current_belief: Current combined belief (0.0-1.0). When provided, enables
            strengthening recommendations for groups already present but weak.

    Returns:
        List of recommendations sorted by expected_boost descending.
        Each has: action, reason, impact, expected_boost.
    """
    # Strip structural templates so they don't trigger irrelevant recommendations
    user_templates = None
    if present_templates is not None:
        user_templates = present_templates - _STRUCTURAL_TEMPLATES

    recs = []

    # --- Missing group recommendations ---
    for group, rec_template in _ACTIONABLE_GROUPS.items():
        if group in present_groups:
            continue

        # Context filter: only recommend if the workflow context makes it relevant
        relevant_when = rec_template.get("relevant_when", set())
        if relevant_when and user_templates is not None:
            if not relevant_when.intersection(user_templates):
                continue

        # Pick the most specific reason based on what templates are in the DAG
        reason = rec_template["reason_template"]
        context_reasons = rec_template.get("reason_with_context", {})
        if user_templates:
            for tmpl, ctx_reason in context_reasons.items():
                if tmpl in user_templates:
                    reason = ctx_reason
                    break

        recs.append({
            "action": rec_template["action"],
            "reason": reason,
            "impact": rec_template["impact"],
            "expected_boost": rec_template["expected_boost"],
        })

    # --- Strengthening recommendations (group present but belief is moderate) ---
    if current_belief is not None:
        for srec in _STRENGTHENING_RECS:
            # Only fire when belief is below the threshold
            if current_belief >= srec["max_belief"]:
                continue

            # All required groups must be present
            if not srec["requires_groups"].issubset(present_groups):
                continue

            # Required templates check (if specified)
            req_templates = srec.get("requires_templates", set())
            if req_templates and user_templates is not None:
                if not req_templates.issubset(user_templates):
                    continue

            # Excluded templates check — skip if these are already done
            excl_templates = srec.get("excludes_templates", set())
            if excl_templates and user_templates is not None:
                if excl_templates.intersection(user_templates):
                    continue

            recs.append({
                "action": srec["action"],
                "reason": srec["reason"],
                "impact": srec["impact"],
                "expected_boost": srec["expected_boost"],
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
