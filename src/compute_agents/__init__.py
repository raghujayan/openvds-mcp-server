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
from .global_sampler import GlobalSamplerAgent
from .outlier_detector import OutlierDetectorAgent
from .window_extractor import WindowExtractorAgent

__all__ = [
    'BaseComputeAgent',
    'GlobalSamplerAgent',
    'OutlierDetectorAgent',
    'WindowExtractorAgent',
]
