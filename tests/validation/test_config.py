"""
Unit tests for validation configuration

Tests configuration loading and feature flags.
"""
import pytest
import os
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from validation.config import (
    ValidationMode,
    ValidationConfig,
    get_config,
    reset_config,
)


class TestValidationMode:
    """Test ValidationMode enum"""

    def test_mode_values(self):
        """Test all mode values exist"""
        assert ValidationMode.ADVISORY == "advisory"
        assert ValidationMode.MODERATE == "moderate"
        assert ValidationMode.STRICT == "strict"


class TestValidationConfig:
    """Test ValidationConfig model"""

    def test_default_config_all_disabled(self):
        """
        CRITICAL TEST: Verify all features are disabled by default
        This ensures demo safety
        """
        config = ValidationConfig()

        # Overall mode should be advisory (safest)
        assert config.mode == ValidationMode.ADVISORY

        # ALL tiers should be disabled
        assert config.tier1_enabled is False
        assert config.tier2_enabled is False
        assert config.tier3_enabled is False

        # Auto-retry should be disabled
        assert config.auto_retry_enabled is False

        # Telemetry should be disabled
        assert config.telemetry_enabled is False

    def test_is_completely_disabled(self):
        """Test completely disabled check"""
        config = ValidationConfig()

        assert config.is_completely_disabled is True
        assert config.is_enforcement_enabled is False

    def test_enable_tier1_only(self):
        """Test enabling only Tier 1"""
        config = ValidationConfig(
            tier1_enabled=True,
            mode=ValidationMode.STRICT
        )

        assert config.tier1_enabled is True
        assert config.tier2_enabled is False
        assert config.tier3_enabled is False
        assert not config.is_completely_disabled
        assert config.is_enforcement_enabled is True

    def test_enable_all_tiers(self):
        """Test enabling all tiers"""
        config = ValidationConfig(
            tier1_enabled=True,
            tier2_enabled=True,
            tier3_enabled=True,
            mode=ValidationMode.STRICT
        )

        assert config.tier1_enabled is True
        assert config.tier2_enabled is True
        assert config.tier3_enabled is True
        assert config.is_enforcement_enabled is True

    def test_advisory_mode_no_enforcement(self):
        """Test that advisory mode never enforces"""
        config = ValidationConfig(
            tier1_enabled=True,
            tier2_enabled=True,
            mode=ValidationMode.ADVISORY  # Advisory mode
        )

        # Even with tiers enabled, advisory mode doesn't enforce
        assert config.is_enforcement_enabled is False

    def test_max_retries_validation(self):
        """Test max_retries bounds"""
        # Valid values
        config = ValidationConfig(max_retries=0)
        assert config.max_retries == 0

        config = ValidationConfig(max_retries=3)
        assert config.max_retries == 3

        # Invalid values should raise validation error
        with pytest.raises(Exception):  # Pydantic validation error
            ValidationConfig(max_retries=-1)

        with pytest.raises(Exception):
            ValidationConfig(max_retries=10)  # > 3

    def test_retry_confidence_threshold_validation(self):
        """Test confidence threshold bounds"""
        # Valid values
        config = ValidationConfig(retry_confidence_threshold=0.0)
        assert config.retry_confidence_threshold == 0.0

        config = ValidationConfig(retry_confidence_threshold=1.0)
        assert config.retry_confidence_threshold == 1.0

        # Invalid values
        with pytest.raises(Exception):
            ValidationConfig(retry_confidence_threshold=-0.1)

        with pytest.raises(Exception):
            ValidationConfig(retry_confidence_threshold=1.5)

    def test_max_nan_percentage_validation(self):
        """Test NaN percentage bounds"""
        # Valid values
        config = ValidationConfig(max_nan_percentage=0.0)
        assert config.max_nan_percentage == 0.0

        config = ValidationConfig(max_nan_percentage=100.0)
        assert config.max_nan_percentage == 100.0

        # Invalid values
        with pytest.raises(Exception):
            ValidationConfig(max_nan_percentage=-5.0)

        with pytest.raises(Exception):
            ValidationConfig(max_nan_percentage=150.0)


