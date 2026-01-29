"""
ScaleOut Plugin Catalog

Maps plugins to categories and use cases for intelligent workflow suggestions.
"""

from typing import List, Dict, Any, Optional

# Plugin categorization and use cases
PLUGIN_CATALOG: Dict[str, Dict[str, Any]] = {
    # ==========================================================================
    # Seismic Attributes - Structural
    # ==========================================================================
    "VDSFilterPlugin:EnergyRatioCoherence": {
        "category": "attributes",
        "subcategory": "coherence",
        "use_cases": ["fault detection", "discontinuity", "fracture analysis"],
        "keywords": ["coherence", "fault", "discontinuity", "edge"]
    },
    "VDSFilterPlugin:SemblanceCoherence": {
        "category": "attributes",
        "subcategory": "coherence",
        "use_cases": ["fault detection", "discontinuity"],
        "keywords": ["semblance", "coherence", "fault"]
    },
    "VDSFilterPlugin:Variance": {
        "category": "attributes",
        "subcategory": "edge",
        "use_cases": ["fault detection", "channel detection", "edge enhancement"],
        "keywords": ["variance", "edge", "fault", "channel"]
    },
    "VDSFilterPlugin:Similarity": {
        "category": "attributes",
        "subcategory": "coherence",
        "use_cases": ["discontinuity detection", "stratigraphic analysis"],
        "keywords": ["similarity", "coherence", "trace correlation"]
    },

    # Curvature attributes
    "VDSFilterPlugin:MostPositiveCurvature": {
        "category": "attributes",
        "subcategory": "curvature",
        "use_cases": ["anticline detection", "fold analysis", "fracture prediction"],
        "keywords": ["curvature", "anticline", "ridge", "fold"]
    },
    "VDSFilterPlugin:MostNegativeCurvature": {
        "category": "attributes",
        "subcategory": "curvature",
        "use_cases": ["syncline detection", "fold analysis", "fracture prediction"],
        "keywords": ["curvature", "syncline", "valley", "fold"]
    },
    "VDSFilterPlugin:GaussianCurvature": {
        "category": "attributes",
        "subcategory": "curvature",
        "use_cases": ["dome/basin detection", "structural analysis"],
        "keywords": ["gaussian", "curvature", "dome", "basin"]
    },
    "VDSFilterPlugin:MeanCurvature": {
        "category": "attributes",
        "subcategory": "curvature",
        "use_cases": ["structural mapping", "surface characterization"],
        "keywords": ["mean", "curvature", "structure"]
    },
    "VDSFilterPlugin:DipCurvature": {
        "category": "attributes",
        "subcategory": "curvature",
        "use_cases": ["dip analysis", "structural mapping"],
        "keywords": ["dip", "curvature", "slope"]
    },
    "VDSFilterPlugin:StrikeCurvature": {
        "category": "attributes",
        "subcategory": "curvature",
        "use_cases": ["strike analysis", "structural mapping"],
        "keywords": ["strike", "curvature", "azimuth"]
    },

    # Dip/Azimuth
    "VDSFilterPlugin:DipAzimuth": {
        "category": "attributes",
        "subcategory": "orientation",
        "use_cases": ["structural mapping", "dip analysis", "azimuth analysis"],
        "keywords": ["dip", "azimuth", "orientation", "structure"]
    },
    "VDSFilterPlugin:ApparentDip": {
        "category": "attributes",
        "subcategory": "orientation",
        "use_cases": ["dip analysis", "well correlation"],
        "keywords": ["apparent dip", "inline dip", "crossline dip"]
    },

    # ==========================================================================
    # Seismic Attributes - Amplitude
    # ==========================================================================
    "VDSFilterPlugin:Envelope": {
        "category": "attributes",
        "subcategory": "amplitude",
        "use_cases": ["bright spot detection", "amplitude analysis", "hydrocarbon indicator"],
        "keywords": ["envelope", "amplitude", "instantaneous", "bright spot"]
    },
    "VDSFilterPlugin:RMSAmplitude": {
        "category": "attributes",
        "subcategory": "amplitude",
        "use_cases": ["reservoir characterization", "amplitude mapping", "porosity estimation"],
        "keywords": ["rms", "amplitude", "reservoir", "porosity"]
    },
    "VDSFilterPlugin:ReflectionStrength": {
        "category": "attributes",
        "subcategory": "amplitude",
        "use_cases": ["lithology change", "amplitude anomaly"],
        "keywords": ["reflection", "strength", "amplitude"]
    },

    # ==========================================================================
    # Seismic Attributes - Phase/Frequency
    # ==========================================================================
    "VDSFilterPlugin:InstantaneousPhase": {
        "category": "attributes",
        "subcategory": "phase",
        "use_cases": ["stratigraphic interpretation", "unconformity detection", "correlation"],
        "keywords": ["phase", "instantaneous", "stratigraphic", "unconformity"]
    },
    "VDSFilterPlugin:InstantaneousFrequency": {
        "category": "attributes",
        "subcategory": "frequency",
        "use_cases": ["thin bed detection", "attenuation analysis", "gas effect"],
        "keywords": ["frequency", "instantaneous", "thin bed", "attenuation"]
    },
    "VDSFilterPlugin:DominantFrequency": {
        "category": "attributes",
        "subcategory": "frequency",
        "use_cases": ["frequency analysis", "resolution analysis"],
        "keywords": ["dominant", "frequency", "resolution"]
    },
    "VDSFilterPlugin:SpectralDecomposition": {
        "category": "spectral",
        "subcategory": "decomposition",
        "use_cases": ["thin bed analysis", "stratigraphic interpretation", "tuning analysis"],
        "keywords": ["spectral", "decomposition", "frequency", "thin bed", "tuning"]
    },
    "VDSFilterPlugin:AmplitudePhaseSpectrum": {
        "category": "spectral",
        "subcategory": "spectrum",
        "use_cases": ["frequency content analysis", "wavelet analysis"],
        "keywords": ["amplitude", "phase", "spectrum", "frequency"]
    },

    # ==========================================================================
    # Filters
    # ==========================================================================
    "VDSFilterPlugin:BandpassFilter": {
        "category": "filters",
        "subcategory": "frequency",
        "use_cases": ["noise reduction", "frequency isolation", "resolution enhancement"],
        "keywords": ["bandpass", "filter", "frequency", "noise"]
    },
    "VDSFilterPlugin:AGC": {
        "category": "filters",
        "subcategory": "gain",
        "use_cases": ["amplitude balancing", "visualization", "deep event enhancement"],
        "keywords": ["agc", "gain", "automatic", "balance"]
    },
    "VDSFilterPlugin:StructureOrientedFilter": {
        "category": "filters",
        "subcategory": "noise",
        "use_cases": ["noise reduction", "structural enhancement", "dip filtering"],
        "keywords": ["structure", "oriented", "filter", "noise", "dip"]
    },
    "VDSFilterPlugin:MedianFilter": {
        "category": "filters",
        "subcategory": "noise",
        "use_cases": ["spike removal", "noise reduction"],
        "keywords": ["median", "filter", "spike", "noise"]
    },
    "VDSFilterPlugin:GaussianFilter": {
        "category": "filters",
        "subcategory": "smoothing",
        "use_cases": ["smoothing", "noise reduction"],
        "keywords": ["gaussian", "smooth", "filter"]
    },

    # ==========================================================================
    # Data Sources
    # ==========================================================================
    "VDSRemotePlugin": {
        "category": "data_source",
        "subcategory": "input",
        "use_cases": ["connect remote VDS", "cloud data access"],
        "keywords": ["remote", "vds", "input", "cloud", "azure", "s3"]
    },
    "VDSImportPlugin": {
        "category": "data_source",
        "subcategory": "import",
        "use_cases": ["import SEG-Y", "data conversion"],
        "keywords": ["import", "segy", "seg-y", "convert"]
    },

    # ==========================================================================
    # Shape Operations
    # ==========================================================================
    "TriangleSurfaceShapePlugin": {
        "category": "shapes",
        "subcategory": "surface",
        "use_cases": ["horizon interpretation", "surface modeling"],
        "keywords": ["surface", "triangle", "horizon", "mesh"]
    },
    "PolylineSetShapePlugin": {
        "category": "shapes",
        "subcategory": "polyline",
        "use_cases": ["fault interpretation", "boundary definition"],
        "keywords": ["polyline", "fault", "boundary", "line"]
    },
    "PointSetShapePlugin": {
        "category": "shapes",
        "subcategory": "point",
        "use_cases": ["well tops", "point data"],
        "keywords": ["point", "well", "marker"]
    },
}


