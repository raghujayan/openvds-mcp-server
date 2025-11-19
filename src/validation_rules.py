#!/usr/bin/env python3
"""
Seismic Interpretation Validation Rules - G&G Domain Knowledge

This module codifies all validation rules from SEISMIC_COP.md to prevent
hallucinations in seismic data interpretation. These rules enforce domain-specific
constraints on what can and cannot be determined from seismic data alone.

Principle: "No Computation = No Claims"

Author: Seismic Cop Validation System
Version: 1.0.0
"""

from typing import Dict, List, Set, Any, Optional, Tuple
import re
from enum import Enum


class RuleCategory(Enum):
    """Rule categories from SEISMIC_COP.md"""
    VISUAL_OBSERVATIONS = 1           # Allowed without tools
    GEOLOGICAL_INTERPRETATIONS = 2    # Blocked without provenance
    QUANTITATIVE_CLAIMS = 3           # Require computation
    DATA_QUALITY = 4                  # Require computation
    SPATIAL_COORDINATES = 5           # Require validation
    COMPARATIVE_STATEMENTS = 6        # Require evidence
    STATISTICAL_CONSISTENCY = 7       # Automatic checks
    UNCERTAINTY_LANGUAGE = 8          # Required for interpretations
    RESERVOIR_CLAIMS = 9              # High scrutiny


class Severity(Enum):
    """Violation severity levels"""
    CRITICAL = "critical"    # Immediate rejection, no bypass
    HIGH = "high"           # Requires correction
    MEDIUM = "medium"       # Warning issued
    LOW = "low"            # Best practice suggestion


# ============================================================================
# RULE CATEGORY 1: VISUAL OBSERVATIONS (ALLOWED)
# ============================================================================

ALLOWED_VISUAL_OBSERVATIONS = {
    'amplitude_characteristics': [
        'amplitude variations', 'high amplitude', 'low amplitude',
        'strong amplitude', 'weak amplitude', 'variable amplitude',
        'amplitude continuity', 'continuous', 'discontinuous', 'chaotic',
        'polarity patterns', 'red-blue couplet', 'phase relationships',
        'lateral amplitude changes', 'amplitude dimming', 'amplitude brightening',
        'reflector terminations', 'onlap', 'downlap', 'truncation', 'toplap'
    ],
    'reflector_geometry': [
        'dip direction', 'relative dip angle', 'gentle dip', 'moderate dip', 'steep dip',
        'reflector continuity', 'lateral extent', 'parallel reflectors',
        'divergent reflectors', 'concordant', 'discordant',
        'clinoform patterns', 'channel-like geometry', 'mounded features'
    ],
    'structural_patterns': [
        'folds', 'anticline', 'syncline', 'apparent fault offset',
        'gentle structural change', 'abrupt structural change',
        'structural closure'
    ],
    'seismic_facies': [
        'chaotic pattern', 'organized pattern', 'transparent zone',
        'high-amplitude zone', 'reflection-free zone',
        'parallel pattern', 'divergent pattern', 'sigmoid pattern', 'oblique pattern'
    ]
}

ALLOWED_VISUAL_LANGUAGE = [
    'appears to show', 'visible', 'observable', 'displays pattern of',
    'consistent with', 'characteristic of'
]


# ============================================================================
# RULE CATEGORY 2: GEOLOGICAL INTERPRETATIONS (BLOCKED WITHOUT PROVENANCE)
# ============================================================================

