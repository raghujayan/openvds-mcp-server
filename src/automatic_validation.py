#!/usr/bin/env python3
"""
Automatic Validation Wrapper for MCP Responses

Provides automatic Seismic Cop validation for all MCP tool responses.
Appends validation report footer showing which cops were applied.

Author: Seismic Cop Integration
Version: 1.0.0
"""

import logging
from typing import Dict, Any, Optional, List
from dataclasses import dataclass

try:
    from .seismic_cop import SeismicCop, format_validation_report
except ImportError:
    from seismic_cop import SeismicCop, format_validation_report

logger = logging.getLogger("automatic-validation")


@dataclass
class ValidationContext:
    """Context for automatic validation"""
    survey_id: Optional[str] = None
    survey_metadata: Optional[Dict[str, Any]] = None
    vds_crs_metadata: Optional[Dict[str, Any]] = None
    tool_outputs: Optional[Dict[str, Any]] = None
    user_query: Optional[str] = None


class AutomaticValidationWrapper:
    """
    Automatic validation wrapper for all MCP responses

    Applies Seismic Cop validation to every response and appends
    a validation report footer showing which cops were used.
    """

    def __init__(self):
        self.seismic_cop = SeismicCop()
        self.enabled = True  # Can be disabled for debugging
        logger.info("Automatic validation wrapper initialized - Seismic Cop enabled by default")

    def validate_and_wrap_response(
        self,
        response_text: str,
        context: Optional[ValidationContext] = None
    ) -> str:
        """
        Validate response and append validation report footer

        Args:
            response_text: The AI-generated response text
            context: Validation context with metadata

        Returns:
            Response with validation report footer appended
        """
        if not self.enabled:
            return response_text

        if not response_text or not response_text.strip():
            return response_text

        # Skip validation for very short responses (likely simple acknowledgments)
        if len(response_text.strip()) < 20:
            return response_text

        context = context or ValidationContext()

        try:
            # Run Seismic Cop validation
            report = self.seismic_cop.validate_response(
                response_text=response_text,
                tool_outputs=context.tool_outputs,
                survey_metadata=context.survey_metadata,
                context=context.user_query,
                vds_crs_metadata=context.vds_crs_metadata
            )

            # Generate validation footer
            footer = self._generate_validation_footer(report)

            # Append footer to response
            validated_response = f"{response_text}\n\n{footer}"

            # Log validation results
            if report.overall_verdict == "REJECTED":
                logger.warning(f"Response REJECTED by Seismic Cop: {report.critical_issues}")
            elif report.overall_verdict == "WARNING":
                logger.info(f"Response has warnings: {len(report.soft_warnings)} warnings")
            else:
                logger.info(f"Response APPROVED by Seismic Cop")

            return validated_response

        except Exception as e:
            logger.error(f"Error during automatic validation: {e}", exc_info=True)
            # Return original response if validation fails
            return response_text

    def _generate_validation_footer(self, report) -> str:
        """
        Generate validation report footer showing which cops were applied

        Format:
        ---
        Validation Applied:
        - Seismic Cop (9 rule categories)
          - Overall: APPROVED/WARNING/REJECTED
          - CRS: Validated against VDS internal metadata
          - Spatial coordinates: Verified
          - Statistical consistency: Checked
          - Tool provenance: Validated
        """
        footer_lines = ["---", "**Validation Applied:**"]

        # Seismic Cop section
        verdict_emoji = {
            "APPROVED": "✅",
            "WARNING": "⚠️",
            "REJECTED": "❌"
        }

        emoji = verdict_emoji.get(report.overall_verdict, "•")
        footer_lines.append(f"- {emoji} **Seismic Cop** (9 rule categories)")
        footer_lines.append(f"  - Overall: **{report.overall_verdict}**")

        # Add validation details
        validations_run = []

        # CRS validation
        if hasattr(report, 'crs_validation') and report.crs_validation:
            source = report.crs_validation.get('source', 'unknown')
            if source == 'vds_internal':
                validations_run.append("CRS validated against VDS internal metadata ✅")
            elif source == 'epsg_database':
                validations_run.append("CRS validated against EPSG database")

        # Spatial coordinates
        if report.spatial_coordinate_violations == 0:
            validations_run.append("Spatial coordinates verified ✅")
        elif report.spatial_coordinate_violations > 0:
            validations_run.append(f"Spatial coordinates: {report.spatial_coordinate_violations} issues ⚠️")

        # Statistical consistency
        if hasattr(report, 'statistical_consistency') and report.statistical_consistency:
            validations_run.append("Statistical consistency checked ✅")

        # Tool provenance
        if report.rule_violations == 0:
            validations_run.append("Tool provenance validated ✅")

        # Grid geometry
        if hasattr(report, 'grid_geometry_validation') and report.grid_geometry_validation:
            validations_run.append("Grid geometry validated ✅")

        # Add all validations to footer
        for validation in validations_run:
            footer_lines.append(f"  - {validation}")

        # Add issue summary if there are problems
        if report.critical_issues:
            footer_lines.append(f"  - **Critical Issues:** {len(report.critical_issues)}")
            for issue in report.critical_issues[:3]:  # Show first 3
                footer_lines.append(f"    - {issue[:100]}")  # Truncate long issues

        if report.soft_warnings:
            footer_lines.append(f"  - **Warnings:** {len(report.soft_warnings)}")

        return "\n".join(footer_lines)

    def disable(self):
        """Disable automatic validation"""
        self.enabled = False
        logger.info("Automatic validation disabled")

    def enable(self):
        """Enable automatic validation"""
        self.enabled = True
        logger.info("Automatic validation enabled")


# Global instance
_validation_wrapper = None


def get_validation_wrapper() -> AutomaticValidationWrapper:
    """Get global validation wrapper instance"""
    global _validation_wrapper
    if _validation_wrapper is None:
        _validation_wrapper = AutomaticValidationWrapper()
    return _validation_wrapper


def validate_response(
    response_text: str,
    survey_id: Optional[str] = None,
    survey_metadata: Optional[Dict[str, Any]] = None,
    vds_crs_metadata: Optional[Dict[str, Any]] = None,
    tool_outputs: Optional[Dict[str, Any]] = None,
    user_query: Optional[str] = None
) -> str:
    """
    Convenience function for validating and wrapping responses

    Args:
        response_text: AI-generated response
        survey_id: Active survey ID
        survey_metadata: Survey metadata dict
        vds_crs_metadata: VDS internal CRS metadata (from extract_crs_from_vds)
        tool_outputs: Dict of tool outputs used
        user_query: Original user query

    Returns:
        Response with validation footer appended
    """
    wrapper = get_validation_wrapper()
    context = ValidationContext(
        survey_id=survey_id,
        survey_metadata=survey_metadata,
        vds_crs_metadata=vds_crs_metadata,
        tool_outputs=tool_outputs,
        user_query=user_query
    )
    return wrapper.validate_and_wrap_response(response_text, context)
