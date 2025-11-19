#!/usr/bin/env python3
"""
Seismic Cop - AI Response Validation Agent for Seismic Interpretation

This meta-agent validates all LLM responses about seismic data before delivery
to prevent hallucinations and enforce domain-specific constraints.

Core Principle: "No Computation = No Claims"

Architecture:
    1. Extract all claims from response (numerical, geological, spatial)
    2. Categorize claims by rule category (9 categories from SEISMIC_COP.md)
    3. Validate each claim against domain rules
    4. Check tool provenance for quantitative claims
    5. Verify statistical consistency
    6. Enforce uncertainty language for interpretations
    7. Return validation report with corrections

Author: Seismic Cop Validation System
Version: 1.0.0
"""

import re
import logging
from typing import Dict, List, Any, Optional, Set, Tuple
from dataclasses import dataclass, field
from datetime import datetime

# Import validation rules
from validation_rules import (
    RuleCategory,
    Severity,
    HARD_BLOCKS,
    TOOL_REQUIREMENTS,
    REQUIRED_HEDGING_PHRASES,
    PROHIBITED_PHRASES_WITHOUT_PROVENANCE,
    GEOLOGICAL_INTERPRETATION_KEYWORDS,
    STATISTICAL_CONSISTENCY_RULES,
    REQUIRED_UNITS,
    NUMERICAL_VALUE_PATTERN,
    ALLOWED_VISUAL_OBSERVATIONS,
    ALLOWED_VISUAL_LANGUAGE,
    QUALITY_ASSESSMENT_REQUIREMENTS,
    VALIDATION_CHECKLIST,
    extract_numerical_claims,
    extract_keywords,
    has_hedging_language,
    has_prohibited_language,
    requires_geological_hedging,
    check_tool_citation,
    validate_spatial_coordinates,
    check_statistical_consistency,
    get_all_required_tools_for_text,
    format_validation_failure
)

# Import data integrity agent for computational validation
from data_integrity import get_integrity_agent

# Import enhanced validators
from enhanced_validators import (
    validate_crs_reference,
    validate_grid_geometry,
    extract_crs_from_text,
    extract_grid_geometry_claims,
    format_crs_validation_report,
    format_geometry_validation_report
)

logger = logging.getLogger("seismic-cop")


# ============================================================================
# PHASE 1: SMARTER VALIDATION - Context-Aware Filtering
# ============================================================================

# Geographic and non-geological contexts that should NOT trigger age validation
NON_GEOLOGICAL_CONTEXTS = {
    'north sea', 'norwegian', 'continental shelf', 'volve field',
    'gulf of mexico', 'atlantic', 'pacific', 'indian ocean',
    'santos basin', 'campos basin', 'north slope',
    'barents sea', 'caspian', 'black sea', 'persian gulf',
    'mediterranean', 'caribbean', 'scotia', 'baltic'
}

# Tool provenance exemptions: Claims about these topics are trusted if proper tools were called
TOOL_PROVENANCE_EXEMPTIONS = {
    'crs': ['validate_vds_metadata', 'get_survey_info'],
    'epsg': ['validate_vds_metadata', 'get_survey_info'],
    'coordinate_system': ['validate_vds_metadata', 'get_survey_info'],
    'statistics': ['check_statistical_consistency', 'get_survey_statistics', 'validate_extracted_statistics'],
    'amplitude': ['check_statistical_consistency', 'validate_extracted_statistics', 'get_survey_statistics'],
    'min': ['check_statistical_consistency', 'get_survey_statistics'],
    'max': ['check_statistical_consistency', 'get_survey_statistics'],
    'mean': ['check_statistical_consistency', 'get_survey_statistics'],
    'std': ['check_statistical_consistency', 'get_survey_statistics'],
    'rms': ['check_statistical_consistency', 'get_survey_statistics']
}

# Quantitative SNR patterns: These require snr_calculator tool
QUANTITATIVE_SNR_PATTERNS = [
    r'snr\s*[=:]\s*\d+',  # SNR = 15, SNR: 20
    r'signal-to-noise\s+ratio\s+of\s+\d+',  # signal-to-noise ratio of 15
    r'\d+\s*db\s+snr',  # 15 dB SNR
    r'snr\s+of\s+\d+',  # SNR of 15
    r'snr.*?\d+\s*db',  # SNR ... 15 dB
]


@dataclass
class ValidationResult:
    """Result of a single validation check"""
    rule_category: RuleCategory
    claim: str
    verdict: str  # "PASS", "FAIL", "WARNING"
    severity: Severity
    issue: Optional[str] = None
    required_action: Optional[str] = None
    corrected_statement: Optional[str] = None
    tool_required: Optional[List[str]] = None


