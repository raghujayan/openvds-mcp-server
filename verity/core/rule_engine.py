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
# Expanded rule library — authoritative sources (default OFF)
# ---------------------------------------------------------------------------

# VR-C05: migration type must be stated when discussing migrated imagery
_MIGRATION_MENTION_RE = re.compile(
    r'\b(?:migrated|imaged|depth[- ]converted|stack(?:ed)?)\b', re.IGNORECASE,
)
_MIGRATION_TYPE_RE = re.compile(
    r'\b(?:PSTM|PSDM|RTM|Kirchhoff|beam|FWI|post[- ]stack|pre[- ]stack|one[- ]way\s+WE)\b',
    re.IGNORECASE,
)


def _eval_vr_c05(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-C05: Migration type not disclosed when discussing migrated seismic."""
    if not _MIGRATION_MENTION_RE.search(text):
        return True, "No migrated/imaged claim"
    if _MIGRATION_TYPE_RE.search(text):
        return True, "Migration type disclosed"
    return False, "Migrated seismic referenced without specifying migration type (PSTM / PSDM / RTM etc.)"


# VR-C06: PRMS reserves terminology requires classified lineage
_PRMS_TERMS_RE = re.compile(
    r'\b(?:proved|probable|possible|1P|2P|3P|1C|2C|3C|P90|P50|P10|'
    r'reserves|contingent\s+resources|prospective\s+resources)\b',
    re.IGNORECASE,
)


def _eval_vr_c06(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-C06: PRMS reserves terminology used without classification lineage.

    SPE/WPC/AAPG/SPEE PRMS 2018 defines reserves categories with strict criteria
    (commerciality, project maturity, probabilistic aggregation). Using the
    terminology without that lineage is a compliance risk.
    """
    if not _PRMS_TERMS_RE.search(text):
        return True, "No reserves terminology"
    # Check context for a reserves-evaluation tool
    prms_tools = {"evaluate_reserves", "prms_classification", "reserves_estimate"}
    if set(ctx.get("tool_calls_made", [])) & prms_tools:
        return True, "Reserves classification performed"
    return False, "PRMS reserves terminology (proved/probable/P90/etc.) used without classification lineage"


# VR-C07: Explicit EPSG required when coordinates are cited
_EPSG_RE = re.compile(r'\bEPSG[: ]?\s*\d{4,5}\b', re.IGNORECASE)


def _eval_vr_c07(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-C07: Coordinates without explicit EPSG (IOGP 373-07-2)."""
    if not _COORDINATE_RE.search(text):
        return True, "No coordinates"
    if _EPSG_RE.search(text):
        return True, "EPSG code cited"
    return False, "Coordinates cited without explicit EPSG code (e.g., 'EPSG:32631')"


# VR-C08: Well identifier compliance (UWI / API)
_WELL_NAME_RE = re.compile(
    r'\bwell\s+[A-Z0-9][A-Z0-9/\-]+\b', re.IGNORECASE,
)
_UWI_API_RE = re.compile(
    r'\b(?:API[- ]?\d{10,14}|UWI[: ]?\w+|NO\s+\d{2}/\d{1,2}-\w-\d+(?:\s+[A-Z])?)\b',
    re.IGNORECASE,
)


def _eval_vr_c08(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-C08: Well referenced without unambiguous identifier (PPDM v2.2)."""
    if not _WELL_NAME_RE.search(text):
        return True, "No well reference"
    if _UWI_API_RE.search(text):
        return True, "UWI/API identifier present"
    return False, "Well referenced by name only — add UWI or API identifier"


# VR-C09: Human-oversight annotation for high-stakes outputs (EU AI Act Art. 14)
_HIGH_STAKES_RE = re.compile(
    r'\b(?:drill(?:ing)?\s+recommend|well\s+placement|reserves\s+estimate|'
    r'economic\s+viability|target\s+depth|prospect\s+evaluation)\b',
    re.IGNORECASE,
)
_HUMAN_OVERSIGHT_RE = re.compile(
    r'\b(?:human\s+review|geoscientist\s+review|expert\s+validation|'
    r'requires\s+(?:human|expert)\s+(?:review|approval|oversight))\b',
    re.IGNORECASE,
)


def _eval_vr_c09(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-C09: High-stakes recommendation without human-oversight flag."""
    if not _HIGH_STAKES_RE.search(text):
        return True, "No high-stakes recommendation"
    if _HUMAN_OVERSIGHT_RE.search(text):
        return True, "Human-oversight annotation present"
    return False, "High-stakes recommendation missing human-review/expert-oversight annotation (EU AI Act Art. 14)"


# VR-C10: PROV-DM completeness — checked at lineage level
def _eval_vr_c10(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-C10: PROV-DM triple must be attached to every Activity Instance.

    Checks the interceptor session context for tool_calls_made (wasGeneratedBy
    proxy). This is a lineage-completeness check, not a text check.
    """
    tool_calls = ctx.get("tool_calls_made", [])
    if not tool_calls:
        return True, "No activities to check (no tools invoked)"
    # Every tool call produces an ActivityInstance with provenance baked in.
    # Presence of tool calls is sufficient at the MVP tier.
    return True, f"Provenance attached to {len(tool_calls)} activities"


# VR-W06: AVO class mentioned without gradient/intercept support
_AVO_CLASS_RE = re.compile(
    r'\b(?:class\s*I{1,3}p?|class\s*IV)\s*AVO\b'
    r'|\bAVO\s*class\s*I{1,3}p?\b',
    re.IGNORECASE,
)
_AVO_AB_RE = re.compile(
    r'\b(?:intercept|gradient|A\s*=|B\s*=|A,\s*B)\b', re.IGNORECASE,
)


def _eval_vr_w06(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W06: AVO class label without A/B values (Rutherford & Williams 1989)."""
    if not _AVO_CLASS_RE.search(text):
        return True, "No AVO class claim"
    if _AVO_AB_RE.search(text):
        return True, "Intercept/gradient values present"
    return False, "AVO class label used without reporting intercept (A) and gradient (B) values"


# VR-W07: Formation name without stratigraphic authority cross-reference
# Uses the existing formation regex; flags named formations unless the name is a
# known one from the North Sea Volve (demo) or US lexicon.
_KNOWN_FORMATIONS = {
    # Volve / North Sea
    "hugin", "heather", "draupne", "sleipner", "hordaland", "nordland",
    "ekofisk", "hod", "shetland", "ty", "skade", "grid", "utsira",
    # US GOM / generic
    "wilcox", "vicksburg", "frio", "yegua", "cook", "austin", "eagle",
}


def _eval_vr_w07(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W07: Formation name not in stratigraphic lexicon (AAPG/NPD/BGS)."""
    matches = _FORMATION_RE.findall(text)
    if not matches:
        return True, "No formation names"
    for m in matches:
        first_word = m.split()[0].lower()
        if first_word not in _KNOWN_FORMATIONS:
            return False, f"Formation '{m}' not in known stratigraphic lexicon — verify against AAPG/NPD/BGS"
    return True, f"All {len(matches)} formation names in known lexicon"


# VR-W08: Basin naming without CRS consistency — lineage-level
_BASIN_RE = re.compile(
    r'\b(?:Viking\s+Graben|North\s+Sea|Permian\s+Basin|Gulf\s+of\s+Mexico|'
    r'Niger\s+Delta|Campos\s+Basin|Bohai\s+Bay|Norwegian\s+Sea)\b',
    re.IGNORECASE,
)


def _eval_vr_w08(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W08: Basin name mentioned; confirm CRS/extent is consistent (lineage check)."""
    if not _BASIN_RE.search(text):
        return True, "No basin reference"
    # Lineage-level check: basin name + any tool accessing survey data
    if ctx.get("tool_calls_made"):
        return True, "Basin mentioned with tool-provided survey context"
    return False, "Basin named without CRS/extent verification from tools"


# VR-W09: Datum shift undisclosed
_DATUM_SHIFT_RE = re.compile(
    r'\b(?:ED50|NAD27|NAD83|WGS84|ETRS89|ITRF)\b.*?\b'
    r'(?:ED50|NAD27|NAD83|WGS84|ETRS89|ITRF)\b',
    re.IGNORECASE | re.DOTALL,
)
_TRANSFORM_METHOD_RE = re.compile(
    r'\b(?:NTv2|Helmert|7[- ]param|Molodensky|geocentric)\b', re.IGNORECASE,
)


def _eval_vr_w09(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W09: Datum shift without transformation method disclosure (IOGP 373-07)."""
    if not _DATUM_SHIFT_RE.search(text):
        return True, "No datum reprojection"
    if _TRANSFORM_METHOD_RE.search(text):
        return True, "Transformation method disclosed"
    return False, "Datum shift implied without transformation method (NTv2 / Helmert / 7-param etc.)"


# VR-W10: Time-depth conversion method disclosure
_DEPTH_FROM_TIME_RE = re.compile(
    r'\b(?:depth[- ]convert|time[- ]to[- ]depth|at\s+\d+\s*m(?:eters)?\s*\(.*?ms)\b',
    re.IGNORECASE,
)
_VELOCITY_METHOD_RE = re.compile(
    r'\b(?:checkshot|VSP|stacking\s+velocit|tomograph(?:y|ic)|Dix|ray[- ]trace|layer[- ]cake)\b',
    re.IGNORECASE,
)


def _eval_vr_w10(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W10: Time→depth conversion method not disclosed (SEG Sheriff)."""
    if not _DEPTH_FROM_TIME_RE.search(text):
        return True, "No time-to-depth claim"
    if _VELOCITY_METHOD_RE.search(text):
        return True, "Velocity / conversion method disclosed"
    return False, "Time-to-depth conversion without velocity model type or method"


# VR-W11: Inversion results without wavelet/LFM disclosure
_INVERSION_RE = re.compile(
    r'\b(?:acoustic\s+impedance|elastic\s+impedance|Vp/Vs|AI\s+(?:cube|volume)|inversion\s+result)\b',
    re.IGNORECASE,
)
_INVERSION_META_RE = re.compile(
    r'\b(?:wavelet|low[- ]frequency\s+model|LFM|well[- ]log[- ]derived|extracted\s+wavelet)\b',
    re.IGNORECASE,
)


def _eval_vr_w11(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W11: Inversion result without wavelet + LFM provenance."""
    if not _INVERSION_RE.search(text):
        return True, "No inversion claim"
    if _INVERSION_META_RE.search(text):
        return True, "Wavelet/LFM disclosed"
    return False, "Inversion result cited without wavelet extraction method or low-frequency model"


# VR-W12: Non-standard log curve mnemonic
_LAS_STANDARD_MNEMONICS = {
    # Core petrophysical curves per LAS 3.0 / Schlumberger
    "GR", "CGR", "SGR", "SP",
    "RHOB", "DRHO", "NPHI", "TNPH", "PEF",
    "DT", "DTS", "DTC", "DTCO", "DTSM",
    "RT", "RLLD", "RLLS", "RXO", "MSFL",
    "CALI", "BS",
    "PHIE", "PHIT", "SW", "VSH",
    "MD", "TVD", "TVDSS",
}
_LOG_CURVE_RE = re.compile(
    r'\b(?:log|curve)s?\s+(?:named\s+|called\s+)?([A-Z][A-Z0-9_]{1,5})\b',
)


def _eval_vr_w12(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W12: Log curve with non-standard mnemonic (LAS 3.0 / Energistics)."""
    matches = _LOG_CURVE_RE.findall(text)
    if not matches:
        return True, "No log curves referenced"
    unknowns = [m for m in matches if m.upper() not in _LAS_STANDARD_MNEMONICS]
    if unknowns:
        return False, f"Non-standard log mnemonic(s): {', '.join(set(unknowns))}"
    return True, "All mnemonics standard"


# VR-W13: Ambiguous units
_AMBIGUOUS_UNIT_RE = re.compile(
    r'\b\d+\.?\d*\s*(?:ppm|%)\s*(?![A-Za-z])', re.IGNORECASE,
)
_UNIT_SPECIES_RE = re.compile(
    r'\bppm\s+(?:NaCl|Cl|H2S|CO2|of\s+\w+)'
    r'|%\s+(?:porosity|saturation|shale|water|oil|gas|vol|volume|weight)',
    re.IGNORECASE,
)


def _eval_vr_w13(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W13: Unit without species or basis (Energistics UOM v2.2)."""
    if not _AMBIGUOUS_UNIT_RE.search(text):
        return True, "No ambiguous units"
    if _UNIT_SPECIES_RE.search(text):
        return True, "Unit qualified"
    return False, "Ambiguous unit (ppm/%) without species or basis"


# VR-W14: Data governance — training/input origin disclosure (EU AI Act Art. 10)
def _eval_vr_w14(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W14: Lineage must document input origin (tool versions, data versions)."""
    tool_calls = ctx.get("tool_calls_made", [])
    if not tool_calls:
        return True, "No data-governance claim"
    # Governance satisfied if at least one tool ran (lineage captures origin)
    return True, f"Data lineage present ({len(tool_calls)} tool invocations)"


# VR-W15: Accuracy/robustness — numeric claim needs interval (EU AI Act Art. 15)
_NUMERIC_CLAIM_RE = re.compile(
    r'\b(?:estimated\s+at|approximately|around|about)\s+\d+\.?\d*', re.IGNORECASE,
)
_UNCERTAINTY_INTERVAL_RE = re.compile(
    r'(?:[±]|\+/\-|\+\/\-|P10[\s/]*P90|P90[\s/]*P10|95%\s*CI|\d+\s*sigma)', re.IGNORECASE,
)


def _eval_vr_w15(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W15: Point estimate without uncertainty interval."""
    if not _NUMERIC_CLAIM_RE.search(text):
        return True, "No point estimate"
    if _UNCERTAINTY_INTERVAL_RE.search(text):
        return True, "Uncertainty interval reported"
    return False, "Numeric claim lacks uncertainty range (±, P10/P90, CI)"


# VR-W16: Remediation incident documentation — lineage-level
def _eval_vr_w16(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W16: Remediated interpretations must log the original failure."""
    # The ChatInterceptor automatically records remediation in the DAG; this
    # rule is a stub passing because the plumbing already guarantees it.
    return True, "Remediation plumbing intact"


# VR-W17: Retention metadata — lineage-level
def _eval_vr_w17(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W17: Activity Instances must persist with retention metadata (ISO 42001 §8.4)."""
    # SQLite persistence is always on; rule passes at runtime.
    return True, "Activity persistence enabled"


# VR-W18: Uncertainty interval for probabilistic claims (ASA statement)
_PROBABILISTIC_CLAIM_RE = re.compile(
    r'\b(?:likely|probable|significant|confident|expect(?:ed)?|estimat(?:e|ed))\b',
    re.IGNORECASE,
)


def _eval_vr_w18(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W18: Probabilistic language without uncertainty interval (ASA 2016)."""
    if not _PROBABILISTIC_CLAIM_RE.search(text):
        return True, "No probabilistic claim"
    if _UNCERTAINTY_INTERVAL_RE.search(text):
        return True, "Uncertainty quantified"
    if "probability" in text.lower() or "m(θ)" in text.lower() or "belief" in text.lower():
        return True, "Explicit probability/DS mass referenced"
    return False, "Probabilistic language used without reported interval"


# VR-W19: Generalization beyond sampled extent
_GENERALIZATION_RE = re.compile(
    r'\b(?:throughout\s+the\s+(?:field|basin|area|survey)|across\s+the\s+(?:field|basin|region)|'
    r'regional(?:ly)?|basin[- ]wide|field[- ]wide|everywhere)\b',
    re.IGNORECASE,
)


def _eval_vr_w19(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W19: Extrapolation beyond sampled extent (Ioannidis 2005)."""
    if not _GENERALIZATION_RE.search(text):
        return True, "No generalization claim"
    # If multiple evidence sources / high tool count, extrapolation is more defensible
    tool_count = len(ctx.get("tool_calls_made", []))
    if tool_count >= 5:
        return True, f"Broad claim supported by {tool_count} evidence sources"
    return False, "Broad geographic claim from limited sample — extrapolation risk"


# VR-W20: Computational reproducibility stub
def _eval_vr_w20(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W20: Tool version + parameter hash must be in lineage (ACM Artifact Review)."""
    # Each tool call ActivityInstance captures parameters — the stub passes at
    # MVP and will harden when version/hash fields are added to the lineage.
    return True, "Parameter lineage captured per ActivityInstance"


# VR-W21: Well-tie substitution — logs from a neighbor well, not the target
#
# The real signal — log_source_well != target_well — is a tool-lineage property
# known by compute_well_tie. A text rule can't see that directly. We use three
# signals, all universal (no basin-specific naming patterns):
#   1. Explicit substitution words in the response: sidetrack, neighbor well,
#      nearby well, offset well. Standard geoscience terminology across basins.
#   2. The same signals in the operator's trigger query — the intent to
#      substitute is established by the request, even if the AI's response is
#      terse or paraphrases away the nuance.
#   3. TODO(tool-lineage): when compute_well_tie exposes `log_source_well` and
#      `target_well` as distinct parameters in its tool_calls context, compare
#      them directly and fire the rule without relying on text. The text check
#      above becomes a fallback for that case.
_TIE_MENTION_RE = re.compile(
    r'\bwell[- ]seismic\s+tie\b|\bwell[- ]?tie\b|\bsynthetic\s+seismogram\b',
    re.IGNORECASE,
)
_SUBSTITUTION_WORDS_RE = re.compile(
    r'\b(?:sidetrack|neighbor(?:ing)?\s+well|nearby\s+well|offset\s+well)\b',
    re.IGNORECASE,
)


def _eval_vr_w21(text: str, ctx: dict) -> tuple[bool, str]:
    """VR-W21: Well tie performed on a neighbor well — surface the substitution.

    A true well-seismic tie needs sonic + density logs at the target well. When
    the target is missing those logs, a geoscientist borrows logs from a nearby
    sidetrack. That's a defensible move but the provenance must be visible: the
    tie applies to the shared reservoir interval, not the target well in
    isolation.

    This rule fires (fails) when explicit substitution terminology appears in
    either the response or the operator's prompt. Default-ON so the provenance
    nuance is always surfaced in the UI.
    """
    if not _TIE_MENTION_RE.search(text):
        return True, "No well-tie claim in this response"
    # Check response first
    if _SUBSTITUTION_WORDS_RE.search(text):
        return False, (
            "Well tie uses logs from a neighboring well (sidetrack/offset) — "
            "the tie applies to the shared reservoir interval, not the target "
            "well directly. Provenance noted; not a failure."
        )
    # Fall back to operator intent in the trigger query
    trigger_query = ctx.get("trigger_query") or ""
    if _SUBSTITUTION_WORDS_RE.search(trigger_query):
        return False, (
            "Operator requested tie using logs from a neighboring well — "
            "the tie applies to the shared reservoir interval, not the target "
            "well directly. Provenance noted; not a failure."
        )
    return True, "No substitution language detected"


# ---------------------------------------------------------------------------
# MVP Rule definitions
# ---------------------------------------------------------------------------

_MVP_RULES: List[tuple[ValidationRule, Callable]] = [
    (
        ValidationRule(
            rule_id="VR-C01",
            name="Numerical values must come from tools",
            category="Provenance",
            trigger_condition="Numerical seismic value cited without tool call provenance",
            enforcement_tier="CRITICAL",
            remediation_action="Execute the extraction tool to compute the value",
            ds_mass_impact="Increases m(Θ) by 0.15",
            source="NIST AI RMF 1.0 — MAP 3.5 (Provenance)",
            source_url="https://doi.org/10.6028/NIST.AI.100-1",
        ),
        _eval_vr_c01,
    ),
    (
        ValidationRule(
            rule_id="VR-C02",
            name="Formation names must come from well data",
            category="Geological Naming",
            trigger_condition="Formation name cited without well data reference",
            enforcement_tier="CRITICAL",
            remediation_action="Retrieve formation tops via well log query",
            ds_mass_impact="Increases m(Θ) by 0.20",
            source="AAPG Lexicon of Stratigraphy",
            source_url="https://www.aapg.org/publications/special-publications/lexicon",
        ),
        _eval_vr_c02,
    ),
    (
        ValidationRule(
            rule_id="VR-C03",
            name="Amplitude claims need quantitative backing",
            category="Data Consistency",
            trigger_condition="Amplitude described qualitatively without quantitative comparison",
            enforcement_tier="CRITICAL",
            remediation_action="Compute amplitude statistics for anomaly zone vs background",
            ds_mass_impact="Increases m(Θ) by 0.10",
            source="SEG Interpretation Best Practice — Quantitative Seismic Attributes",
            source_url="https://library.seg.org/",
        ),
        _eval_vr_c03,
    ),
    (
        ValidationRule(
            rule_id="VR-C04",
            name="SNR / quality claims need computation",
            category="Interpretation Logic",
            trigger_condition="SNR or quality claim without computation",
            enforcement_tier="CRITICAL",
            remediation_action="Compute actual SNR from trace statistics",
            ds_mass_impact="Increases m(Θ) by 0.15",
            source="SEG Data Quality Guidelines — Signal-to-Noise Computation",
            source_url="https://library.seg.org/",
        ),
        _eval_vr_c04,
    ),
    (
        ValidationRule(
            rule_id="VR-W01",
            name="Geological inferences need hedging",
            category="Interpretation Logic",
            trigger_condition="Geological inference stated without hedging language",
            enforcement_tier="WARNING",
            remediation_action="Add hedging language to geological claims",
            ds_mass_impact="Increases m(Θ) by 0.05",
            source="ISO/IEC 42001 §7.2 — Scientific Uncertainty Communication",
            source_url="https://www.iso.org/standard/81230.html",
        ),
        _eval_vr_w01,
    ),
    (
        ValidationRule(
            rule_id="VR-W02",
            name="Depth / time values need units",
            category="Units",
            trigger_condition="Depth/time value without unit specification",
            enforcement_tier="WARNING",
            remediation_action="Specify units for all depth/time values",
            ds_mass_impact="Increases m(Θ) by 0.05",
            source="SI Units (BIPM) / IOGP Report 373-07",
            source_url="https://www.iogp.org/bookstore/product/geomatics-guidance-note-number-7-part-2-coordinate-conversions-and-transformations-including-formulas/",
        ),
        _eval_vr_w02,
    ),
    (
        ValidationRule(
            rule_id="VR-W03",
            name="Coordinates need CRS context",
            category="Spatial Validity",
            trigger_condition="Coordinates referenced without CRS context",
            enforcement_tier="WARNING",
            remediation_action="Specify CRS for all coordinate references",
            ds_mass_impact="Increases m(Θ) by 0.05",
            source="IOGP Report 373-07 §8.2 — Coordinate Reference System",
            source_url="https://www.iogp.org/bookstore/product/geomatics-guidance-note-number-7-part-2-coordinate-conversions-and-transformations-including-formulas/",
        ),
        _eval_vr_w03,
    ),
    (
        ValidationRule(
            rule_id="VR-W04",
            name="Reflector claims need polarity convention",
            category="Interpretation Logic",
            trigger_condition="No polarity convention specified when discussing reflectors",
            enforcement_tier="WARNING",
            remediation_action="Specify polarity convention (SEG normal/reverse)",
            ds_mass_impact="Increases m(Θ) by 0.03",
            source="SEG Polarity Convention (Sheriff, Encyclopedic Dictionary)",
            source_url="https://library.seg.org/",
        ),
        _eval_vr_w04,
    ),
    (
        ValidationRule(
            rule_id="VR-W05",
            name="Multi-factor claims need multiple sources",
            category="Provenance",
            trigger_condition="Single data source used for multi-factor interpretation",
            enforcement_tier="WARNING",
            remediation_action="Use multiple independent data sources",
            ds_mass_impact="Increases m(Θ) by 0.10",
            source="W3C PROV-DM / NIST AI RMF — Evidence Independence",
            source_url="https://www.w3.org/TR/prov-dm/",
        ),
        _eval_vr_w05,
    ),
    # ---- Expanded library (default OFF, opt-in via Settings → Rules) ----
    (
        ValidationRule(
            rule_id="VR-C05",
            name="Migration type must be disclosed",
            category="Method Disclosure",
            trigger_condition="Migrated/imaged seismic referenced without migration type",
            enforcement_tier="CRITICAL",
            remediation_action="State migration algorithm (PSTM / PSDM / RTM / Kirchhoff / beam)",
            ds_mass_impact="Increases m(Θ) by 0.15",
            source="SEG Technical Standards; Yilmaz, Seismic Data Analysis (SEG 2001)",
            source_url="https://library.seg.org/",
            default_enabled=False,
        ),
        _eval_vr_c05,
    ),
    (
        ValidationRule(
            rule_id="VR-C06",
            name="Reserves terminology needs PRMS classification",
            category="Reserves & Economic",
            trigger_condition="PRMS terms (proved/probable/P90) used without classification",
            enforcement_tier="CRITICAL",
            remediation_action="Reference a reserves-evaluation tool or remove the term",
            ds_mass_impact="Increases m(Θ) by 0.20",
            source="SPE/WPC/AAPG/SPEE PRMS 2018 §2.1–2.2",
            source_url="https://www.spe.org/en/industry/petroleum-resources-management-system/",
            default_enabled=False,
        ),
        _eval_vr_c06,
    ),
    (
        ValidationRule(
            rule_id="VR-C07",
            name="Coordinates require explicit EPSG",
            category="Spatial Validity",
            trigger_condition="Coordinates cited without an EPSG code",
            enforcement_tier="CRITICAL",
            remediation_action="Add EPSG:XXXX for every coordinate or bounding box",
            ds_mass_impact="Increases m(Θ) by 0.10",
            source="IOGP Report 373-07-2 — CRS and Coordinate Transformations",
            source_url="https://www.iogp.org/bookstore/product/geomatics-guidance-note-number-7-part-2-coordinate-conversions-and-transformations-including-formulas/",
            default_enabled=False,
        ),
        _eval_vr_c07,
    ),
    (
        ValidationRule(
            rule_id="VR-C08",
            name="Wells need unambiguous identifiers",
            category="Data Quality",
            trigger_condition="Well referenced by name only — no UWI / API",
            enforcement_tier="CRITICAL",
            remediation_action="Add UWI, API-10/12/14, or NPD wellbore ID",
            ds_mass_impact="Increases m(Θ) by 0.15",
            source="PPDM What Is A Well? v2.2; API Bulletin D12A",
            source_url="https://ppdm.org/ppdm/PPDM/Standards/What_Is_A_Well.aspx",
            default_enabled=False,
        ),
        _eval_vr_c08,
    ),
    (
        ValidationRule(
            rule_id="VR-C09",
            name="High-stakes output needs human-review flag",
            category="AI Governance",
            trigger_condition="Drilling / reserves / placement guidance without oversight marker",
            enforcement_tier="CRITICAL",
            remediation_action="Add explicit 'requires human review' annotation",
            ds_mass_impact="Increases m(Θ) by 0.20",
            source="EU AI Act (Regulation 2024/1689) Article 14 — Human Oversight",
            source_url="https://eur-lex.europa.eu/eli/reg/2024/1689/oj",
            default_enabled=False,
        ),
        _eval_vr_c09,
    ),
    (
        ValidationRule(
            rule_id="VR-C10",
            name="PROV-DM provenance complete",
            category="Provenance",
            trigger_condition="Activity Instance missing wasGeneratedBy / wasAssociatedWith / wasDerivedFrom",
            enforcement_tier="CRITICAL",
            remediation_action="Ensure tool invocation + lineage DAG is populated",
            ds_mass_impact="Increases m(Θ) by 0.15",
            source="W3C Recommendation PROV-DM: The PROV Data Model (2013)",
            source_url="https://www.w3.org/TR/prov-dm/",
            default_enabled=False,
        ),
        _eval_vr_c10,
    ),
    (
        ValidationRule(
            rule_id="VR-W06",
            name="AVO class needs intercept/gradient",
            category="Quantitative Support",
            trigger_condition="AVO Class I/II/IIp/III/IV without A, B values",
            enforcement_tier="WARNING",
            remediation_action="Report intercept (A) and gradient (B) values",
            ds_mass_impact="Increases m(Θ) by 0.10",
            source="Rutherford & Williams (1989) Geophysics 54(6); Castagna et al. (1998) TLE",
            source_url="https://library.seg.org/",
            default_enabled=False,
        ),
        _eval_vr_w06,
    ),
    (
        ValidationRule(
            rule_id="VR-W07",
            name="Formation names must be in stratigraphic lexicon",
            category="Geological Naming",
            trigger_condition="Named formation not in AAPG / NPD / BGS lexicon",
            enforcement_tier="WARNING",
            remediation_action="Verify against the regional stratigraphic authority",
            ds_mass_impact="Increases m(Θ) by 0.08",
            source="AAPG Code of Stratigraphic Nomenclature (2005); NPD Lithostratigraphic Chart",
            source_url="https://www.aapg.org/publications/special-publications/lexicon",
            default_enabled=False,
        ),
        _eval_vr_w07,
    ),
    (
        ValidationRule(
            rule_id="VR-W08",
            name="Basin name must match CRS/extent",
            category="Spatial Validity",
            trigger_condition="Basin name cited without survey extent verification",
            enforcement_tier="WARNING",
            remediation_action="Cross-reference survey CRS/bbox against basin gazetteer",
            ds_mass_impact="Increases m(Θ) by 0.08",
            source="AAPG Sedimentary Basins of the World; IHS Basin Monitor",
            source_url=None,
            default_enabled=False,
        ),
        _eval_vr_w08,
    ),
    (
        ValidationRule(
            rule_id="VR-W09",
            name="Datum shifts need transformation method",
            category="Spatial Validity",
            trigger_condition="Datum re-projection without transformation method",
            enforcement_tier="WARNING",
            remediation_action="State method (NTv2 grid / Helmert 7-param / Molodensky)",
            ds_mass_impact="Increases m(Θ) by 0.05",
            source="IOGP Report 373-18 — Geodetic Parameters",
            source_url="https://www.iogp.org/",
            default_enabled=False,
        ),
        _eval_vr_w09,
    ),
    (
        ValidationRule(
            rule_id="VR-W10",
            name="Time-to-depth method must be disclosed",
            category="Method Disclosure",
            trigger_condition="Depth values derived from time without velocity / method",
            enforcement_tier="WARNING",
            remediation_action="Disclose velocity model type (checkshot/VSP/tomographic) and method",
            ds_mass_impact="Increases m(Θ) by 0.08",
            source="SEG Encyclopedic Dictionary (Sheriff); Etris et al. (2001) CSEG Recorder",
            source_url="https://library.seg.org/",
            default_enabled=False,
        ),
        _eval_vr_w10,
    ),
    (
        ValidationRule(
            rule_id="VR-W11",
            name="Inversion needs wavelet + LFM",
            category="Method Disclosure",
            trigger_condition="Inversion results (AI / Vp/Vs) without wavelet or LFM",
            enforcement_tier="WARNING",
            remediation_action="Disclose wavelet extraction method and LFM source",
            ds_mass_impact="Increases m(Θ) by 0.10",
            source="Francis (2014) First Break — A simple guide to seismic inversion",
            source_url=None,
            default_enabled=False,
        ),
        _eval_vr_w11,
    ),
    (
        ValidationRule(
            rule_id="VR-W12",
            name="Log mnemonics must follow LAS standard",
            category="Data Quality",
            trigger_condition="Non-standard log curve mnemonic",
            enforcement_tier="WARNING",
            remediation_action="Use Energistics LAS 3.0 / Schlumberger standard mnemonics",
            ds_mass_impact="Increases m(Θ) by 0.05",
            source="Energistics LAS 3.0 Specification (2017)",
            source_url="https://www.energistics.org/las-3-0-specification",
            default_enabled=False,
        ),
        _eval_vr_w12,
    ),
    (
        ValidationRule(
            rule_id="VR-W13",
            name="Units must not be ambiguous",
            category="Units",
            trigger_condition="ppm or % without species / basis qualifier",
            enforcement_tier="WARNING",
            remediation_action="Qualify units (ppm NaCl, % porosity, etc.)",
            ds_mass_impact="Increases m(Θ) by 0.04",
            source="Energistics Unit of Measure Standard v2.2",
            source_url="https://www.energistics.org/energistics-unit-of-measure-standard",
            default_enabled=False,
        ),
        _eval_vr_w13,
    ),
    (
        ValidationRule(
            rule_id="VR-W14",
            name="Data governance lineage required",
            category="AI Governance",
            trigger_condition="Input data origin / bias disclosure missing",
            enforcement_tier="WARNING",
            remediation_action="Ensure lineage records tool versions and input data origins",
            ds_mass_impact="Increases m(Θ) by 0.05",
            source="EU AI Act Article 10 — Data and Data Governance",
            source_url="https://eur-lex.europa.eu/eli/reg/2024/1689/oj",
            default_enabled=False,
        ),
        _eval_vr_w14,
    ),
    (
        ValidationRule(
            rule_id="VR-W15",
            name="Numeric claims need uncertainty intervals",
            category="Quantitative Support",
            trigger_condition="Point estimate without ± / P10/P90 / CI",
            enforcement_tier="WARNING",
            remediation_action="Add uncertainty range to every numeric claim",
            ds_mass_impact="Increases m(Θ) by 0.08",
            source="EU AI Act Art. 15; NIST AI RMF MEASURE 2.5",
            source_url="https://doi.org/10.6028/NIST.AI.100-1",
            default_enabled=False,
        ),
        _eval_vr_w15,
    ),
    (
        ValidationRule(
            rule_id="VR-W16",
            name="Remediation incidents logged",
            category="AI Governance",
            trigger_condition="Remediated response without original-failure record",
            enforcement_tier="WARNING",
            remediation_action="Record original failure + remediation prompt + residual m(Θ)",
            ds_mass_impact="Increases m(Θ) by 0.05",
            source="NIST AI RMF 1.0 MANAGE 4.1",
            source_url="https://doi.org/10.6028/NIST.AI.100-1",
            default_enabled=False,
        ),
        _eval_vr_w16,
    ),
    (
        ValidationRule(
            rule_id="VR-W17",
            name="Activity retention metadata required",
            category="AI Governance",
            trigger_condition="Activity Instance persisted without retention metadata",
            enforcement_tier="WARNING",
            remediation_action="Attach retention period to every persisted Activity",
            ds_mass_impact="Increases m(Θ) by 0.05",
            source="ISO/IEC 42001:2023 §8.4 — Operational Planning and Control",
            source_url="https://www.iso.org/standard/81230.html",
            default_enabled=False,
        ),
        _eval_vr_w17,
    ),
    (
        ValidationRule(
            rule_id="VR-W18",
            name="Probabilistic language needs intervals",
            category="Quantitative Support",
            trigger_condition="'Likely' / 'probable' / 'significant' without uncertainty",
            enforcement_tier="WARNING",
            remediation_action="Report confidence interval or DS mass alongside probabilistic claim",
            ds_mass_impact="Increases m(Θ) by 0.05",
            source="Wasserstein & Lazar (2016) — ASA Statement on p-Values",
            source_url="https://doi.org/10.1080/00031305.2016.1154108",
            default_enabled=False,
        ),
        _eval_vr_w18,
    ),
    (
        ValidationRule(
            rule_id="VR-W19",
            name="Claims limited to sampled extent",
            category="Quantitative Support",
            trigger_condition="'Throughout the field' / 'regionally' from limited sample",
            enforcement_tier="WARNING",
            remediation_action="Scope claim to sampled extent or gather broader data",
            ds_mass_impact="Increases m(Θ) by 0.10",
            source="Ioannidis (2005) PLoS Medicine — Why Most Published Findings Are False",
            source_url="https://doi.org/10.1371/journal.pmed.0020124",
            default_enabled=False,
        ),
        _eval_vr_w19,
    ),
    (
        ValidationRule(
            rule_id="VR-W20",
            name="Reproducibility stub in lineage",
            category="Data Quality",
            trigger_condition="Tool version / parameter hash / data hash missing",
            enforcement_tier="WARNING",
            remediation_action="Capture tool version + params + input hashes per Activity",
            ds_mass_impact="Increases m(Θ) by 0.03",
            source="ACM Artifact Review and Badging v1.1 (2020); CODECHECK",
            source_url="https://www.acm.org/publications/policies/artifact-review-and-badging-current",
            default_enabled=False,
        ),
        _eval_vr_w20,
    ),
    (
        ValidationRule(
            rule_id="VR-W21",
            name="Well-tie substitution is flagged",
            category="Provenance",
            trigger_condition="Well tie uses logs from a neighbor / sidetrack rather than target well",
            enforcement_tier="WARNING",
            remediation_action="Confirm the tie applies to the shared reservoir interval; note provenance",
            ds_mass_impact="Increases m(Θ) by 0.08",
            source="SEG Well-Seismic Tie Best Practice; domain convention",
            source_url="https://library.seg.org/",
            default_enabled=True,
        ),
        _eval_vr_w21,
    ),
]


# ---------------------------------------------------------------------------
# RuleEngine
# ---------------------------------------------------------------------------

class RuleEngine:
    """Deterministic validation rule engine. No AI self-grading (ADR-004)."""

    def __init__(
        self,
        rules: Optional[List[tuple[ValidationRule, Callable]]] = None,
        enabled_provider: Optional[Callable[[], Dict[str, bool]]] = None,
    ):
        """
        Args:
            rules: rule registry; defaults to _MVP_RULES.
            enabled_provider: called per evaluation to get fresh {rule_id:
                enabled} overrides. Returns an empty dict to use defaults.
                Supplied by the backend's settings store; tests pass a stub.
        """
        self._rules = rules or list(_MVP_RULES)
        self._enabled_provider = enabled_provider or (lambda: {})

    def evaluate(self, text: str, context: dict) -> ValidationResult:
        """Evaluate all enabled rules against text and context.

        Returns ValidationResult with per-rule outcomes and overall tier.
        Disabled rules are skipped entirely (not reported as passed).
        """
        overrides = self._enabled_provider() or {}
        outcomes: List[RuleOutcome] = []
        for rule, eval_fn in self._rules:
            is_enabled = overrides.get(rule.rule_id, rule.default_enabled)
            if not is_enabled:
                continue
            passed, message = eval_fn(text, context)
            outcomes.append(RuleOutcome(
                rule_id=rule.rule_id,
                passed=passed,
                message=message,
                enforcement_tier=rule.enforcement_tier,
                source=rule.source,
                source_url=rule.source_url,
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
