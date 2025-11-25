"""
Unit tests for validation models

Tests pure data structures with no side effects.
"""
import pytest
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from validation.models import (
    CheckSeverity,
    ValidationCheck,
    Warning,
    ValidationResult,
    ToolCall,
    ToolResponse,
    CoordinateBounds,
)


class TestCheckSeverity:
    """Test CheckSeverity enum"""

    def test_severity_values(self):
        """Test all severity levels exist"""
        assert CheckSeverity.CRITICAL == "critical"
        assert CheckSeverity.WARNING == "warning"
        assert CheckSeverity.INFO == "info"


class TestValidationCheck:
    """Test ValidationCheck model"""

    def test_create_passing_check(self):
        """Test creating a passing validation check"""
        check = ValidationCheck(
            name="coordinate_bounds",
            severity=CheckSeverity.CRITICAL,
            passed=True,
            message="All coordinates within bounds"
        )

        assert check.name == "coordinate_bounds"
        assert check.severity == CheckSeverity.CRITICAL
        assert check.passed is True
        assert check.message == "All coordinates within bounds"
        assert check.details is None
        assert check.suggestions is None

    def test_create_failing_check_with_suggestions(self):
        """Test creating a failing check with suggestions"""
        check = ValidationCheck(
            name="coordinate_bounds",
            severity=CheckSeverity.CRITICAL,
            passed=False,
            message="Inline 99999 out of bounds [1000-5000]",
            details={"invalid_value": 99999, "min": 1000, "max": 5000},
            suggestions=["Use inline=3000 (median of valid range)"]
        )

        assert check.passed is False
        assert check.details["invalid_value"] == 99999
        assert len(check.suggestions) == 1
        assert "3000" in check.suggestions[0]


class TestWarning:
    """Test Warning model"""

    def test_create_performance_warning(self):
        """Test creating a performance warning"""
        warning = Warning(
            category="performance",
            message="Large volume extraction without decimation",
            severity=CheckSeverity.WARNING,
            recommendation="Consider using decimation_factor=10"
        )

        assert warning.category == "performance"
        assert warning.severity == CheckSeverity.WARNING
        assert "decimation" in warning.recommendation


class TestValidationResult:
    """Test ValidationResult model"""

    def test_create_empty_result(self):
        """Test creating empty validation result"""
        result = ValidationResult(overall_status="PASS")

        assert result.overall_status == "PASS"
        assert len(result.checks) == 0
        assert len(result.warnings) == 0
        assert result.retry_attempted is False
        assert result.retry_count == 0
        assert result.error_summary is None
        assert result.suggestions == []
        assert not result.has_critical_failures

    def test_result_with_passing_checks(self):
        """Test result with all checks passing"""
        check1 = ValidationCheck(
            name="survey_exists",
            severity=CheckSeverity.CRITICAL,
            passed=True,
            message="Survey found"
        )
        check2 = ValidationCheck(
            name="coordinates_valid",
            severity=CheckSeverity.CRITICAL,
            passed=True,
            message="All coordinates valid"
        )

        result = ValidationResult(
            overall_status="PASS",
            checks=[check1, check2],
            tier1_enabled=True
        )

        assert result.overall_status == "PASS"
        assert len(result.checks) == 2
        assert not result.has_critical_failures
        assert result.error_summary is None

    def test_result_with_critical_failure(self):
        """Test result with critical check failure"""
        check = ValidationCheck(
            name="coordinate_bounds",
            severity=CheckSeverity.CRITICAL,
            passed=False,
            message="Inline out of bounds",
            suggestions=["Use inline=3000"]
        )

        result = ValidationResult(
            overall_status="FAIL",
            checks=[check]
        )

        assert result.overall_status == "FAIL"
        assert result.has_critical_failures
        assert result.error_summary == "Inline out of bounds"
        assert len(result.suggestions) == 1
        assert "3000" in result.suggestions[0]

    def test_result_with_retry_metadata(self):
        """Test result with retry information"""
        result = ValidationResult(
            overall_status="PASS",
            checks=[],
            retry_attempted=True,
            retry_count=1,
            retry_succeeded=True
        )

        assert result.retry_attempted is True
        assert result.retry_count == 1
        assert result.retry_succeeded is True

    def test_multiple_failures_error_summary(self):
        """Test error summary with multiple failures"""
        check1 = ValidationCheck(
            name="inline_bounds",
            severity=CheckSeverity.CRITICAL,
            passed=False,
            message="Inline out of bounds"
        )
        check2 = ValidationCheck(
            name="crossline_bounds",
            severity=CheckSeverity.CRITICAL,
            passed=False,
            message="Crossline out of bounds"
        )

        result = ValidationResult(
            overall_status="FAIL",
            checks=[check1, check2]
        )

        assert " | " in result.error_summary
        assert "Inline out of bounds" in result.error_summary
        assert "Crossline out of bounds" in result.error_summary