HARD_BLOCKS = {
    # Formation names & stratigraphy
    'formation_names_without_wells': {
        'severity': Severity.CRITICAL,
        'required_tools': ['well_tie_agent', 'formation_tops_database'],
        'keywords': ['formation', 'group', 'member', ' fm', ' gp'],
        'required_citation': "Based on well tie from [well name]...",
        'message': "Formation names cannot be identified from seismic data alone. Well tie data required."
    },

    # Geological age
    'geological_age_without_data': {
        'severity': Severity.CRITICAL,
        'required_tools': ['biostratigraphy_data', 'well_data'],
        'keywords': ['jurassic', 'cretaceous', 'tertiary', 'paleocene', 'eocene',
                     'oligocene', 'miocene', 'pliocene', ' ma', 'million years'],
        'message': "Geological age cannot be determined from seismic data alone. Biostratigraphy or well data required."
    },

    # Lithology
    'lithology_without_wells': {
        'severity': Severity.CRITICAL,
        'required_tools': ['well_log_data', 'core_data'],
        'keywords': ['sandstone', 'shale', 'limestone', 'dolomite', 'mudstone',
                     'siltstone', 'conglomerate', 'chalk', 'marl'],
        'exceptions': ['impedance contrast suggests', 'may indicate sand-shale'],
        'message': "Lithology cannot be determined from seismic data alone. Well log or core data required."
    },

    # Amplitude values without computation
    'amplitude_values_without_computation': {
        'severity': Severity.CRITICAL,
        'required_tools': ['amplitude_stats_agent'],
        'pattern': r'\b(?:amplitude|amp)\s*(?:is|=|:)\s*[-+]?[0-9]*\.?[0-9]+',
        'message': "Amplitude values must be computed by amplitude_stats_agent. LLM cannot estimate amplitudes."
    },

    # SNR claims without calculation
    'snr_claims_without_calculation': {
        'severity': Severity.CRITICAL,
        'required_tools': ['snr_calculator'],
        'keywords': ['signal-to-noise', 'snr', 's/n ratio', 'signal to noise'],
        'message': "Signal-to-noise ratio must be computed by snr_calculator."
    },

    # Frequency claims without FFT
    'frequency_claims_without_fft': {
        'severity': Severity.CRITICAL,
        'required_tools': ['frequency_spectrum_agent'],
        'keywords': ['dominant frequency', 'frequency content', 'bandwidth', 'hz'],
        'pattern': r'\b\d+\s*hz\b',
        'message': "Frequency values must be computed by frequency_spectrum_agent using FFT."
    },

    # Cross-survey raw amplitude comparison
    'cross_survey_raw_amplitude_comparison': {
        'severity': Severity.CRITICAL,
        'required_tools': ['compare_survey_quality_metrics', 'get_normalized_amplitude_statistics'],
        'keywords': ['higher amplitudes than', 'lower amplitudes than', 'amplitude comparison'],
        'message': "Raw amplitude comparison across surveys is invalid (amplitudes are unitless and arbitrary). Use normalized statistics."
    },

    # Fluid content claims
    'fluid_content_without_analysis': {
        'severity': Severity.CRITICAL,
        'required_tools': ['avo_gradient_analyzer', 'well_data', 'direct_hydrocarbon_indicator_analysis'],
        'keywords': ['oil', 'gas', 'hydrocarbon', 'goc', 'owc', 'gas-oil contact', 'oil-water contact'],
        'exceptions': ['may indicate', 'suggests', 'consistent with', 'could be'],
        'message': "Fluid content cannot be determined from seismic data alone. AVO analysis or well data required."
    }
}


# ============================================================================
# RULE CATEGORY 3: QUANTITATIVE CLAIMS (REQUIRE COMPUTATION)
# ============================================================================

TOOL_REQUIREMENTS = {
    # Amplitude statistics
    'amplitude_value': {
        'required_tools': ['amplitude_stats_agent'],
        'required_units': '(unitless)',
        'citation_format': '[Tool: amplitude_stats_agent, Value: {value} (unitless)]'
    },

    # Frequency content
    'frequency_value': {
        'required_tools': ['frequency_spectrum_agent'],
        'required_units': 'Hz',
        'citation_format': '[Tool: frequency_spectrum_agent, Dominant Frequency: {value} Hz]'
    },

    # Signal quality
    'snr_claim': {
        'required_tools': ['snr_calculator'],
        'required_units': 'dB',
        'citation_format': '[Tool: snr_calculator, SNR: {value} dB]'
    },

    'coherency_value': {
        'required_tools': ['coherency_analyzer'],
        'required_units': '(0-1)',
        'citation_format': '[Tool: coherency_analyzer, Coherency: {value}]'
    },

    'resolution_claim': {
        'required_tools': ['vertical_resolution_calculator', 'velocity_data'],
        'required_units': 'm',
        'citation_format': '[Tool: vertical_resolution_calculator, Resolution: {value} m]',
        'requires_calculation': True
    },

    # Formation names
    'formation_name': {
        'required_tools': ['well_tie_agent', 'formation_tops_database'],
        'citation_format': 'Based on well tie from {well_name}'
    },

    # Thickness/depth
    'thickness_measurement': {
        'required_tools': ['velocity_data', 'time_depth_conversion'],
        'required_units': 'm',
        'requires_calculation': True,
        'calculation_format': 'Thickness = Velocity × Time / 2'
    },

    # Geometric measurements
    'fault_throw': {
        'required_tools': ['geometry_analyzer'],
        'required_units': 'm',
        'requires_calculation': True
    },

    'dip_angle': {
        'required_tools': ['geometry_analyzer'],
        'required_units': 'degrees',
        'requires_calculation': True
    }
}