class PluginCatalog:
    """Plugin catalog for categorization and use case mapping"""

    def __init__(self):
        self._catalog = PLUGIN_CATALOG

    def get_category(self, internal_name: str) -> Optional[str]:
        """Get category for a plugin"""
        if internal_name in self._catalog:
            return self._catalog[internal_name].get("category")
        return None

    def get_subcategory(self, internal_name: str) -> Optional[str]:
        """Get subcategory for a plugin"""
        if internal_name in self._catalog:
            return self._catalog[internal_name].get("subcategory")
        return None

    def get_use_cases(self, internal_name: str) -> List[str]:
        """Get use cases for a plugin"""
        if internal_name in self._catalog:
            return self._catalog[internal_name].get("use_cases", [])
        return []

    def get_keywords(self, internal_name: str) -> List[str]:
        """Get keywords for a plugin"""
        if internal_name in self._catalog:
            return self._catalog[internal_name].get("keywords", [])
        return []

    def find_plugins_by_use_case(self, use_case: str) -> List[str]:
        """Find plugins matching a use case"""
        use_case_lower = use_case.lower()
        matches = []

        for name, info in self._catalog.items():
            for uc in info.get("use_cases", []):
                if use_case_lower in uc.lower() or uc.lower() in use_case_lower:
                    matches.append(name)
                    break

        return matches

    def find_plugins_by_keyword(self, keyword: str) -> List[str]:
        """Find plugins matching a keyword"""
        keyword_lower = keyword.lower()
        matches = []

        for name, info in self._catalog.items():
            keywords = info.get("keywords", [])
            if any(keyword_lower in kw.lower() or kw.lower() in keyword_lower for kw in keywords):
                matches.append(name)

        return matches

    def get_plugins_by_category(self, category: str) -> List[str]:
        """Get all plugins in a category"""
        return [
            name for name, info in self._catalog.items()
            if info.get("category") == category
        ]


