"""
Compute Agents for Seismic Data Analysis

These agents perform REAL computational analysis on VDS data.
Claude orchestrates these agents instead of hypothesizing about seismic data.

Design Principles:
- Each agent performs ONE focused computation
- Returns ONLY numerical results, no interpretation
- Fast execution (Phase 1 agents: <10 seconds)
- JSON-serializable outputs
- No hallucination - all results from actual data

IMPORTANT: All agents should inherit from BaseComputeAgent to ensure
proper handling of VDS null values (sentinel values) and data quality.
"""

from .base import BaseComputeAgent
from .coherence_agent import CoherenceComputeAgent
from .formation_top_agent import FormationTopAgent
from .global_sampler import GlobalSamplerAgent
from .horizon_track_agent import HorizonTrackAgent
from .instantaneous_agent import InstantaneousAgent
from .lateral_continuity_agent import LateralContinuityAgent
from .outlier_detector import OutlierDetectorAgent
from .rms_amplitude_agent import RMSAmplitudeAgent
from .snr_agent import SNRComputeAgent
from .spectral_decomp_agent import SpectralDecompAgent
from .well_tie_agent import WellTieAgent
from .window_extractor import WindowExtractorAgent

__all__ = [
    'BaseComputeAgent',
    'CoherenceComputeAgent',
    'FormationTopAgent',
    'GlobalSamplerAgent',
    'HorizonTrackAgent',
    'InstantaneousAgent',
    'LateralContinuityAgent',
    'OutlierDetectorAgent',
    'RMSAmplitudeAgent',
    'SNRComputeAgent',
    'SpectralDecompAgent',
    'WellTieAgent',
    'WindowExtractorAgent',
]