# ============================================================================
# RULE CATEGORY 4: DATA QUALITY ASSESSMENTS (REQUIRE COMPUTATION)
# ============================================================================

QUALITY_ASSESSMENT_REQUIREMENTS = {
    'processing_quality': {
        'keywords': ['pstm', 'psdm', 'presdm', 'migration', 'processing flow',
                     'noise attenuation', 'deconvolution'],
        'required_tools': ['metadata_extractor'],
        'message': "Processing information must come from metadata, not assumptions."
    },

    'acquisition_parameters': {
        'keywords': ['source type', 'receiver spacing', 'fold', 'offset range',
                     'sampling interval', 'acquisition'],
        'required_tools': ['trace_header_parser', 'metadata_extractor'],
        'message': "Acquisition parameters must be extracted from data headers."
    },

    'quality_adjectives': {
        'keywords': ['excellent data quality', 'good snr', 'high resolution',
                     'well processed', 'clean data', 'poor quality'],
        'required_evidence': True,
        'required_tools': ['snr_calculator', 'frequency_spectrum_agent'],
        'message': "Quality claims must be supported by computed metrics."
    }
}


# ============================================================================
# RULE CATEGORY 8: UNCERTAINTY LANGUAGE REQUIREMENTS
# ============================================================================

REQUIRED_HEDGING_PHRASES = [
    'may indicate', 'suggests', 'consistent with', 'could represent',
    'typical of', 'characteristic of', 'appears to show', 'possibly',
    'potentially', 'might be', 'could be', 'may be'
]

PROHIBITED_PHRASES_WITHOUT_PROVENANCE = [
    r'\bis\b(?! visible| observable| seen)',  # "is" without visual qualifier
    'definitively', 'confirms', 'proves',
    'clearly shows', 'obviously', 'certainly',
    r'\bindicates\b(?! pattern| geometry)'  # "indicates" unless visual
]

GEOLOGICAL_INTERPRETATION_KEYWORDS = [
    'formation', 'age', 'depositional', 'unconformity', 'lithology',
    'environment', 'facies', 'sequence', 'system tract'
]


# ============================================================================
# RULE CATEGORY 7: STATISTICAL CONSISTENCY (AUTOMATIC CHECKS)
# ============================================================================

STATISTICAL_CONSISTENCY_RULES = {
    'min_mean_max': {
        'check': lambda stats: stats['min'] <= stats['mean'] <= stats['max'],
        'required_keys': ['min', 'mean', 'max'],
        'message': 'min ≤ mean ≤ max',
        'severity': Severity.HIGH
    },

    'min_median_max': {
        'check': lambda stats: stats['min'] <= stats['median'] <= stats['max'],
        'required_keys': ['min', 'median', 'max'],
        'message': 'min ≤ median ≤ max',
        'severity': Severity.HIGH
    },

    'percentiles_monotonic': {
        'check': lambda stats: all(
            stats[f'p{p1}'] <= stats[f'p{p2}']
            for p1, p2 in [(10, 25), (25, 50), (50, 75), (75, 90)]
            if f'p{p1}' in stats and f'p{p2}' in stats
        ),
        'required_keys': ['p10', 'p25', 'p50', 'p75', 'p90'],
        'message': 'Percentiles must be monotonically increasing (P10 ≤ P25 ≤ P50 ≤ P75 ≤ P90)',
        'severity': Severity.CRITICAL
    },

    'median_in_iqr': {
        'check': lambda stats: stats['p25'] <= stats['median'] <= stats['p75'],
        'required_keys': ['p25', 'median', 'p75'],
        'message': 'Median must be within interquartile range (P25 ≤ median ≤ P75)',
        'severity': Severity.MEDIUM
    },

    'std_non_negative': {
        'check': lambda stats: stats['std'] >= 0,
        'required_keys': ['std'],
        'message': 'Standard deviation must be non-negative',
        'severity': Severity.CRITICAL
    },

    'rms_vs_mean': {
        'check': lambda stats: stats['rms'] >= abs(stats['mean']),
        'required_keys': ['rms', 'mean'],
        'message': 'RMS must be ≥ |mean|',
        'severity': Severity.MEDIUM
    }
}


