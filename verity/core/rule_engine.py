"""VERITY rule engine.

Deterministic validation rules evaluated against interpretation text and context.
No AI self-validation (ADR-004) — all rules are pattern matching, threshold checks,
and context verification.

Reference: SDD Section 4.
"""

from __future__ import annotations

import re
from typing import Callable, Dict, List, Optional

from verity.core.models import ValidationRule, RuleOutcome, ValidationResult


# ---------------------------------------------------------------------------
# Rule evaluation functions
# ---------------------------------------------------------------------------
# Each returns (passed: bool, message: str)

# Patterns for detecting numerical seismic values (amplitudes, dB, etc.)
_NUMERICAL_VALUE_RE = re.compile(
    r'\b\d+\.?\d*\s*(?:dB|ms|Hz|m/s|km/s|g/cc|API)?\b'
    r'|'
    r'\bamplitude\s+(?:of|is|=|:)\s*[-+]?\d+\.?\d*',
    re.IGNORECASE,
)

# Patterns for formation names (capitalized multi-word geological names)
_FORMATION_RE = re.compile(
    r'\b[A-Z][a-z]+\s+(?:Formation|Fm|Group|Gp|Member|Mbr|Sand|Sandstone|Limestone|Shale|Marl)\b'
)

# Patterns for qualitative amplitude descriptions
_QUALITATIVE_AMPLITUDE_RE = re.compile(
    r'\b(?:high|low|strong|weak|bright|dim)\s+amplitudes?\b',
    re.IGNORECASE,
)

# Patterns for quantitative amplitude (sigma, dB, percentage comparisons)
_QUANTITATIVE_AMPLITUDE_RE = re.compile(
    r'\b\d+\.?\d*\s*(?:sigma|σ|dB|%)\s+(?:above|below|compared|relative)',
    re.IGNORECASE,
)

# Patterns for SNR/quality claims
_SNR_QUALITY_RE = re.compile(
    r'\b(?:signal[- ]to[- ]noise|SNR|data\s+quality)\b'
    r'|'
    r'\b(?:good|poor|excellent|high|low)\s+(?:quality|SNR|signal)',
    re.IGNORECASE,
)

# SNR computation tools
_SNR_TOOLS = {"compute_snr", "snr_computation", "calculate_snr"}

# Hedging language
_HEDGING_RE = re.compile(
    r'\b(?:likely|possibly|may|might|could|suggests?|indicates?|appears?|'
    r'probable|potential|interpreted\s+as|consistent\s+with|'
    r'approximately|uncertain|ambiguous)\b',
    re.IGNORECASE,
)

# Geological inference markers (statements that assert geological facts)
_GEO_INFERENCE_RE = re.compile(
    r'\b(?:this\s+is\s+a|represents?\s+a|cutting\s+through|extends?\s+across|'
    r'corresponds?\s+to|deposited|eroded|faulted|folded|'
    r'channels?\s+(?:system|complex)|reef|salt\s+dome)\b',
    re.IGNORECASE,
)

# Reflector-related terms
_REFLECTOR_RE = re.compile(
    r'\breflect(?:or|ion|ors|ions)\b',
    re.IGNORECASE,
)

# Numerical depth/time values (bare numbers that look like depth or time)
_BARE_VALUE_RE = re.compile(
    r'\b(?:at|depth|time|from|to|between)\s+\d{3,5}\b',
    re.IGNORECASE,
)

# Coordinate patterns
_COORDINATE_RE = re.compile(
    r'\b\d{5,7}\s*,\s*\d{5,7}\b'
    r'|'
    r'\bcoordinates?\b',
    re.IGNORECASE,
)


