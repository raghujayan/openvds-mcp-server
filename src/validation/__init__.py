"""
Validation module for VDS metadata and data integrity

Phase 0: Foundation only - all enforcement disabled by default.
Safe to import - no behavior changes until features are explicitly enabled.
"""

from .models import (
    CheckSeverity,
    ValidationCheck,
    Warning,
    ValidationResult,
    ToolCall,
    ToolResponse,
    CoordinateBounds,
)

from .config import (
    ValidationMode,
    ValidationConfig,
    get_config,
    reset_config,
)

__all__ = [
    # Models
    "CheckSeverity",
    "ValidationCheck",
    "Warning",
    "ValidationResult",
    "ToolCall",
    "ToolResponse",
    "CoordinateBounds",

    # Config
    "ValidationMode",
    "ValidationConfig",
    "get_config",
    "reset_config",
]

__version__ = "0.1.0-phase0"