# ============================================================================
# RULE CATEGORY 9: UNITS ENFORCEMENT
# ============================================================================

REQUIRED_UNITS = {
    'amplitude': '(unitless)',
    'frequency': 'Hz',
    'time': ['ms', 's'],
    'depth': ['m', 'ft'],
    'velocity': ['m/s', 'ft/s'],
    'sample_interval': 'ms',
    'inline_number': '(line number)',
    'crossline_number': '(line number)',
    'thickness': ['m', 'ft'],
    'snr': 'dB',
    'coherency': '(0-1)',
    'dip': 'degrees',
    'azimuth': 'degrees'
}

# Patterns to detect numerical values without units
NUMERICAL_VALUE_PATTERN = r'(?:is|=|:)\s*([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)'


# ============================================================================
# VALIDATION FUNCTIONS
# ============================================================================

def extract_numerical_claims(text: str) -> List[Dict[str, Any]]:
    """
    Extract all numerical claims from text

    Returns list of dicts with: {value, context, has_units, line_number}
    """
    claims = []
    lines = text.split('\n')

    for i, line in enumerate(lines):
        matches = re.finditer(NUMERICAL_VALUE_PATTERN, line, re.IGNORECASE)
        for match in matches:
            value = match.group(1)
            context = line[max(0, match.start()-30):min(len(line), match.end()+30)]

            # Check if units are present in context
            has_units = any(
                unit in context.lower()
                for unit_list in REQUIRED_UNITS.values()
                for unit in (unit_list if isinstance(unit_list, list) else [unit_list])
            )

            claims.append({
                'value': value,
                'context': context,
                'has_units': has_units,
                'line_number': i + 1
            })

    return claims


def extract_keywords(text: str, keyword_list: List[str]) -> List[Tuple[str, int]]:
    """
    Extract keywords from text with line numbers

    Returns list of tuples: (keyword, line_number)
    """
    findings = []
    lines = text.split('\n')

    for i, line in enumerate(lines):
        line_lower = line.lower()
        for keyword in keyword_list:
            if keyword.lower() in line_lower:
                findings.append((keyword, i + 1))

    return findings


def has_hedging_language(text: str) -> bool:
    """Check if text contains required uncertainty language"""
    text_lower = text.lower()
    return any(phrase.lower() in text_lower for phrase in REQUIRED_HEDGING_PHRASES)


def has_prohibited_language(text: str) -> List[str]:
    """Check for prohibited definitive language without provenance"""
    violations = []
    text_lower = text.lower()

    for pattern in PROHIBITED_PHRASES_WITHOUT_PROVENANCE:
        if re.search(pattern, text_lower):
            violations.append(pattern)

    return violations


def requires_geological_hedging(text: str) -> bool:
    """Check if text contains geological interpretations requiring hedging"""
    return any(
        keyword.lower() in text.lower()
        for keyword in GEOLOGICAL_INTERPRETATION_KEYWORDS
    )


def check_tool_citation(text: str, required_tool: str) -> bool:
    """Check if text cites the required tool output"""
    tool_citation_patterns = [
        rf'\[Tool:\s*{required_tool}',
        rf'{required_tool}\s+output',
        rf'using\s+{required_tool}',
        rf'{required_tool}\s+result'
    ]

    return any(re.search(pattern, text, re.IGNORECASE) for pattern in tool_citation_patterns)


