"""
Validation data models

Pure data structures with no execution logic.
Safe to import - all enforcement logic is in separate modules.
"""
from enum import Enum
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field


class CheckSeverity(str, Enum):
    """Severity level for validation checks"""
    CRITICAL = "critical"  # Blocks execution
    WARNING = "warning"    # Logged but doesn't block
    INFO = "info"          # Informational only


class ValidationCheck(BaseModel):
    """Individual validation check result"""
    name: str = Field(..., description="Check name (e.g., 'coordinate_bounds')")
    severity: CheckSeverity = Field(..., description="Check severity level")
    passed: bool = Field(..., description="Whether check passed")
    message: str = Field(..., description="Human-readable message")
    details: Optional[Dict[str, Any]] = Field(default=None, description="Additional details")
    suggestions: Optional[List[str]] = Field(default=None, description="Suggested corrections")


class Warning(BaseModel):
    """Advisory warning that doesn't block execution"""
    category: str = Field(..., description="Warning category (e.g., 'performance', 'best_practice')")
    message: str = Field(..., description="Warning message")
    severity: CheckSeverity = Field(default=CheckSeverity.WARNING, description="Always WARNING or INFO")
    recommendation: Optional[str] = Field(default=None, description="Recommended action")


class ValidationResult(BaseModel):
    """Complete validation result for a request"""
    overall_status: str = Field(..., description="PASS, FAIL, or WARN")
    checks: List[ValidationCheck] = Field(default_factory=list, description="All validation checks")
    warnings: List[Warning] = Field(default_factory=list, description="Advisory warnings")

    # Retry information
    retry_attempted: bool = Field(default=False, description="Whether auto-retry was attempted")
    retry_count: int = Field(default=0, description="Number of retry attempts")
    retry_succeeded: bool = Field(default=False, description="Whether retry succeeded")

    # Metadata
    validation_time_ms: Optional[float] = Field(default=None, description="Time spent in validation")
    tier1_enabled: bool = Field(default=False, description="Was Tier 1 validation active")
    tier2_enabled: bool = Field(default=False, description="Was Tier 2 validation active")
    tier3_enabled: bool = Field(default=False, description="Was Tier 3 validation active")

    @property
    def error_summary(self) -> Optional[str]:
        """Generate summary of all errors"""
        failed_checks = [c for c in self.checks if not c.passed and c.severity == CheckSeverity.CRITICAL]
        if not failed_checks:
            return None

        messages = [c.message for c in failed_checks]
        return " | ".join(messages)

    @property
    def suggestions(self) -> List[str]:
        """Collect all suggestions from failed checks"""
        all_suggestions = []
        for check in self.checks:
            if not check.passed and check.suggestions:
                all_suggestions.extend(check.suggestions)
        return all_suggestions

    @property
    def has_critical_failures(self) -> bool:
        """Check if any critical checks failed"""
        return any(
            not c.passed and c.severity == CheckSeverity.CRITICAL
            for c in self.checks
        )


class ToolCall(BaseModel):
    """MCP tool call with arguments"""
    tool_name: str = Field(..., description="Name of the tool being called")
    arguments: Dict[str, Any] = Field(..., description="Tool arguments")
    original_arguments: Optional[Dict[str, Any]] = Field(default=None, description="Original args before correction")


class ToolResponse(BaseModel):
    """MCP tool response with validation metadata"""
    success: bool = Field(..., description="Whether tool execution succeeded")
    result: Optional[Any] = Field(default=None, description="Tool result data")
    error: Optional[str] = Field(default=None, description="Error message if failed")

    # Validation metadata (attached to response)
    validation: Optional[ValidationResult] = Field(default=None, description="Validation result")

    def to_mcp_response(self) -> List[Dict[str, Any]]:
        """Convert to MCP text response format"""
        if self.success:
            content = self.result if isinstance(self.result, str) else str(self.result)
        else:
            content = f"Error: {self.error}"

        return [{"type": "text", "text": content}]


class CoordinateBounds(BaseModel):
    """Coordinate bounds for a VDS survey"""
    inline_min: Optional[float] = None
    inline_max: Optional[float] = None
    crossline_min: Optional[float] = None
    crossline_max: Optional[float] = None
    sample_min: Optional[float] = None
    sample_max: Optional[float] = None
    time_min: Optional[float] = None  # For time domain
    time_max: Optional[float] = None
    depth_min: Optional[float] = None  # For depth domain
    depth_max: Optional[float] = None

    def is_coordinate_in_bounds(self, coord_type: str, value: float) -> bool:
        """Check if a coordinate value is within bounds"""
        min_val = getattr(self, f"{coord_type}_min", None)
        max_val = getattr(self, f"{coord_type}_max", None)

        if min_val is None or max_val is None:
            return True  # No bounds defined, assume valid

        return min_val <= value <= max_val

    def suggest_valid_coordinate(self, coord_type: str, invalid_value: float) -> float:
        """Suggest a valid coordinate value (use median of valid range)"""
        min_val = getattr(self, f"{coord_type}_min", None)
        max_val = getattr(self, f"{coord_type}_max", None)

        if min_val is None or max_val is None:
            return invalid_value  # Can't suggest without bounds

        # Return median of valid range
        return (min_val + max_val) / 2