@dataclass
class SeismicCopReport:
    """Complete validation report from Seismic Cop"""
    overall_verdict: str  # "APPROVED", "REJECTED", "WARNING"
    timestamp: str
    total_checks: int
    passed: int
    failed: int
    warnings: int

    validation_results: List[ValidationResult] = field(default_factory=list)
    hard_block_violations: List[ValidationResult] = field(default_factory=list)
    soft_warnings: List[ValidationResult] = field(default_factory=list)

    statistical_consistency: Optional[Dict[str, Any]] = None
    spatial_coordinate_validation: Optional[Dict[str, Any]] = None
    crs_validation: Optional[Dict[str, Any]] = None
    grid_geometry_validation: Optional[Dict[str, Any]] = None

    required_tools_missing: Set[str] = field(default_factory=set)
    corrected_response: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert report to dictionary for JSON serialization"""
        return {
            "overall_verdict": self.overall_verdict,
            "timestamp": self.timestamp,
            "summary": {
                "total_checks": self.total_checks,
                "passed": self.passed,
                "failed": self.failed,
                "warnings": self.warnings
            },
            "hard_blocks": len(self.hard_block_violations),
            "soft_warnings": len(self.soft_warnings),
            "required_tools_missing": list(self.required_tools_missing),
            "statistical_consistency": self.statistical_consistency,
            "spatial_coordinate_validation": self.spatial_coordinate_validation,
            "validation_details": [
                {
                    "rule_category": result.rule_category.name,
                    "claim": result.claim,
                    "verdict": result.verdict,
                    "severity": result.severity.value,
                    "issue": result.issue,
                    "required_action": result.required_action,
                    "corrected_statement": result.corrected_statement
                }
                for result in self.validation_results
            ]
        }


class SeismicCop:
    """
    The Seismic Cop meta-agent validates all LLM responses before delivery.

    This agent sits between the LLM and the user, enforcing domain rules
    and preventing hallucinations in seismic interpretation.
    """

    def __init__(self):
        logger.info("Seismic Cop validation agent initialized")
        self.integrity_agent = get_integrity_agent()

    def validate_response(
        self,
        response_text: str,
        tool_outputs: Optional[Dict[str, Any]] = None,
        survey_metadata: Optional[Dict[str, Any]] = None,
        context: Optional[str] = None,
        vds_crs_metadata: Optional[Dict[str, Any]] = None
    ) -> SeismicCopReport:
        """
        Validate a complete LLM response about seismic data

        Args:
            response_text: The LLM's response to validate
            tool_outputs: Dictionary of tool outputs used to generate response
            survey_metadata: Survey metadata for coordinate validation
            context: Original user prompt/context

        Returns:
            SeismicCopReport with validation results
        """
        logger.info("Starting Seismic Cop validation")

        report = SeismicCopReport(
            overall_verdict="APPROVED",
            timestamp=datetime.now().isoformat(),
            total_checks=0,
            passed=0,
            failed=0,
            warnings=0
        )

        # Detect query type for adaptive validation
        is_listing_query = self._is_listing_query(tool_outputs or {})
        is_metadata_query = self._is_metadata_query(tool_outputs or {})
        query_type = self._detect_query_type(context, tool_outputs or {})

        if is_listing_query:
            logger.info("Detected listing query - applying relaxed validation")
        elif is_metadata_query:
            logger.info("Detected metadata query (get_survey_info) - trusting all metadata claims")
        elif query_type == "quality_assessment":
            logger.info("Detected quality assessment query - applying lenient validation for qualitative descriptions")

        # Stage 1: Extract all claims from response
        claims = self._extract_all_claims(response_text)
        logger.info(f"Extracted {len(claims)} claims from response")

        # Stage 2: Validate quantitative claims (RULE CATEGORY 3)
        # Skip for listing queries - metadata from search is trusted
        # Skip for metadata queries - metadata from get_survey_info is trusted
        if not is_listing_query and not is_metadata_query:
            for claim in claims['quantitative']:
                result = self._validate_quantitative_claim(
                    claim,
                    tool_outputs or {}
                )
                self._add_result_to_report(report, result)

        # Stage 3: Validate geological interpretations (RULE CATEGORY 2)
        for claim in claims['geological']:
            result = self._validate_geological_interpretation(
                claim,
                tool_outputs or {},
                is_listing_query=is_listing_query,
                is_metadata_query=is_metadata_query
            )
            self._add_result_to_report(report, result)

        # Stage 4: Validate spatial coordinates (RULE CATEGORY 5)
        if claims['coordinates'] and survey_metadata:
            coord_results = self._validate_spatial_coordinates(
                claims['coordinates'],
                survey_metadata
            )
            report.spatial_coordinate_validation = coord_results

            if coord_results.get('verdict') == 'OUT_OF_BOUNDS':
                result = ValidationResult(
                    rule_category=RuleCategory.SPATIAL_COORDINATES,
                    claim=str(claims['coordinates']),
                    verdict="FAIL",
                    severity=Severity.HIGH,
                    issue="Spatial coordinates out of survey bounds",
                    required_action="Verify coordinates against survey metadata"
                )
                self._add_result_to_report(report, result)

        # Stage 5: Check statistical consistency (RULE CATEGORY 7)
        if claims['statistics']:
            consistency_result = self._check_statistical_consistency(
                claims['statistics']
            )
            report.statistical_consistency = consistency_result

            if not consistency_result.get('all_consistent', True):
                result = ValidationResult(
                    rule_category=RuleCategory.STATISTICAL_CONSISTENCY,
                    claim=str(claims['statistics']),
                    verdict="FAIL",
                    severity=Severity.CRITICAL,
                    issue="Statistically inconsistent values detected",
                    required_action="Recompute statistics from actual data"
                )
                self._add_result_to_report(report, result)

        # Stage 6: Validate hard blocks (formation names, lithology, etc.)
        # Skip overly strict checks for listing queries and metadata queries
        for block_type, rule in HARD_BLOCKS.items():
            violations = self._check_hard_block(
                response_text,
                block_type,
                rule,
                tool_outputs or {},
                is_listing_query=is_listing_query,
                is_metadata_query=is_metadata_query
            )
            for violation in violations:
                self._add_result_to_report(report, violation)

        # Stage 7: Check uncertainty language for interpretations
        # Skip for listing queries and metadata queries - descriptive language is appropriate
        if not is_listing_query and not is_metadata_query:
            if requires_geological_hedging(response_text):
                if not has_hedging_language(response_text):
                    result = ValidationResult(
                        rule_category=RuleCategory.UNCERTAINTY_LANGUAGE,
                        claim=response_text[:200] + "...",
                        verdict="WARNING",
                        severity=Severity.MEDIUM,
                        issue="Geological interpretation without hedging language",
                        required_action="Add uncertainty phrases: 'may indicate', 'suggests', 'consistent with'"
                    )
                    self._add_result_to_report(report, result)

        # Stage 8: Check for prohibited definitive language
        # Skip for listing queries and metadata queries - descriptive language is appropriate
        if not is_listing_query and not is_metadata_query:
            prohibited = has_prohibited_language(response_text)
            if prohibited:
                result = ValidationResult(
                    rule_category=RuleCategory.UNCERTAINTY_LANGUAGE,
                    claim=f"Uses prohibited phrases: {prohibited}",
                    verdict="WARNING",
                    severity=Severity.MEDIUM,
                    issue="Definitive language without provenance",
                    required_action="Replace with hedging language or provide tool provenance"
                )
                self._add_result_to_report(report, result)

        # Stage 9: Unit enforcement
        unit_violations = self._check_units(response_text)
        for violation in unit_violations:
            self._add_result_to_report(report, violation)

        # Stage 9A: CRS Validation (ENHANCED VALIDATOR)
        # Addresses: ✅ Cross-reference CRS with VDS internal metadata (SOURCE OF TRUTH)
        crs_references = extract_crs_from_text(response_text)
        for crs_ref in crs_references:
            crs_result = validate_crs_reference(
                crs_ref,
                survey_metadata=survey_metadata,
                vds_crs_metadata=vds_crs_metadata  # VDS internal metadata - SOURCE OF TRUTH
            )
            report.crs_validation = {
                'claimed_crs': crs_ref,
                'epsg_code': crs_result.epsg_code,
                'is_valid': crs_result.is_valid,
                'crs_name': crs_result.crs_name,
                'warnings': crs_result.warnings,
                'source': 'vds_internal' if vds_crs_metadata else 'epsg_database'
            }

            if not crs_result.is_valid:
                # PHASE 1: Check for tool provenance - trust CRS if validate_vds_metadata was called
                if self._has_tool_provenance(crs_ref, tool_outputs or {}):
                    logger.info(f"✓ CRS claim trusted due to tool provenance: {crs_ref}")
                else:
                    result = ValidationResult(
                        rule_category=RuleCategory.DATA_QUALITY,
                        claim=crs_ref,
                        verdict="WARNING",
                        severity=Severity.MEDIUM,
                        issue=crs_result.issue,
                        required_action=f"Verify CRS at https://epsg.io/{crs_result.epsg_code}" if crs_result.epsg_code else "Provide valid EPSG code"
                    )
                    self._add_result_to_report(report, result)
            elif vds_crs_metadata:
                # Log successful VDS validation
                logger.info(f"✅ CRS validated against VDS internal metadata: {crs_ref}")

        # Stage 9B: Grid Geometry Validation (ENHANCED VALIDATOR)
        # Addresses: ❌ Validate grid geometry calculations
        geometry_claims = extract_grid_geometry_claims(response_text)
        if geometry_claims.get('inline_vector') and geometry_claims.get('crossline_vector'):
            geometry_result = validate_grid_geometry(
                inline_vector=geometry_claims['inline_vector'],
                crossline_vector=geometry_claims['crossline_vector'],
                claimed_bin_size=geometry_claims.get('bin_size')
            )
            report.grid_geometry_validation = {
                'is_valid': geometry_result.is_valid,
                'computed_inline': geometry_result.computed_bin_size_inline,
                'computed_crossline': geometry_result.computed_bin_size_crossline,
                'claimed': geometry_result.claimed_bin_size
            }

            if not geometry_result.is_valid:
                result = ValidationResult(
                    rule_category=RuleCategory.DATA_QUALITY,
                    claim=f"Grid geometry: {geometry_claims}",
                    verdict="FAIL",
                    severity=Severity.HIGH,
                    issue=geometry_result.issue,
                    required_action="Recompute bin size from inline/crossline vectors"
                )
                self._add_result_to_report(report, result)

        # Stage 10: Determine overall verdict
        report.overall_verdict = self._determine_overall_verdict(report)

        # Stage 11: Generate corrected response if needed
        if report.overall_verdict != "APPROVED":
            report.corrected_response = self._generate_corrected_response(
                response_text,
                report
            )

        logger.info(f"Validation complete: {report.overall_verdict} "
                   f"({report.passed} passed, {report.failed} failed, {report.warnings} warnings)")

        return report

    def _extract_all_claims(self, text: str) -> Dict[str, Any]:
        """
        Extract all types of claims from text

        Returns dictionary with:
            - quantitative: numerical claims
            - geological: geological interpretations
            - coordinates: spatial coordinates
            - statistics: statistical values
            - visual: visual observations
        """
        claims = {
            'quantitative': [],
            'geological': [],
            'coordinates': [],
            'statistics': {},
            'visual': []
        }

        # Extract numerical claims
        claims['quantitative'] = extract_numerical_claims(text)

        # Extract geological interpretations with context-aware filtering
        geo_keywords = extract_keywords(text, GEOLOGICAL_INTERPRETATION_KEYWORDS)

        # Filter out false positives (e.g., "age" in "North Sea" context)
        filtered_geological = []
        for kw, line_num in geo_keywords:
            if not self._is_false_geological_claim(kw, text):
                filtered_geological.append({'keyword': kw, 'line': line_num})
            else:
                logger.info(f"Filtered false geological claim: '{kw}' (geographic context)")

        claims['geological'] = filtered_geological

        # Extract coordinate mentions
        coord_patterns = [
            r'inline\s+(\d+)',
            r'crossline\s+(\d+)',
            r'sample\s+(\d+)',
            r'(\d+)\s*ms'
        ]

        for pattern in coord_patterns:
            matches = re.finditer(pattern, text, re.IGNORECASE)
            for match in matches:
                claims['coordinates'].append({
                    'type': pattern.split(r'\s')[0],
                    'value': match.group(1),
                    'context': text[max(0, match.start()-20):min(len(text), match.end()+20)]
                })

        # Extract statistics
        stat_keywords = ['min', 'max', 'mean', 'median', 'std', 'rms',
                        'p10', 'p25', 'p50', 'p75', 'p90']
        for keyword in stat_keywords:
            pattern = rf'{keyword}\s*[=:]\s*([-+]?[0-9]*\.?[0-9]+)'
            matches = re.finditer(pattern, text, re.IGNORECASE)
            for match in matches:
                claims['statistics'][keyword] = float(match.group(1))

        return claims

    def _validate_quantitative_claim(
        self,
        claim: Dict[str, Any],
        tool_outputs: Dict[str, Any]
    ) -> ValidationResult:
        """Validate a quantitative claim has tool provenance"""

        # PHASE 1: Check for tool provenance exemption first
        if self._has_tool_provenance(claim['context'], tool_outputs):
            return ValidationResult(
                rule_category=RuleCategory.QUANTITATIVE_CLAIMS,
                claim=claim['context'],
                verdict="PASS",
                severity=Severity.LOW
            )

        # Determine what type of claim this is
        claim_type = self._classify_quantitative_claim(claim['context'])

        if claim_type and claim_type in TOOL_REQUIREMENTS:
            rule = TOOL_REQUIREMENTS[claim_type]
            required_tools = rule['required_tools']

            # Check if any required tool was called
            tools_called = set(tool_outputs.keys())
            required_set = set(required_tools)

            if not required_set.intersection(tools_called):
                return ValidationResult(
                    rule_category=RuleCategory.QUANTITATIVE_CLAIMS,
                    claim=claim['context'],
                    verdict="FAIL",
                    severity=Severity.CRITICAL,
                    issue=f"Quantitative claim without tool computation",
                    required_action=f"Call one of these tools: {required_tools}",
                    tool_required=required_tools
                )

            # Check if units are present
            if 'required_units' in rule:
                required_unit = rule['required_units']
                if isinstance(required_unit, list):
                    has_unit = any(unit in claim['context'].lower() for unit in required_unit)
                else:
                    has_unit = required_unit.lower() in claim['context'].lower()

                if not has_unit:
                    return ValidationResult(
                        rule_category=RuleCategory.QUANTITATIVE_CLAIMS,
                        claim=claim['context'],
                        verdict="WARNING",
                        severity=Severity.MEDIUM,
                        issue=f"Missing units: {required_unit}",
                        required_action=f"Add units: {required_unit}"
                    )

        return ValidationResult(
            rule_category=RuleCategory.QUANTITATIVE_CLAIMS,
            claim=claim['context'],
            verdict="PASS",
            severity=Severity.LOW
        )

    def _validate_geological_interpretation(
        self,
        claim: Dict[str, Any],
        tool_outputs: Dict[str, Any],
        is_listing_query: bool = False,
        is_metadata_query: bool = False
    ) -> ValidationResult:
        """Validate geological interpretation has proper hedging or provenance"""

        keyword = claim['keyword']

        # LISTING QUERY EXEMPTION: Trust all geological data from search_surveys
        if is_listing_query and 'search_surveys' in tool_outputs:
            logger.info(f"✓ Skipping geological interpretation validation for listing query: {keyword}")
            return ValidationResult(
                rule_category=RuleCategory.GEOLOGICAL_INTERPRETATIONS,
                claim=keyword,
                verdict="PASS",
                severity=Severity.LOW
            )

        # METADATA QUERY EXEMPTION: Trust all metadata from get_survey_info
        if is_metadata_query and 'get_survey_info' in tool_outputs:
            logger.info(f"✓ Skipping geological interpretation validation for metadata query: {keyword}")
            return ValidationResult(
                rule_category=RuleCategory.GEOLOGICAL_INTERPRETATIONS,
                claim=keyword,
                verdict="PASS",
                severity=Severity.LOW
            )

        # Check if this requires hard provenance (formation names, lithology, age)
        if keyword in ['formation', 'lithology', 'age']:
            # These require well data or similar
            if 'well_tie_agent' not in tool_outputs and 'well_data' not in tool_outputs:
                return ValidationResult(
                    rule_category=RuleCategory.GEOLOGICAL_INTERPRETATIONS,
                    claim=keyword,
                    verdict="FAIL",
                    severity=Severity.CRITICAL,
                    issue=f"{keyword.capitalize()} claim without well data",
                    required_action="Either provide well data or remove specific claims",
                    tool_required=['well_tie_agent', 'well_data']
                )

        return ValidationResult(
            rule_category=RuleCategory.GEOLOGICAL_INTERPRETATIONS,
            claim=keyword,
            verdict="PASS",
            severity=Severity.LOW
        )

    def _validate_spatial_coordinates(
        self,
        coordinates: List[Dict[str, Any]],
        survey_metadata: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Validate spatial coordinates against survey bounds"""

        # Build coordinate dict for validation
        coord_dict = {}
        for coord in coordinates:
            coord_type = coord['type'].lower()
            if coord_type in ['inline', 'crossline', 'sample']:
                coord_dict[coord_type] = int(coord['value'])

        # Get survey bounds from metadata
        survey_bounds = {}
        if 'inline_range' in survey_metadata:
            survey_bounds['inline_range'] = survey_metadata['inline_range']
        if 'crossline_range' in survey_metadata:
            survey_bounds['crossline_range'] = survey_metadata['crossline_range']
        if 'sample_range' in survey_metadata:
            survey_bounds['sample_range'] = survey_metadata['sample_range']

        if coord_dict and survey_bounds:
            return validate_spatial_coordinates(coord_dict, survey_bounds)

        return {'verdict': 'SKIPPED', 'reason': 'Insufficient data'}

    def _check_statistical_consistency(
        self,
        statistics: Dict[str, float]
    ) -> Dict[str, Any]:
        """Check statistical consistency using DataIntegrityAgent"""
        if statistics:
            return check_statistical_consistency(statistics)
        return {'all_consistent': True, 'checks': []}

    def _check_hard_block(
        self,
        text: str,
        block_type: str,
        rule: Dict[str, Any],
        tool_outputs: Dict[str, Any],
        is_listing_query: bool = False,
        is_metadata_query: bool = False
    ) -> List[ValidationResult]:
        """Check for hard block violations"""
        violations = []

        # GENERIC FIX: For listing queries, skip ALL hard block checks
        # Trust all data from search_surveys tool (sample ranges, formation names, coordinates, etc.)
        if is_listing_query:
            logger.info(f"[LISTING CHECK] Checking {block_type}: tool_outputs keys = {list(tool_outputs.keys())}")
            if 'search_surveys' in tool_outputs:
                logger.info(f"✓ Skipping ALL hard block checks for listing query: {block_type}")
                return violations
            else:
                logger.warning(f"Listing query detected but 'search_surveys' not in tool_outputs! Keys: {list(tool_outputs.keys())}")

        # GENERIC FIX: For metadata queries, skip ALL hard block checks
        # Trust all metadata from get_survey_info tool (CRS, EPSG, acquisition parameters, etc.)
        if is_metadata_query:
            logger.info(f"[METADATA CHECK] Checking {block_type}: tool_outputs keys = {list(tool_outputs.keys())}")
            if 'get_survey_info' in tool_outputs:
                logger.info(f"✓ Skipping ALL hard block checks for metadata query: {block_type}")
                return violations
            else:
                logger.warning(f"Metadata query detected but 'get_survey_info' not in tool_outputs! Keys: {list(tool_outputs.keys())}")

        # Check if keywords are present
        if 'keywords' in rule:
            keywords_found = extract_keywords(text, rule['keywords'])

            # Check for exceptions
            if keywords_found and 'exceptions' in rule:
                # If exception phrases present, might be OK
                has_exception = any(
                    exc.lower() in text.lower()
                    for exc in rule['exceptions']
                )
                if has_exception:
                    return violations  # No violation due to exception

            if keywords_found:
                # Check if required tools were called
                required_tools = set(rule['required_tools'])
                tools_called = set(tool_outputs.keys())

                if not required_tools.intersection(tools_called):
                    violations.append(ValidationResult(
                        rule_category=RuleCategory.GEOLOGICAL_INTERPRETATIONS,
                        claim=f"{block_type}: {keywords_found[0][0]}",
                        verdict="FAIL",
                        severity=rule['severity'],
                        issue=rule['message'],
                        required_action=f"Call one of: {list(required_tools)}",
                        tool_required=list(required_tools)
                    ))

        # Check pattern-based blocks
        if 'pattern' in rule:
            if re.search(rule['pattern'], text, re.IGNORECASE):
                required_tools = set(rule['required_tools'])
                tools_called = set(tool_outputs.keys())

                if not required_tools.intersection(tools_called):
                    violations.append(ValidationResult(
                        rule_category=RuleCategory.QUANTITATIVE_CLAIMS,
                        claim=block_type,
                        verdict="FAIL",
                        severity=rule['severity'],
                        issue=rule['message'],
                        required_action=f"Call one of: {list(required_tools)}",
                        tool_required=list(required_tools)
                    ))

        return violations

    def _check_units(self, text: str) -> List[ValidationResult]:
        """Check that all numerical values have units"""
        violations = []

        numerical_claims = extract_numerical_claims(text)

        for claim in numerical_claims:
            if not claim['has_units']:
                violations.append(ValidationResult(
                    rule_category=RuleCategory.QUANTITATIVE_CLAIMS,
                    claim=claim['context'],
                    verdict="WARNING",
                    severity=Severity.MEDIUM,
                    issue="Numerical value without units",
                    required_action="Add units or '(unitless)' notation"
                ))

        return violations

    def _classify_quantitative_claim(self, context: str) -> Optional[str]:
        """Classify what type of quantitative claim this is"""
        context_lower = context.lower()

        # Simple keyword matching - can be enhanced
        if any(word in context_lower for word in ['amplitude', 'amp']):
            return 'amplitude_value'
        elif any(word in context_lower for word in ['frequency', 'hz']):
            return 'frequency_value'
        elif 'snr' in context_lower or 'signal-to-noise' in context_lower:
            # PHASE 1: Distinguish qualitative vs quantitative SNR
            if self._is_quantitative_snr_claim(context):
                return 'snr_claim'  # Requires calculation
            else:
                return None  # Qualitative description, no calculation needed
        elif any(word in context_lower for word in ['thickness', 'depth']):
            return 'thickness_measurement'
        elif 'coherency' in context_lower or 'coherence' in context_lower:
            return 'coherency_value'
        elif 'resolution' in context_lower:
            return 'resolution_claim'

        return None

    def _is_listing_query(self, tool_outputs: Dict[str, Any]) -> bool:
        """
        Detect if this is a listing query vs analysis query

        Listing queries:
        - Only search_surveys called
        - No extraction or computation tools
        - Response is just listing metadata from database

        Args:
            tool_outputs: Dictionary of tool outputs

        Returns:
            True if listing query, False if analysis query
        """
        tools_called = set(tool_outputs.keys())

        # Extraction and analysis tools
        extraction_tools = {
            'extract_inline_image',
            'extract_crossline_image',
            'extract_timeslice_image',
            'get_survey_statistics',
            'validate_extracted_statistics',
            'verify_spatial_coordinates',
            'check_statistical_consistency',
            'amplitude_stats_agent',
            'frequency_spectrum_agent',
            'snr_calculator',
            'coherency_analyzer'
        }

        # If only search_surveys was called, it's a listing query
        if tools_called == {'search_surveys'}:
            return True

        # If search_surveys AND extraction tools, it's analysis
        if 'search_surveys' in tools_called and tools_called.intersection(extraction_tools):
            return False

        # If only search tools (no extraction), it's listing
        if not tools_called.intersection(extraction_tools):
            return True

        return False

    def _is_metadata_query(self, tool_outputs: Dict[str, Any]) -> bool:
        """
        Detect if this is a metadata query using get_survey_info.

        Metadata queries use get_survey_info and should trust all metadata claims
        (CRS, EPSG, coordinate systems, acquisition parameters, etc.)

        Args:
            tool_outputs: Dictionary of tool outputs

        Returns:
            True if this is a metadata query, False otherwise
        """
        if not tool_outputs:
            return False

        tools_called = set(tool_outputs.keys())

        # If get_survey_info was called, it's a metadata query
        if 'get_survey_info' in tools_called:
            return True

        return False

    def _detect_query_type(self, context: Optional[str], tool_outputs: Dict[str, Any]) -> str:
        """
        Detect the type of query for adaptive validation

        Args:
            context: Original user query/context
            tool_outputs: Dictionary of tool outputs

        Returns:
            "listing", "quality_assessment", or "analytical"
        """
        # Check listing query first (already implemented logic)
        if self._is_listing_query(tool_outputs):
            return "listing"

        if not context:
            return "unknown"

        context_lower = context.lower()

        # Quality assessment queries - use lenient validation
        quality_keywords = ['quality', 'assess', 'evaluate', 'check data', 'qc', 'validate', 'explore the quality']
        if any(kw in context_lower for kw in quality_keywords):
            logger.info("Detected quality assessment query - applying lenient validation")
            return "quality_assessment"

        # Default: analytical query
        return "analytical"

    def _get_text_context(self, text: str, keyword: str, context_chars: int = 50) -> str:
        """
        Extract surrounding context for a keyword in text

        Args:
            text: Full text to search
            keyword: Keyword to find context for
            context_chars: Number of characters before/after keyword

        Returns:
            Context string surrounding the keyword
        """
        text_lower = text.lower()
        keyword_lower = keyword.lower()

        # Find all occurrences
        pos = text_lower.find(keyword_lower)
        if pos == -1:
            return ""

        # Extract context
        start = max(0, pos - context_chars)
        end = min(len(text), pos + len(keyword) + context_chars)

        return text[start:end].lower()

    def _is_false_geological_claim(self, keyword: str, text: str) -> bool:
        """
        Check if a geological keyword is used in non-geological context

        Args:
            keyword: The geological keyword (e.g., 'age')
            text: Full text to check context

        Returns:
            True if this is a false positive (should be filtered out)
        """
        if keyword != 'age':
            return False

        # Get context around each occurrence of 'age'
        text_lower = text.lower()
        pos = 0

        while True:
            pos = text_lower.find('age', pos)
            if pos == -1:
                break

            # Extract context window (100 chars before/after)
            context_start = max(0, pos - 100)
            context_end = min(len(text_lower), pos + 100)
            context = text_lower[context_start:context_end]

            # Check if any geographic/non-geological term is in context
            for geo_term in NON_GEOLOGICAL_CONTEXTS:
                if geo_term in context:
                    logger.info(f"✓ Filtered false 'age' claim - found '{geo_term}' in context")
                    return True

            # Check for non-geological usage: "coverage", "average", "manage", "storage", "package", "image", "page"
            non_geo_words = ['coverage', 'average', 'manage', 'storage', 'package', 'image', 'page', 'stage', 'usage', 'language']
            for word in non_geo_words:
                if word in context:
                    logger.info(f"✓ Filtered false 'age' claim - part of word '{word}'")
                    return True

            pos += 1

        return False

    def _has_tool_provenance(self, claim_text: str, tool_outputs: Dict[str, Any]) -> bool:
        """
        Check if a claim has proper tool provenance

        Args:
            claim_text: The claim text to check
            tool_outputs: Dictionary of tool outputs

        Returns:
            True if claim has tool provenance (should skip validation)
        """
        claim_lower = claim_text.lower()
        tools_called = set(tool_outputs.keys())

        # Check each provenance exemption
        for claim_type, required_tools in TOOL_PROVENANCE_EXEMPTIONS.items():
            if claim_type in claim_lower:
                # Check if any required tool was called
                if any(tool in tools_called for tool in required_tools):
                    logger.info(f"✓ Tool provenance validated: '{claim_type}' claim has tool support from {tools_called.intersection(required_tools)}")
                    return True

        return False

    def _is_quantitative_snr_claim(self, text: str) -> bool:
        """
        Check if SNR claim is quantitative (has specific numbers)

        Args:
            text: Text to check

        Returns:
            True if quantitative SNR claim (requires calculation), False if qualitative
        """
        text_lower = text.lower()

        # Check if any quantitative pattern matches
        for pattern in QUANTITATIVE_SNR_PATTERNS:
            if re.search(pattern, text_lower):
                logger.info(f"Quantitative SNR claim detected: pattern '{pattern}' matched")
                return True

        # If it has 'snr' or 'signal-to-noise' without numbers, it's qualitative
        if 'snr' in text_lower or 'signal-to-noise' in text_lower:
            logger.info("Qualitative SNR claim detected (no specific values)")
            return False

        return False

    def _add_result_to_report(
        self,
        report: SeismicCopReport,
        result: ValidationResult
    ):
        """Add a validation result to the report"""
        report.validation_results.append(result)
        report.total_checks += 1

        if result.verdict == "PASS":
            report.passed += 1
        elif result.verdict == "FAIL":
            report.failed += 1
            if result.severity in [Severity.CRITICAL, Severity.HIGH]:
                report.hard_block_violations.append(result)
            else:
                report.soft_warnings.append(result)
        elif result.verdict == "WARNING":
            report.warnings += 1
            report.soft_warnings.append(result)

        # Track missing tools
        if result.tool_required:
            report.required_tools_missing.update(result.tool_required)

    def _determine_overall_verdict(self, report: SeismicCopReport) -> str:
        """Determine overall verdict based on validation results"""
        if report.hard_block_violations:
            return "REJECTED"
        elif report.failed > 0 or report.warnings > 3:
            return "WARNING"
        else:
            return "APPROVED"

    def _generate_corrected_response(
        self,
        original_response: str,
        report: SeismicCopReport
    ) -> str:
        """Generate a corrected response based on validation failures"""

        corrections = []

        for violation in report.hard_block_violations:
            corrections.append({
                'claim': violation.claim,
                'issue': violation.issue,
                'required': violation.required_action
            })

        for warning in report.soft_warnings[:3]:  # Top 3 warnings
            corrections.append({
                'claim': warning.claim,
                'issue': warning.issue,
                'required': warning.required_action
            })

        return format_validation_failure(
            violations=corrections,
            correction="Call required tools or provide only visual observations"
        )


