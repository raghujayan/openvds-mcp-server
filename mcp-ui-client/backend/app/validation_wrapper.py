"""
Validation Wrapper for VDS Explorer Backend

Integrates Seismic Cop validation into the conversational UI.
Applies automatic validation to all Claude responses containing VDS/seismic data.
"""

import sys
import logging
import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List

# Add src/ directory to Python path to import validation modules
src_path = Path(__file__).parent.parent.parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

try:
    from seismic_cop import SeismicCop, SeismicCopReport, format_validation_report
    VALIDATION_AVAILABLE = True
except ImportError as e:
    logging.warning(f"Seismic Cop validation not available: {e}")
    VALIDATION_AVAILABLE = False
    # Define placeholder types when imports fail
    SeismicCopReport = Any  # type: ignore

logger = logging.getLogger("validation-wrapper")


class ValidationWrapper:
    """Wrapper for applying Seismic Cop validation to Claude responses"""

    def __init__(self):
        self.cop = SeismicCop() if VALIDATION_AVAILABLE else None
        logger.info(f"ValidationWrapper initialized (validation available: {VALIDATION_AVAILABLE})")

    def should_validate(self, response_text: str, tool_outputs: Dict[str, Any]) -> bool:
        """
        Determine if a response should be validated

        Validation is applied if:
        1. Validation system is available
        2. Response contains VDS metadata or tool outputs exist
        3. Response is not empty
        """
        if not VALIDATION_AVAILABLE or not self.cop:
            return False

        if not response_text or not response_text.strip():
            return False

        # Check if tool outputs contain _seismic_cop_validation metadata
        has_validation_metadata = any(
            isinstance(output, dict) and "_seismic_cop_validation" in output
            for output in tool_outputs.values()
        )

        # Validate if we have metadata OR if response mentions seismic concepts
        seismic_keywords = [
            "survey", "inline", "crossline", "amplitude", "seismic",
            "crs", "epsg", "vds", "statistics", "min", "max", "mean"
        ]
        mentions_seismic = any(kw in response_text.lower() for kw in seismic_keywords)

        return has_validation_metadata or (tool_outputs and mentions_seismic)

    def extract_validation_metadata(self, tool_outputs: Dict[str, Any]) -> Dict[str, Any]:
        """
        Extract validation metadata from tool outputs

        Returns consolidated metadata from all tools called
        """
        metadata = {
            "vds_crs_metadata": None,
            "survey_metadata": None,
            "survey_bounds": None,
            "all_metadata": []
        }

        for tool_name, output in tool_outputs.items():
            if not isinstance(output, dict):
                continue

            if "_seismic_cop_validation" in output:
                val_meta = output["_seismic_cop_validation"]
                metadata["all_metadata"].append(val_meta)

                # Use first non-None values
                if not metadata["vds_crs_metadata"] and val_meta.get("vds_crs_metadata"):
                    metadata["vds_crs_metadata"] = val_meta["vds_crs_metadata"]

                if not metadata["survey_metadata"] and val_meta.get("survey_metadata"):
                    metadata["survey_metadata"] = val_meta["survey_metadata"]

                if not metadata["survey_bounds"] and val_meta.get("survey_bounds"):
                    metadata["survey_bounds"] = val_meta["survey_bounds"]

        return metadata

    def validate_response(
        self,
        response_text: str,
        tool_outputs: Optional[Dict[str, Any]] = None,
        context: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Validate a Claude response using Seismic Cop

        Args:
            response_text: Claude's response text
            tool_outputs: Dictionary of tool outputs
            context: Original user query

        Returns:
            Dictionary with:
                - validated: bool (whether validation was applied)
                - approved: bool (whether response passed validation)
                - report: SeismicCopReport or None
                - validated_text: str (original or with footer)
        """
        if not self.should_validate(response_text, tool_outputs or {}):
            return {
                "validated": False,
                "approved": True,
                "report": None,
                "validated_text": response_text,
                "reason": "Validation not applicable"
            }

        try:
            # Extract validation metadata from tool outputs
            metadata = self.extract_validation_metadata(tool_outputs or {})

            logger.info(f"Applying Seismic Cop validation to response ({len(response_text)} chars)")
            logger.info(f"[DEBUG WRAPPER] tool_outputs keys: {list((tool_outputs or {}).keys())}")
            logger.info(f"Metadata available: CRS={metadata['vds_crs_metadata'] is not None}, "
                       f"Survey={metadata['survey_metadata'] is not None}")

            # Apply validation
            report = self.cop.validate_response(
                response_text=response_text,
                tool_outputs=tool_outputs or {},
                survey_metadata=metadata["survey_metadata"],
                vds_crs_metadata=metadata["vds_crs_metadata"],
                context=context
            )

            # Generate validation footer
            validated_text = self._append_validation_footer(response_text, report)

            logger.info(f"Validation complete: {report.overall_verdict} "
                       f"({report.passed} passed, {report.failed} failed, {report.warnings} warnings)")

            return {
                "validated": True,
                "approved": report.overall_verdict in ["APPROVED", "WARNING"],
                "report": report,
                "validated_text": validated_text,
                "verdict": report.overall_verdict,
                "summary": {
                    "total_checks": report.total_checks,
                    "passed": report.passed,
                    "failed": report.failed,
                    "warnings": report.warnings
                }
            }

        except Exception as e:
            logger.error(f"Validation error: {e}", exc_info=True)
            return {
                "validated": False,
                "approved": True,  # Don't block on validation errors
                "report": None,
                "validated_text": response_text,
                "error": str(e)
            }

    async def validate_response_async(
        self,
        response_text: str,
        tool_outputs: Optional[Dict[str, Any]] = None,
        context: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Validate a Claude response asynchronously without blocking

        This method runs validation in a thread pool executor so it doesn't
        block the async event loop. Use this for validation that happens
        during response streaming.

        Args:
            response_text: Claude's response text
            tool_outputs: Dictionary of tool outputs
            context: Original user query

        Returns:
            Same validation result dictionary as validate_response()
        """
        loop = asyncio.get_event_loop()

        # Run synchronous validation in thread pool
        result = await loop.run_in_executor(
            None,  # Use default ThreadPoolExecutor
            lambda: self.validate_response(response_text, tool_outputs, context)
        )

        # Log results
        if result.get("validated"):
            logger.info(f"Async validation complete: {result.get('verdict', 'UNKNOWN')} - "
                       f"{result.get('summary', {}).get('passed', 0)} passed, "
                       f"{result.get('summary', {}).get('failed', 0)} failed, "
                       f"{result.get('summary', {}).get('warnings', 0)} warnings")

        return result

    def _append_validation_footer(self, response_text: str, report: SeismicCopReport) -> str:
        """
        Append detailed validation footer to response

        Shows principle names, categories, and specific failure reasons
        """
        footer = "\n\n---\n\n## Validation Report\n\n"

        # Overall verdict with emoji and stats
        if report.overall_verdict == "APPROVED":
            footer += f"✅ **APPROVED** • {report.passed} passed • {report.failed} failed • {report.warnings} warnings\n\n"
        elif report.overall_verdict == "WARNING":
            footer += f"⚠️ **WARNING** • {report.passed} passed • {report.failed} failed • {report.warnings} warnings\n\n"
        else:  # REJECTED
            footer += f"❌ **REJECTED** • {report.passed} passed • {report.failed} failed • {report.warnings} warnings\n\n"

        # Show validation results (limit to prevent overwhelming)
        if report.validation_results:
            footer += "### Checks Applied\n\n"

            # Limit to 10 checks max to prevent cutoff
            for result in report.validation_results[:10]:
                # Determine status icon
                verdict = result.verdict.upper() if hasattr(result, 'verdict') else "UNKNOWN"
                if verdict == "PASS":
                    icon = "✅"
                elif verdict == "WARNING":
                    icon = "⚠️"
                elif verdict == "FAIL":
                    icon = "❌"
                else:
                    icon = "⊘"

                # Get category name
                category_name = result.rule_category.name if hasattr(result.rule_category, 'name') else str(result.rule_category)

                # Truncate long claims
                claim_text = result.claim[:80] + "..." if len(result.claim) > 80 else result.claim

                # Format as list item
                footer += f"{icon} **{claim_text}** `{category_name}`\n"

                # Add issue for failures (keep concise)
                if verdict != "PASS" and result.issue:
                    # Take first line of issue only
                    issue_first_line = result.issue.split('\n')[0].strip()
                    if issue_first_line:
                        footer += f"  → *{issue_first_line[:150]}*\n"

                footer += "\n"

            # Show count if more checks exist
            if len(report.validation_results) > 10:
                footer += f"*... and {len(report.validation_results) - 10} more checks*\n\n"

        # Add critical violations section (compact)
        if report.hard_block_violations:
            footer += "### Critical Violations\n\n"
            for i, violation in enumerate(report.hard_block_violations[:3], 1):
                category = violation.rule_category.name if hasattr(violation.rule_category, 'name') else str(violation.rule_category)
                issue = violation.issue[:200] if violation.issue else "No details"
                footer += f"{i}. **{category}**: {issue}\n"

            if len(report.hard_block_violations) > 3:
                footer += f"\n*... and {len(report.hard_block_violations) - 3} more violations*\n"
            footer += "\n"

        # Add warnings section (compact)
        elif report.soft_warnings and report.overall_verdict != "APPROVED":
            footer += "### Warnings\n\n"
            for i, warning in enumerate(report.soft_warnings[:2], 1):
                category = warning.rule_category.name if hasattr(warning.rule_category, 'name') else str(warning.rule_category)
                issue = warning.issue[:200] if warning.issue else "No details"
                footer += f"{i}. **{category}**: {issue}\n"

            if len(report.soft_warnings) > 2:
                footer += f"\n*... and {len(report.soft_warnings) - 2} more warnings*\n"
            footer += "\n"

        return response_text + footer


# Singleton instance
_validation_wrapper: Optional[ValidationWrapper] = None


def get_validation_wrapper() -> ValidationWrapper:
    """Get singleton ValidationWrapper instance"""
    global _validation_wrapper
    if _validation_wrapper is None:
        _validation_wrapper = ValidationWrapper()
    return _validation_wrapper


def validate_claude_response(
    response_text: str,
    tool_outputs: Optional[Dict[str, Any]] = None,
    context: Optional[str] = None
) -> Dict[str, Any]:
    """
    Convenience function to validate a Claude response

    Args:
        response_text: Claude's response text
        tool_outputs: Dictionary of tool outputs
        context: Original user query

    Returns:
        Validation result dictionary
    """
    wrapper = get_validation_wrapper()
    return wrapper.validate_response(response_text, tool_outputs, context)
