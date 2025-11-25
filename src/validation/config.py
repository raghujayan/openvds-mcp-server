"""
Validation configuration with feature flags

ALL FEATURES DISABLED BY DEFAULT for demo safety.
Enable via environment variables only when ready.
"""
import os
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class ValidationMode(str, Enum):
    """Validation enforcement mode"""
    ADVISORY = "advisory"      # Log only, never fail requests (safe for demo)
    MODERATE = "moderate"      # Warn on most issues, fail on critical only
    STRICT = "strict"          # Fail on any validation error


class ValidationConfig(BaseModel):
    """
    Validation system configuration

    IMPORTANT: All enforcement features are DISABLED by default.
    This ensures zero impact on existing functionality until explicitly enabled.
    """

    # ========== OVERALL MODE ==========
    mode: ValidationMode = Field(
        default=ValidationMode.ADVISORY,
        description="Validation enforcement mode (advisory = safe for demo)"
    )

    # ========== TIER ENABLEMENT ==========
    # All tiers disabled by default for Phase 0
    tier1_enabled: bool = Field(
        default=False,
        description="Enable Tier 1: Pre-execution validation (coordinate bounds, survey existence)"
    )

    tier2_enabled: bool = Field(
        default=False,
        description="Enable Tier 2: Post-execution validation (NaN/Inf detection, data integrity)"
    )

    tier3_enabled: bool = Field(
        default=False,
        description="Enable Tier 3: Advisory checks (performance, best practices)"
    )

    # ========== AUTO-RETRY ==========
    auto_retry_enabled: bool = Field(
        default=False,
        description="Enable automatic retry with corrected parameters"
    )

    max_retries: int = Field(
        default=1,
        ge=0,
        le=3,
        description="Maximum retry attempts (hard limit: 3 to prevent infinite loops)"
    )

    retry_confidence_threshold: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Minimum confidence (0-1) required to attempt auto-retry"
    )

    # ========== TIER 2: DATA INTEGRITY THRESHOLDS ==========
    max_nan_percentage: float = Field(
        default=5.0,
        ge=0.0,
        le=100.0,
        description="Maximum allowed percentage of NaN values in results"
    )

    allow_inf_values: bool = Field(
        default=False,
        description="Whether to allow Inf values in results (default: fail on any Inf)"
    )

    extreme_value_threshold: float = Field(
        default=1e10,
        description="Values beyond this threshold trigger warnings"
    )

    min_array_size: int = Field(
        default=1,
        ge=0,
        description="Minimum expected array size for results"
    )

    # ========== TIER 3: ADVISORY THRESHOLDS ==========
    performance_warn_threshold_ms: float = Field(
        default=5000.0,
        description="Warn if execution takes longer than this (milliseconds)"
    )

    large_volume_threshold: int = Field(
        default=1000000,
        description="Volume size (samples) considered 'large' for performance warnings"
    )

    min_decimation_factor: int = Field(
        default=5,
        description="Minimum recommended decimation factor for large volumes"
    )

    # ========== LOGGING & TELEMETRY ==========
    telemetry_enabled: bool = Field(
        default=False,
        description="Enable metrics collection and export"
    )

    log_level: str = Field(
        default="INFO",
        description="Logging level (DEBUG, INFO, WARNING, ERROR)"
    )

    log_all_checks: bool = Field(
        default=False,
        description="Log all validation checks, even those that pass"
    )

    # ========== DEVELOPMENT/DEBUG ==========
    fail_fast: bool = Field(
        default=True,
        description="Stop validation on first critical failure (faster)"
    )

    include_stack_traces: bool = Field(
        default=False,
        description="Include stack traces in validation errors (for debugging)"
    )

    @classmethod
    def from_env(cls) -> "ValidationConfig":
        """
        Load configuration from environment variables

        All features default to OFF for safety. Enable explicitly via env vars.
        """
        return cls(
            # Overall mode
            mode=ValidationMode(os.getenv("VALIDATION_MODE", "advisory")),

            # Tier enablement
            tier1_enabled=os.getenv("VALIDATION_TIER1_ENABLED", "false").lower() == "true",
            tier2_enabled=os.getenv("VALIDATION_TIER2_ENABLED", "false").lower() == "true",
            tier3_enabled=os.getenv("VALIDATION_TIER3_ENABLED", "false").lower() == "true",

            # Auto-retry
            auto_retry_enabled=os.getenv("VALIDATION_AUTO_RETRY", "false").lower() == "true",
            max_retries=int(os.getenv("VALIDATION_MAX_RETRIES", "1")),
            retry_confidence_threshold=float(os.getenv("VALIDATION_RETRY_CONFIDENCE_THRESHOLD", "0.5")),

            # Tier 2 thresholds
            max_nan_percentage=float(os.getenv("VALIDATION_MAX_NAN_PERCENTAGE", "5.0")),
            allow_inf_values=os.getenv("VALIDATION_ALLOW_INF", "false").lower() == "true",
            extreme_value_threshold=float(os.getenv("VALIDATION_EXTREME_VALUE_THRESHOLD", "1e10")),
            min_array_size=int(os.getenv("VALIDATION_MIN_ARRAY_SIZE", "1")),

            # Tier 3 thresholds
            performance_warn_threshold_ms=float(os.getenv("VALIDATION_PERF_WARN_MS", "5000.0")),
            large_volume_threshold=int(os.getenv("VALIDATION_LARGE_VOLUME_THRESHOLD", "1000000")),
            min_decimation_factor=int(os.getenv("VALIDATION_MIN_DECIMATION_FACTOR", "5")),

            # Logging & telemetry
            telemetry_enabled=os.getenv("VALIDATION_TELEMETRY_ENABLED", "false").lower() == "true",
            log_level=os.getenv("VALIDATION_LOG_LEVEL", "INFO"),
            log_all_checks=os.getenv("VALIDATION_LOG_ALL_CHECKS", "false").lower() == "true",

            # Development
            fail_fast=os.getenv("VALIDATION_FAIL_FAST", "true").lower() == "true",
            include_stack_traces=os.getenv("VALIDATION_INCLUDE_STACK_TRACES", "false").lower() == "true",
        )

    @property
    def is_enforcement_enabled(self) -> bool:
        """Check if any enforcement is active"""
        return self.mode == ValidationMode.STRICT and (
            self.tier1_enabled or self.tier2_enabled
        )

    @property
    def is_completely_disabled(self) -> bool:
        """Check if all validation is disabled (pass-through mode)"""
        return not (self.tier1_enabled or self.tier2_enabled or self.tier3_enabled)


# Singleton instance
_config: Optional[ValidationConfig] = None


def get_config() -> ValidationConfig:
    """
    Get singleton validation configuration

    Loads from environment on first call, cached thereafter.
    """
    global _config
    if _config is None:
        _config = ValidationConfig.from_env()
    return _config


def reset_config() -> None:
    """Reset config singleton (for testing)"""
    global _config
    _config = None
