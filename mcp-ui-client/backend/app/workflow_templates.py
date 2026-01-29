"""
Workflow Templates

Pre-built workflow templates for common seismic analysis tasks.
Each template defines a processing chain that can be applied to VDS data.
"""

from typing import List, Dict, Any, Optional

# Pre-built workflow templates
# Plugin names are based on the actual ScaleOut deployment plugins (Hw* and Hue* prefixed)
WORKFLOW_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "fault_detection",
        "name": "Fault Detection",
        "description": "Detect faults using energy ratio coherence attribute",
        "keywords": ["fault", "faults", "discontinuity", "fracture", "structural"],
        "plugins": [
            {
                "name": "HwEnergyRatioCoherencePlugin",
                "description": "Energy Ratio Coherence - highlights discontinuities"
            }
        ],
        "output_description": "Low coherence values indicate fault locations"
    },
    {
        "id": "amplitude_analysis",
        "name": "Amplitude Analysis",
        "description": "Analyze amplitude characteristics with bandpass filtering and envelope",
        "keywords": ["amplitude", "avo", "bright spot", "dim spot", "hydrocarbon", "dhi"],
        "plugins": [
            {
                "name": "HwBandpassPlugin2",
                "description": "Bandpass filter to isolate frequency range"
            },
            {
                "name": "HwEnvelopePlugin",
                "description": "Envelope (instantaneous amplitude)"
            }
        ],
        "output_description": "Envelope shows amplitude strength variations"
    },
    {
        "id": "spectral_decomposition",
        "name": "Spectral Decomposition",
        "description": "Decompose signal into frequency components for stratigraphic analysis",
        "keywords": ["spectral", "frequency", "thin bed", "tuning", "resolution", "stratigraphic"],
        "plugins": [
            {
                "name": "HwSpectralDecomposition",
                "description": "Spectral decomposition (CWT) at multiple frequencies"
            }
        ],
        "output_description": "Each frequency slice shows different stratigraphic features"
    },
    {
        "id": "structural_enhancement",
        "name": "Structural Enhancement",
        "description": "Enhance structural features using dip/azimuth analysis",
        "keywords": ["structure", "dip", "azimuth", "orientation", "enhance"],
        "plugins": [
            {
                "name": "HwPlaneWaveDestructionPlugin",
                "description": "Plane-Wave Destruction for Dip/Azimuth calculation"
            }
        ],
        "output_description": "Dip and azimuth for structural interpretation"
    },
    {
        "id": "coherence_analysis",
        "name": "Coherence Analysis",
        "description": "Multi-method coherence analysis for fault and discontinuity detection",
        "keywords": ["coherence", "semblance", "fault", "discontinuity"],
        "plugins": [
            {
                "name": "HwSemblanceCoherencePlugin",
                "description": "Semblance-based coherence (Marfurt et al.)"
            }
        ],
        "output_description": "Semblance coherence for detailed fault imaging"
    },
    {
        "id": "agc_normalization",
        "name": "AGC Normalization",
        "description": "Apply Automatic Gain Control for amplitude balancing",
        "keywords": ["agc", "gain", "balance", "normalize", "amplitude"],
        "plugins": [
            {
                "name": "HwTraceAGCPlugin1",
                "description": "Automatic Gain Control"
            }
        ],
        "output_description": "Balanced amplitudes for better visualization"
    },
    {
        "id": "phase_analysis",
        "name": "Phase Analysis",
        "description": "Extract phase attributes for stratigraphic interpretation",
        "keywords": ["phase", "instantaneous", "stratigraphic", "unconformity", "zero crossing"],
        "plugins": [
            {
                "name": "HwCosineOfPhasePlugin",
                "description": "Cosine of instantaneous phase attribute"
            }
        ],
        "output_description": "Phase shows geological boundaries independent of amplitude"
    },
    {
        "id": "frequency_analysis",
        "name": "Frequency Analysis",
        "description": "Analyze dominant frequency for lithology and fluid detection",
        "keywords": ["frequency", "dominant", "attenuation", "gas", "lithology"],
        "plugins": [
            {
                "name": "HwDominantFrequencyPlugin",
                "description": "Dominant frequency attribute"
            }
        ],
        "output_description": "Dominant frequency for lithology and fluid analysis"
    },
    {
        "id": "amplitude_spectrum",
        "name": "Amplitude-Phase Spectrum",
        "description": "Full amplitude and phase spectrum analysis",
        "keywords": ["spectrum", "amplitude", "phase", "frequency"],
        "plugins": [
            {
                "name": "HwAmplitudePhaseSpectrum",
                "description": "Amplitude-Phase Spectrum computation"
            }
        ],
        "output_description": "Complete spectral characterization of the seismic data"
    },
    {
        "id": "envelope",
        "name": "Envelope (Instantaneous Amplitude)",
        "description": "Calculate envelope for amplitude analysis",
        "keywords": ["envelope", "amplitude", "instantaneous", "reflection strength"],
        "plugins": [
            {
                "name": "HwEnvelopePlugin",
                "description": "Envelope (reflection strength)"
            }
        ],
        "output_description": "Envelope highlights amplitude anomalies"
    }
]


def get_workflow_templates() -> List[Dict[str, Any]]:
    """Get all available workflow templates"""
    return WORKFLOW_TEMPLATES


def get_template_by_id(template_id: str) -> Optional[Dict[str, Any]]:
    """
    Get a specific workflow template by ID.

    Args:
        template_id: Template identifier

    Returns:
        Template dict or None if not found
    """
    for template in WORKFLOW_TEMPLATES:
        if template["id"] == template_id:
            return template
    return None


def get_templates_by_keyword(keyword: str) -> List[Dict[str, Any]]:
    """
    Find templates matching a keyword.

    Args:
        keyword: Search keyword

    Returns:
        List of matching templates
    """
    keyword_lower = keyword.lower()
    matches = []

    for template in WORKFLOW_TEMPLATES:
        if any(kw in keyword_lower or keyword_lower in kw for kw in template.get("keywords", [])):
            matches.append(template)
        elif keyword_lower in template["name"].lower():
            matches.append(template)
        elif keyword_lower in template["description"].lower():
            matches.append(template)

    return matches


def get_template_categories() -> Dict[str, List[str]]:
    """
    Get templates grouped by category.

    Returns:
        Dict mapping category to template IDs
    """
    categories = {
        "structural": ["fault_detection", "curvature_analysis", "structural_enhancement"],
        "amplitude": ["amplitude_analysis", "rms_amplitude", "agc_normalization", "sweetness"],
        "spectral": ["spectral_decomposition", "phase_analysis"],
        "discontinuity": ["fault_detection", "similarity"]
    }
    return categories