# Singleton instance
_plugin_catalog: Optional[PluginCatalog] = None


def get_plugin_catalog() -> PluginCatalog:
    """Get or create the plugin catalog singleton"""
    global _plugin_catalog
    if _plugin_catalog is None:
        _plugin_catalog = PluginCatalog()
    return _plugin_catalog


def suggest_plugins_for_goal(goal: str) -> Dict[str, Any]:
    """
    Suggest plugins based on an analysis goal.

    Args:
        goal: User's analysis goal (e.g., "fault detection", "amplitude analysis")

    Returns:
        Dict with suggested plugins, chain, and explanation
    """
    goal_lower = goal.lower()
    catalog = get_plugin_catalog()

    # Goal to plugin mapping
    goal_mappings = {
        "fault": {
            "plugins": [
                "VDSFilterPlugin:EnergyRatioCoherence",
                "VDSFilterPlugin:Variance",
                "VDSFilterPlugin:Similarity"
            ],
            "chain": [
                {"name": "VDSFilterPlugin:EnergyRatioCoherence", "input_name": "VDS"},
            ],
            "explanation": "Coherence and variance attributes highlight discontinuities like faults. Low coherence/high variance indicate fault locations.",
            "recommendations": [
                "Use coherence for regional fault mapping",
                "Use variance for detailed edge detection",
                "Combine with curvature for fracture prediction"
            ]
        },
        "amplitude": {
            "plugins": [
                "VDSFilterPlugin:Envelope",
                "VDSFilterPlugin:RMSAmplitude",
                "VDSFilterPlugin:BandpassFilter",
                "VDSFilterPlugin:AGC"
            ],
            "chain": [
                {"name": "VDSFilterPlugin:BandpassFilter", "input_name": "VDS", "properties": {"lowCut": 10, "highCut": 80}},
                {"name": "VDSFilterPlugin:Envelope", "input_name": "VDS"}
            ],
            "explanation": "Bandpass filter isolates the frequency range of interest, envelope extracts amplitude strength. Together they highlight amplitude anomalies.",
            "recommendations": [
                "Use RMS amplitude for reservoir characterization",
                "Apply AGC for display purposes only",
                "Check multiple frequency bands for thin bed effects"
            ]
        },
        "bright spot": {
            "plugins": [
                "VDSFilterPlugin:Envelope",
                "VDSFilterPlugin:InstantaneousFrequency"
            ],
            "chain": [
                {"name": "VDSFilterPlugin:Envelope", "input_name": "VDS"},
            ],
            "explanation": "Bright spots show as high amplitude anomalies in the envelope. Low frequency may indicate gas effects.",
            "recommendations": [
                "Verify with AVO analysis",
                "Check for flat spots below",
                "Compare with regional amplitude trends"
            ]
        },
        "spectral": {
            "plugins": [
                "VDSFilterPlugin:SpectralDecomposition"
            ],
            "chain": [
                {"name": "VDSFilterPlugin:SpectralDecomposition", "input_name": "VDS", "properties": {"frequencies": [15, 25, 35, 45, 55]}}
            ],
            "explanation": "Spectral decomposition separates the signal into frequency components, revealing thin beds and stratigraphic features at tuning frequencies.",
            "recommendations": [
                "Choose frequencies based on tuning thickness",
                "RGB blend low/mid/high frequencies for visualization",
                "Higher frequencies show thinner beds"
            ]
        },
        "structure": {
            "plugins": [
                "VDSFilterPlugin:DipAzimuth",
                "VDSFilterPlugin:StructureOrientedFilter",
                "VDSFilterPlugin:MostPositiveCurvature",
                "VDSFilterPlugin:MostNegativeCurvature"
            ],
            "chain": [
                {"name": "VDSFilterPlugin:DipAzimuth", "input_name": "VDS"},
                {"name": "VDSFilterPlugin:StructureOrientedFilter", "input_name": "VDS"}
            ],
            "explanation": "Dip/azimuth reveals structural orientation. Structure-oriented filtering reduces noise while preserving structure.",
            "recommendations": [
                "Use dip for structural mapping",
                "Apply structure-oriented filter before other attributes",
                "Curvature reveals subtle structural features"
            ]
        },
        "curvature": {
            "plugins": [
                "VDSFilterPlugin:MostPositiveCurvature",
                "VDSFilterPlugin:MostNegativeCurvature",
                "VDSFilterPlugin:GaussianCurvature"
            ],
            "chain": [
                {"name": "VDSFilterPlugin:MostPositiveCurvature", "input_name": "VDS", "properties": {"radius": 3}},
                {"name": "VDSFilterPlugin:MostNegativeCurvature", "input_name": "VDS", "properties": {"radius": 3}}
            ],
            "explanation": "Curvature attributes highlight structural features. Positive curvature shows anticlines/ridges, negative shows synclines/valleys.",
            "recommendations": [
                "Use larger radius for regional features",
                "Use smaller radius for fracture detection",
                "Combine with coherence for fault interpretation"
            ]
        },
        "phase": {
            "plugins": [
                "VDSFilterPlugin:InstantaneousPhase"
            ],
            "chain": [
                {"name": "VDSFilterPlugin:InstantaneousPhase", "input_name": "VDS"}
            ],
            "explanation": "Instantaneous phase is amplitude-independent, showing boundaries and unconformities regardless of reflection strength.",
            "recommendations": [
                "Use for stratigraphic correlation",
                "Identify unconformities and sequence boundaries",
                "Good for areas with amplitude variations"
            ]
        },
        "noise": {
            "plugins": [
                "VDSFilterPlugin:StructureOrientedFilter",
                "VDSFilterPlugin:MedianFilter",
                "VDSFilterPlugin:BandpassFilter"
            ],
            "chain": [
                {"name": "VDSFilterPlugin:StructureOrientedFilter", "input_name": "VDS", "properties": {"filterSize": 5, "iterations": 2}}
            ],
            "explanation": "Structure-oriented filtering removes random noise while preserving geological structures by filtering along dip.",
            "recommendations": [
                "Apply before calculating attributes",
                "Use multiple iterations for stronger filtering",
                "Test on a subset first to check parameters"
            ]
        }
    }

    # Find matching goal
    for key, mapping in goal_mappings.items():
        if key in goal_lower:
            return mapping

    # Default: search by keyword
    matching_plugins = catalog.find_plugins_by_keyword(goal_lower)
    if not matching_plugins:
        matching_plugins = catalog.find_plugins_by_use_case(goal_lower)

    if matching_plugins:
        return {
            "plugins": matching_plugins[:5],  # Top 5
            "chain": [{"name": matching_plugins[0], "input_name": "VDS"}] if matching_plugins else [],
            "explanation": f"Found {len(matching_plugins)} plugins matching '{goal}'",
            "recommendations": ["Review plugin documentation for detailed parameters"]
        }

    return {
        "plugins": [],
        "chain": [],
        "explanation": f"No specific plugins found for '{goal}'. Try keywords like: fault, amplitude, spectral, structure, curvature, phase",
        "recommendations": [
            "Use scaleout_list_plugins to see all available plugins",
            "Try more specific keywords"
        ]
    }