class TestToolCall:
    """Test ToolCall model"""

    def test_create_tool_call(self):
        """Test creating a tool call"""
        call = ToolCall(
            tool_name="extract_inline",
            arguments={"survey_id": "test", "inline": 5000}
        )

        assert call.tool_name == "extract_inline"
        assert call.arguments["inline"] == 5000
        assert call.original_arguments is None

    def test_tool_call_with_corrections(self):
        """Test tool call with corrected arguments"""
        call = ToolCall(
            tool_name="extract_inline",
            arguments={"survey_id": "test", "inline": 3000},
            original_arguments={"survey_id": "test", "inline": 99999}
        )

        assert call.arguments["inline"] == 3000
        assert call.original_arguments["inline"] == 99999


class TestToolResponse:
    """Test ToolResponse model"""

    def test_successful_response(self):
        """Test successful tool response"""
        response = ToolResponse(
            success=True,
            result={"data": [1, 2, 3]}
        )

        assert response.success is True
        assert response.result["data"] == [1, 2, 3]
        assert response.error is None

    def test_error_response(self):
        """Test error response"""
        response = ToolResponse(
            success=False,
            error="Survey not found"
        )

        assert response.success is False
        assert response.error == "Survey not found"
        assert response.result is None

    def test_response_with_validation(self):
        """Test response with validation metadata"""
        validation = ValidationResult(
            overall_status="PASS",
            checks=[],
            tier1_enabled=True
        )

        response = ToolResponse(
            success=True,
            result="Success",
            validation=validation
        )

        assert response.validation is not None
        assert response.validation.overall_status == "PASS"

    def test_to_mcp_response_success(self):
        """Test conversion to MCP response format"""
        response = ToolResponse(
            success=True,
            result="Extraction complete"
        )

        mcp_response = response.to_mcp_response()

        assert len(mcp_response) == 1
        assert mcp_response[0]["type"] == "text"
        assert "Extraction complete" in mcp_response[0]["text"]

    def test_to_mcp_response_error(self):
        """Test MCP response for errors"""
        response = ToolResponse(
            success=False,
            error="Invalid coordinates"
        )

        mcp_response = response.to_mcp_response()

        assert len(mcp_response) == 1
        assert "Error:" in mcp_response[0]["text"]
        assert "Invalid coordinates" in mcp_response[0]["text"]


class TestCoordinateBounds:
    """Test CoordinateBounds model"""

    def test_create_empty_bounds(self):
        """Test creating empty bounds"""
        bounds = CoordinateBounds()

        assert bounds.inline_min is None
        assert bounds.inline_max is None

    def test_create_full_bounds(self):
        """Test creating complete bounds"""
        bounds = CoordinateBounds(
            inline_min=1000,
            inline_max=5000,
            crossline_min=2000,
            crossline_max=8000,
            sample_min=0,
            sample_max=4000
        )

        assert bounds.inline_min == 1000
        assert bounds.inline_max == 5000
        assert bounds.crossline_min == 2000
        assert bounds.crossline_max == 8000

    def test_is_coordinate_in_bounds_valid(self):
        """Test coordinate bounds checking - valid coordinate"""
        bounds = CoordinateBounds(
            inline_min=1000,
            inline_max=5000
        )

        assert bounds.is_coordinate_in_bounds("inline", 3000) is True
        assert bounds.is_coordinate_in_bounds("inline", 1000) is True
        assert bounds.is_coordinate_in_bounds("inline", 5000) is True

    def test_is_coordinate_in_bounds_invalid(self):
        """Test coordinate bounds checking - invalid coordinate"""
        bounds = CoordinateBounds(
            inline_min=1000,
            inline_max=5000
        )

        assert bounds.is_coordinate_in_bounds("inline", 999) is False
        assert bounds.is_coordinate_in_bounds("inline", 5001) is False
        assert bounds.is_coordinate_in_bounds("inline", 99999) is False

    def test_is_coordinate_in_bounds_no_bounds(self):
        """Test coordinate checking when no bounds defined"""
        bounds = CoordinateBounds()

        # Should return True when no bounds defined
        assert bounds.is_coordinate_in_bounds("inline", 99999) is True

    def test_suggest_valid_coordinate(self):
        """Test coordinate suggestion generation"""
        bounds = CoordinateBounds(
            inline_min=1000,
            inline_max=5000
        )

        suggestion = bounds.suggest_valid_coordinate("inline", 99999)

        # Should suggest median: (1000 + 5000) / 2 = 3000
        assert suggestion == 3000

    def test_suggest_valid_coordinate_no_bounds(self):
        """Test suggestion when no bounds defined"""
        bounds = CoordinateBounds()

        suggestion = bounds.suggest_valid_coordinate("inline", 99999)

        # Should return original value when no bounds
        assert suggestion == 99999


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