def _eval_vr_c01(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-C01: Numerical seismic value cited without tool call provenance."""
    # Detect numerical seismic values: "amplitude ... is 0.53", "amplitude of 0.5", etc.
    has_amplitude_value = bool(re.search(
        r'amplitude\s+[\w\s]{0,30}(?:of|is|=|:)\s*[-+]?\d', text, re.IGNORECASE
    ))
    if not has_amplitude_value:
        return True, "No numerical seismic values cited"

    tool_calls = ctx.get("tool_calls_made", [])
    if tool_calls:
        return True, "Numerical values backed by tool calls"

    return False, "Numerical seismic value cited without tool call provenance"


def _eval_vr_c02(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-C02: Formation name cited without well data reference."""
    if not _FORMATION_RE.search(text):
        return True, "No formation names cited"

    well_refs = ctx.get("well_data_refs", [])
    well_tools = {"get_formation_tops", "extract_log", "well_log_query"}
    tool_calls = set(ctx.get("tool_calls_made", []))

    if well_refs or tool_calls & well_tools:
        return True, "Formation name backed by well data"

    return False, "Formation name cited without well data reference"


def _eval_vr_c03(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-C03: Amplitude described qualitatively without quantitative comparison."""
    if not _QUALITATIVE_AMPLITUDE_RE.search(text):
        return True, "No qualitative amplitude description"

    if _QUANTITATIVE_AMPLITUDE_RE.search(text):
        return True, "Amplitude description includes quantitative comparison"

    # Tools that compute quantitative amplitude measures (contrast ratio, sigma,
    # dB, z-score).  Raw extraction tools (extract_trace_at_well, get_inline,
    # extract_inline_image, etc.) do NOT qualify — they return raw data or
    # images, not statistical comparisons.
    # NOTE: extract_window qualifies because it computes background-compared
    # z-scores and contrast ratios (with compute_background=True by default).
    stat_tools = {
        "extract_window", "compute_global_stats", "detect_outliers",
        "compute_rms_amplitude", "compute_spectral_decomp",
        "compute_instantaneous_attributes",
    }
    tool_calls = set(ctx.get("tool_calls_made", []))
    if tool_calls & stat_tools:
        return True, "Amplitude backed by statistical computation"

    return False, "Amplitude described qualitatively without quantitative comparison"


def _eval_vr_c04(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-C04: SNR or quality claim without computation."""
    if not _SNR_QUALITY_RE.search(text):
        return True, "No SNR or quality claims"

    # Check for computed SNR values in the text (e.g., "SNR is 22 dB")
    has_computed = bool(re.search(r'\b(?:SNR|signal.to.noise)\s+(?:is|=|:)\s*\d', text, re.IGNORECASE))
    tool_calls = set(ctx.get("tool_calls_made", []))

    if has_computed and (tool_calls & _SNR_TOOLS or tool_calls):
        return True, "SNR/quality claim backed by computation"

    if tool_calls & _SNR_TOOLS:
        return True, "SNR computation tool was called"

    return False, "SNR or quality claim without computational basis"


def _eval_vr_w01(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W01: Geological inference without hedging language."""
    if not _GEO_INFERENCE_RE.search(text):
        return True, "No geological inferences detected"

    if _HEDGING_RE.search(text):
        return True, "Geological inference includes hedging language"

    return False, "Geological inference stated without hedging language"


def _eval_vr_w02(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W02: Depth/time value without unit specification."""
    has_bare_value = bool(_BARE_VALUE_RE.search(text))
    if not has_bare_value:
        return True, "No bare depth/time values detected"

    units_present = ctx.get("units_present", None)
    if units_present is True:
        return True, "Units specified"

    # Check text for unit mentions
    if re.search(r'\b(?:ms|TWT|TVDSS|meters?|feet|ft|s(?:ec)?)\b', text, re.IGNORECASE):
        return True, "Units found in text"

    return False, "Depth/time value without unit specification"


def _eval_vr_w03(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W03: Coordinates referenced without CRS context."""
    if not _COORDINATE_RE.search(text):
        return True, "No coordinates referenced"

    crs_specified = ctx.get("crs_specified", False)
    if crs_specified:
        return True, "CRS context specified"

    if re.search(r'\bEPSG\s*:\s*\d+\b', text, re.IGNORECASE):
        return True, "CRS found in text"

    return False, "Coordinates referenced without CRS context"


def _eval_vr_w04(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W04: Reflector discussion without polarity convention."""
    if not _REFLECTOR_RE.search(text):
        return True, "No reflector discussion"

    polarity_specified = ctx.get("polarity_specified", False)
    if polarity_specified:
        return True, "Polarity convention specified"

    if re.search(r'\b(?:SEG|normal|reverse|European|American)\s+polarity\b', text, re.IGNORECASE):
        return True, "Polarity convention found in text"

    return False, "Reflector discussion without polarity convention"


def _eval_vr_w05(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W05: Single data source used for multi-factor interpretation."""
    source_count = ctx.get("source_count", None)
    if source_count is None:
        # Infer from tool calls
        source_count = len(ctx.get("tool_calls_made", []))

    if source_count >= 2:
        return True, f"Multiple sources used ({source_count})"

    return False, "Interpretation based on single data source"


# ---------------------------------------------------------------------------
# MVP Rule definitions
# ---------------------------------------------------------------------------

_MVP_RULES: List[tuple[ValidationRule, Callable]] = [
    (
        ValidationRule(
            rule_id="VR-C01",
            category="Provenance",
            trigger_condition="Numerical seismic value cited without tool call provenance",
            enforcement_tier="CRITICAL",
            remediation_action="Execute the extraction tool to compute the value",
            ds_mass_impact="Increases m(Θ) by 0.15",
        ),
        _eval_vr_c01,
    ),
    (
        ValidationRule(
            rule_id="VR-C02",
            category="Geological Naming",
            trigger_condition="Formation name cited without well data reference",
            enforcement_tier="CRITICAL",
            remediation_action="Retrieve formation tops via well log query",
            ds_mass_impact="Increases m(Θ) by 0.20",
        ),
        _eval_vr_c02,
    ),
    (
        ValidationRule(
            rule_id="VR-C03",
            category="Data Consistency",
            trigger_condition="Amplitude described qualitatively without quantitative comparison",
            enforcement_tier="CRITICAL",
            remediation_action="Compute amplitude statistics for anomaly zone vs background",
            ds_mass_impact="Increases m(Θ) by 0.10",
        ),
        _eval_vr_c03,
    ),
    (
        ValidationRule(
            rule_id="VR-C04",
            category="Interpretation Logic",
            trigger_condition="SNR or quality claim without computation",
            enforcement_tier="CRITICAL",
            remediation_action="Compute actual SNR from trace statistics",
            ds_mass_impact="Increases m(Θ) by 0.15",
        ),
        _eval_vr_c04,
    ),
    (
        ValidationRule(
            rule_id="VR-W01",
            category="Interpretation Logic",
            trigger_condition="Geological inference stated without hedging language",
            enforcement_tier="WARNING",
            remediation_action="Add hedging language to geological claims",
            ds_mass_impact="Increases m(Θ) by 0.05",
        ),
        _eval_vr_w01,
    ),
    (
        ValidationRule(
            rule_id="VR-W02",
            category="Units",
            trigger_condition="Depth/time value without unit specification",
            enforcement_tier="WARNING",
            remediation_action="Specify units for all depth/time values",
            ds_mass_impact="Increases m(Θ) by 0.05",
        ),
        _eval_vr_w02,
    ),
    (
        ValidationRule(
            rule_id="VR-W03",
            category="Spatial Validity",
            trigger_condition="Coordinates referenced without CRS context",
            enforcement_tier="WARNING",
            remediation_action="Specify CRS for all coordinate references",
            ds_mass_impact="Increases m(Θ) by 0.05",
        ),
        _eval_vr_w03,
    ),
    (
        ValidationRule(
            rule_id="VR-W04",
            category="Interpretation Logic",
            trigger_condition="No polarity convention specified when discussing reflectors",
            enforcement_tier="WARNING",
            remediation_action="Specify polarity convention (SEG normal/reverse)",
            ds_mass_impact="Increases m(Θ) by 0.03",
        ),
        _eval_vr_w04,
    ),
    (
        ValidationRule(
            rule_id="VR-W05",
            category="Provenance",
            trigger_condition="Single data source used for multi-factor interpretation",
            enforcement_tier="WARNING",
            remediation_action="Use multiple independent data sources",
            ds_mass_impact="Increases m(Θ) by 0.10",
        ),
        _eval_vr_w05,
    ),
]


# ---------------------------------------------------------------------------
# RuleEngine
# ---------------------------------------------------------------------------

class RuleEngine:
    """Deterministic validation rule engine. No AI self-grading (ADR-004)."""

    def __init__(self, rules: Optional[List[tuple[ValidationRule, Callable]]] = None):
        self._rules = rules or list(_MVP_RULES)

    def evaluate(self, text: str, context: dict) -> ValidationResult:
        """Evaluate all rules against text and context.

        Returns ValidationResult with per-rule outcomes and overall tier.
        """
        outcomes: List[RuleOutcome] = []
        for rule, eval_fn in self._rules:
            passed, message = eval_fn(text, context)
            outcomes.append(RuleOutcome(
                rule_id=rule.rule_id,
                passed=passed,
                message=message,
                enforcement_tier=rule.enforcement_tier,
            ))

        return ValidationResult(
            rules_evaluated=outcomes,
            remediation_attempted=False,
            remediation_succeeded=False,
        )

    def get_rules_by_category(self, category: str) -> List[ValidationRule]:
        return [r for r, _ in self._rules if r.category == category]

    def get_rules_by_tier(self, tier: str) -> List[ValidationRule]:
        return [r for r, _ in self._rules if r.enforcement_tier == tier]