def validate_spatial_coordinates(
    coordinates: Dict[str, int],
    survey_bounds: Dict[str, Tuple[int, int]]
) -> Dict[str, Any]:
    """
    Validate that claimed coordinates are within survey bounds

    This is a wrapper that will call DataIntegrityAgent.verify_coordinates()
    when integrated with the full system.

    Args:
        coordinates: {"inline": 55000, "crossline": 8250, "sample": 6200}
        survey_bounds: {
            "inline_range": (51001, 59001),
            "crossline_range": (8001, 8501),
            "sample_range": (4500, 8500)
        }

    Returns:
        Validation result with verdict and details
    """
    from data_integrity import get_integrity_agent

    agent = get_integrity_agent()
    return agent.verify_coordinates(coordinates, survey_bounds)


def check_statistical_consistency(statistics: Dict[str, float]) -> Dict[str, Any]:
    """
    Validate statistical consistency

    This is a wrapper that will call DataIntegrityAgent.check_statistical_consistency()
    when integrated with the full system.

    Args:
        statistics: Dictionary of statistical values

    Returns:
        Consistency check results
    """
    from data_integrity import get_integrity_agent

    agent = get_integrity_agent()
    return agent.check_statistical_consistency(statistics)


# ============================================================================
# RULE LOOKUP FUNCTIONS
# ============================================================================

def get_rule_for_claim_type(claim_type: str) -> Optional[Dict[str, Any]]:
    """Get validation rule for a specific claim type"""
    return TOOL_REQUIREMENTS.get(claim_type)


def get_hard_block_for_violation(violation_type: str) -> Optional[Dict[str, Any]]:
    """Get hard block rule for a specific violation type"""
    return HARD_BLOCKS.get(violation_type)


def get_all_required_tools_for_text(text: str) -> Set[str]:
    """
    Analyze text and return all tools that would be required to support the claims

    Returns set of required tool names
    """
    required_tools = set()

    # Check hard blocks
    for violation_type, rule in HARD_BLOCKS.items():
        if 'keywords' in rule:
            keywords_found = extract_keywords(text, rule['keywords'])
            if keywords_found:
                required_tools.update(rule['required_tools'])

        if 'pattern' in rule:
            if re.search(rule['pattern'], text, re.IGNORECASE):
                required_tools.update(rule['required_tools'])

    # Check tool requirements
    for claim_type, requirements in TOOL_REQUIREMENTS.items():
        # Simple heuristic - this will be enhanced in seismic_cop.py
        if any(word in text.lower() for word in claim_type.split('_')):
            required_tools.update(requirements['required_tools'])

    return required_tools


# ============================================================================
# RESPONSE TEMPLATE
# ============================================================================

VALIDATION_FAILURE_TEMPLATE = """
⚠️ VALIDATION FAILED - Hallucination Risk Detected

Violations Found:
{violations}

Corrected Approach:
{correction}

Would you like me to:
□ Run the required analysis tools
□ Provide only visual observations
□ Search for additional geological context
"""


def format_validation_failure(
    violations: List[Dict[str, str]],
    correction: str
) -> str:
    """Format validation failure message"""
    violations_text = ""
    for i, violation in enumerate(violations, 1):
        violations_text += f"{i}. [Claim]: \"{violation['claim']}\"\n"
        violations_text += f"   Issue: {violation['issue']}\n"
        violations_text += f"   Required: {violation['required']}\n\n"

    return VALIDATION_FAILURE_TEMPLATE.format(
        violations=violations_text,
        correction=correction
    )


# ============================================================================
# FINAL VALIDATION CHECKLIST
# ============================================================================

VALIDATION_CHECKLIST = {
    'amplitude_values_computed': 'All amplitude values computed by tools? (unitless)',
    'frequency_claims_supported': 'All frequency claims supported by FFT? (Hz)',
    'formation_names_provenance': 'All formation names have well tie provenance?',
    'quality_claims_metrics': 'All quality claims have metric support?',
    'coordinates_in_bounds': 'All coordinates within survey bounds?',
    'statistics_consistent': 'All statistics internally consistent?',
    'geological_hedged': 'Geological interpretations properly hedged?',
    'no_raw_amplitude_comparison': 'No cross-survey raw amplitude comparisons?',
    'numerical_values_units': 'All numerical values have units?',
    'no_lithology_without_wells': 'No lithology claims without well data?'
}


def get_validation_checklist() -> Dict[str, str]:
    """Return the full validation checklist"""
    return VALIDATION_CHECKLIST.copy()