class TestConfigFromEnv:
    """Test loading configuration from environment variables"""

    def setup_method(self):
        """Clear environment before each test"""
        reset_config()
        # Clear validation env vars
        for key in list(os.environ.keys()):
            if key.startswith("VALIDATION_"):
                del os.environ[key]

    def teardown_method(self):
        """Clean up after each test"""
        reset_config()
        for key in list(os.environ.keys()):
            if key.startswith("VALIDATION_"):
                del os.environ[key]

    def test_from_env_default_all_disabled(self):
        """
        CRITICAL TEST: Default env config should have all features disabled
        """
        config = ValidationConfig.from_env()

        assert config.mode == ValidationMode.ADVISORY
        assert config.tier1_enabled is False
        assert config.tier2_enabled is False
        assert config.tier3_enabled is False
        assert config.auto_retry_enabled is False

    def test_from_env_enable_tier1(self):
        """Test enabling Tier 1 via environment"""
        os.environ["VALIDATION_TIER1_ENABLED"] = "true"
        os.environ["VALIDATION_MODE"] = "strict"

        config = ValidationConfig.from_env()

        assert config.tier1_enabled is True
        assert config.mode == ValidationMode.STRICT

    def test_from_env_enable_all_features(self):
        """Test enabling all features via environment"""
        os.environ["VALIDATION_MODE"] = "strict"
        os.environ["VALIDATION_TIER1_ENABLED"] = "true"
        os.environ["VALIDATION_TIER2_ENABLED"] = "true"
        os.environ["VALIDATION_TIER3_ENABLED"] = "true"
        os.environ["VALIDATION_AUTO_RETRY"] = "true"
        os.environ["VALIDATION_TELEMETRY_ENABLED"] = "true"

        config = ValidationConfig.from_env()

        assert config.mode == ValidationMode.STRICT
        assert config.tier1_enabled is True
        assert config.tier2_enabled is True
        assert config.tier3_enabled is True
        assert config.auto_retry_enabled is True
        assert config.telemetry_enabled is True

    def test_from_env_case_insensitive_boolean(self):
        """Test that boolean parsing is case-insensitive"""
        os.environ["VALIDATION_TIER1_ENABLED"] = "TRUE"
        os.environ["VALIDATION_TIER2_ENABLED"] = "True"
        os.environ["VALIDATION_TIER3_ENABLED"] = "tRuE"

        config = ValidationConfig.from_env()

        assert config.tier1_enabled is True
        assert config.tier2_enabled is True
        assert config.tier3_enabled is True

    def test_from_env_false_values(self):
        """Test that non-'true' values are treated as false"""
        os.environ["VALIDATION_TIER1_ENABLED"] = "false"
        os.environ["VALIDATION_TIER2_ENABLED"] = "0"
        os.environ["VALIDATION_TIER3_ENABLED"] = "no"
        os.environ["VALIDATION_AUTO_RETRY"] = ""

        config = ValidationConfig.from_env()

        assert config.tier1_enabled is False
        assert config.tier2_enabled is False
        assert config.tier3_enabled is False
        assert config.auto_retry_enabled is False

    def test_from_env_numeric_values(self):
        """Test loading numeric values from environment"""
        os.environ["VALIDATION_MAX_RETRIES"] = "2"
        os.environ["VALIDATION_MAX_NAN_PERCENTAGE"] = "10.5"
        os.environ["VALIDATION_EXTREME_VALUE_THRESHOLD"] = "1e9"

        config = ValidationConfig.from_env()

        assert config.max_retries == 2
        assert config.max_nan_percentage == 10.5
        assert config.extreme_value_threshold == 1e9

    def test_from_env_log_level(self):
        """Test loading log level from environment"""
        os.environ["VALIDATION_LOG_LEVEL"] = "DEBUG"

        config = ValidationConfig.from_env()

        assert config.log_level == "DEBUG"


class TestConfigSingleton:
    """Test singleton configuration pattern"""

    def setup_method(self):
        """Reset singleton before each test"""
        reset_config()

    def teardown_method(self):
        """Reset singleton after each test"""
        reset_config()

    def test_get_config_returns_same_instance(self):
        """Test that get_config returns the same instance"""
        config1 = get_config()
        config2 = get_config()

        assert config1 is config2

    def test_reset_config_clears_singleton(self):
        """Test that reset_config clears the singleton"""
        config1 = get_config()
        reset_config()
        config2 = get_config()

        assert config1 is not config2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