# Singleton instance
_seismic_cop: Optional[SeismicCop] = None


def get_seismic_cop() -> SeismicCop:
    """Get singleton Seismic Cop instance"""
    global _seismic_cop
    if _seismic_cop is None:
        _seismic_cop = SeismicCop()
    return _seismic_cop


def validate_seismic_response(
    response_text: str,
    tool_outputs: Optional[Dict[str, Any]] = None,
    survey_metadata: Optional[Dict[str, Any]] = None,
    context: Optional[str] = None
) -> SeismicCopReport:
    """
    Convenience function to validate a seismic interpretation response

    Args:
        response_text: The LLM's response to validate
        tool_outputs: Dictionary of tool outputs used to generate response
        survey_metadata: Survey metadata for coordinate validation
        context: Original user prompt/context

    Returns:
        SeismicCopReport with validation results
    """
    cop = get_seismic_cop()
    return cop.validate_response(
        response_text=response_text,
        tool_outputs=tool_outputs,
        survey_metadata=survey_metadata,
        context=context
    )


def format_validation_report(report: SeismicCopReport) -> str:
    """
    Format validation report for display to user

    Args:
        report: SeismicCopReport to format

    Returns:
        Formatted string for display
    """
    severity_emojis = {
        Severity.CRITICAL: "🚨",
        Severity.HIGH: "⚠️",
        Severity.MEDIUM: "⚡",
        Severity.LOW: "ℹ️"
    }

    verdict_emojis = {
        "APPROVED": "✅",
        "WARNING": "⚠️",
        "REJECTED": "❌"
    }

    output = []

    # Header
    emoji = verdict_emojis.get(report.overall_verdict, "❓")
    output.append(f"\n{emoji} SEISMIC COP VALIDATION: {report.overall_verdict}")
    output.append("=" * 70)

    # Summary
    output.append(f"\nValidation Summary:")
    output.append(f"  Total Checks: {report.total_checks}")
    output.append(f"  ✅ Passed: {report.passed}")
    output.append(f"  ❌ Failed: {report.failed}")
    output.append(f"  ⚠️  Warnings: {report.warnings}")

    # Hard block violations
    if report.hard_block_violations:
        output.append(f"\n🚨 CRITICAL VIOLATIONS ({len(report.hard_block_violations)}):")
        for i, violation in enumerate(report.hard_block_violations, 1):
            emoji = severity_emojis.get(violation.severity, "⚠️")
            output.append(f"\n{i}. {emoji} [{violation.rule_category.name}]")
            output.append(f"   Claim: {violation.claim[:100]}")
            output.append(f"   Issue: {violation.issue}")
            output.append(f"   Required: {violation.required_action}")

    # Soft warnings
    if report.soft_warnings:
        output.append(f"\n⚡ WARNINGS ({len(report.soft_warnings)}):")
        for i, warning in enumerate(report.soft_warnings[:5], 1):  # Top 5
            emoji = severity_emojis.get(warning.severity, "ℹ️")
            output.append(f"\n{i}. {emoji} [{warning.rule_category.name}]")
            output.append(f"   Issue: {warning.issue}")
            output.append(f"   Action: {warning.required_action}")

    # Statistical consistency
    if report.statistical_consistency:
        consistency = report.statistical_consistency
        if not consistency.get('all_consistent', True):
            output.append(f"\n🔢 STATISTICAL INCONSISTENCY:")
            for check in consistency.get('failed_checks', []):
                output.append(f"   ❌ {check['rule']}: {check.get('issue', 'Failed')}")

    # Spatial coordinates
    if report.spatial_coordinate_validation:
        coord_val = report.spatial_coordinate_validation
        if coord_val.get('verdict') == 'OUT_OF_BOUNDS':
            output.append(f"\n📍 SPATIAL COORDINATE VIOLATION:")
            for coord, validation in coord_val.get('validations', {}).items():
                if not validation.get('valid'):
                    output.append(f"   ❌ {coord}: {validation.get('issue')}")

    # Required tools
    if report.required_tools_missing:
        output.append(f"\n🔧 REQUIRED TOOLS NOT CALLED:")
        for tool in sorted(report.required_tools_missing):
            output.append(f"   • {tool}")

    # Corrected response
    if report.corrected_response:
        output.append(f"\n📝 SUGGESTED CORRECTION:")
        output.append(report.corrected_response)

    output.append("\n" + "=" * 70)

    return "\n".join(output)
