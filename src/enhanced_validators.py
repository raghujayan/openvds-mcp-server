#!/usr/bin/env python3
"""
Enhanced Validators for Seismic Cop

Addresses specific validation requirements:
1. Cross-reference CRS with external sources
2. Validate grid geometry calculations (bin size from vectors)
3. Check edge cases (boundary coordinate verification)

Author: Seismic Cop Enhancement
Version: 1.0.0
"""

import re
import logging
import math
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass

logger = logging.getLogger("enhanced-validators")


# Known EPSG codes for seismic surveys (common CRS systems)
KNOWN_EPSG_CODES = {
    # Geographic CRS
    4326: {"name": "WGS 84", "type": "geographic", "unit": "degrees"},
    4269: {"name": "NAD83", "type": "geographic", "unit": "degrees"},
    4267: {"name": "NAD27", "type": "geographic", "unit": "degrees"},

    # Projected CRS - UTM zones (common for North Sea, GOM, Brazil)
    32631: {"name": "WGS 84 / UTM zone 31N", "type": "projected", "unit": "meters", "region": "North Sea"},
    32632: {"name": "WGS 84 / UTM zone 32N", "type": "projected", "unit": "meters", "region": "North Sea"},
    32633: {"name": "WGS 84 / UTM zone 33N", "type": "projected", "unit": "meters", "region": "North Sea"},

    # Brazil offshore
    31983: {"name": "SIRGAS 2000 / UTM zone 23S", "type": "projected", "unit": "meters", "region": "Brazil Santos Basin"},
    31984: {"name": "SIRGAS 2000 / UTM zone 24S", "type": "projected", "unit": "meters", "region": "Brazil Campos Basin"},
    31985: {"name": "SIRGAS 2000 / UTM zone 25S", "type": "projected", "unit": "meters", "region": "Brazil Espírito Santo Basin"},

    # Gulf of Mexico
    32615: {"name": "WGS 84 / UTM zone 15N", "type": "projected", "unit": "meters", "region": "Gulf of Mexico"},
    32616: {"name": "WGS 84 / UTM zone 16N", "type": "projected", "unit": "meters", "region": "Gulf of Mexico"},

    # Norwegian North Sea
    23031: {"name": "ED50 / UTM zone 31N", "type": "projected", "unit": "meters", "region": "North Sea"},
    23032: {"name": "ED50 / UTM zone 32N", "type": "projected", "unit": "meters", "region": "North Sea"},

    # Local CRS often used in seismic
    5806: {"name": "WGS 84 / TM 6 NE", "type": "projected", "unit": "meters", "region": "North Sea"},
}


@dataclass
class CRSValidationResult:
    """Result of CRS validation"""
    epsg_code: Optional[int]
    is_valid: bool
    crs_name: Optional[str]
    crs_type: Optional[str]  # "geographic" or "projected"
    unit: Optional[str]
    warnings: List[str]
    issue: Optional[str] = None


@dataclass
class GeometryValidationResult:
    """Result of grid geometry validation"""
    is_valid: bool
    computed_bin_size_inline: Optional[float]
    computed_bin_size_crossline: Optional[float]
    claimed_bin_size: Optional[float]
    discrepancy: Optional[float]
    issue: Optional[str] = None


@dataclass
class EdgeCaseValidationResult:
    """Result of edge case (boundary) validation"""
    is_valid: bool
    tested_coordinates: List[Dict[str, Any]]
    failures: List[Dict[str, Any]]
    issue: Optional[str] = None


def validate_crs_reference(
    claimed_crs: str,
    survey_metadata: Optional[Dict[str, Any]] = None,
    vds_crs_metadata: Optional[Dict[str, Any]] = None
) -> CRSValidationResult:
    """
    Validate CRS (Coordinate Reference System) against VDS internal metadata (SOURCE OF TRUTH)

    This addresses: ✅ Cross-reference CRS with VDS internal metadata

    Priority order for validation:
    1. VDS internal metadata (CRSWkt, CRSID) - SOURCE OF TRUTH
    2. Known EPSG database
    3. External survey metadata

    Args:
        claimed_crs: CRS string from response (e.g., "EPSG:32631", "WGS 84 / UTM zone 31N")
        survey_metadata: Optional survey metadata with CRS info (legacy, lower priority)
        vds_crs_metadata: VDS internal CRS metadata from extract_crs_from_vds() - SOURCE OF TRUTH

    Returns:
        CRSValidationResult with validation details
    """
    warnings = []

    # Extract EPSG code from claimed CRS
    claimed_epsg = None

    # Pattern 1: "EPSG:32631"
    epsg_match = re.search(r'EPSG:?\s*(\d+)', claimed_crs, re.IGNORECASE)
    if epsg_match:
        claimed_epsg = int(epsg_match.group(1))

    # Pattern 2: "32631" (just the number)
    elif re.match(r'^\d{4,5}$', claimed_crs.strip()):
        claimed_epsg = int(claimed_crs.strip())

    # Pattern 3: Named CRS - try to match against known names
    else:
        for code, info in KNOWN_EPSG_CODES.items():
            if info['name'].lower() in claimed_crs.lower():
                claimed_epsg = code
                warnings.append(f"Matched CRS name to EPSG:{code}")
                break

    # PRIORITY 1: Validate against VDS internal metadata (SOURCE OF TRUTH)
    if vds_crs_metadata:
        vds_epsg = None
        vds_crs_name = None

        # Try to extract EPSG from VDS CRS ID
        if 'crs_id' in vds_crs_metadata:
            vds_epsg = vds_crs_metadata['crs_id']
            vds_crs_name = f"Shell CRS ID {vds_epsg}"

        # Try to extract EPSG from WKT string
        if 'crs_wkt' in vds_crs_metadata:
            wkt = vds_crs_metadata['crs_wkt']
            # Parse EPSG from WKT if present
            wkt_epsg_match = re.search(r'AUTHORITY\["EPSG","(\d+)"\]', wkt, re.IGNORECASE)
            if wkt_epsg_match:
                vds_epsg = int(wkt_epsg_match.group(1))

            # Extract CRS name from WKT
            wkt_name_match = re.search(r'PROJCS\["([^"]+)"\]|GEOGCS\["([^"]+)"\]', wkt)
            if wkt_name_match:
                vds_crs_name = wkt_name_match.group(1) or wkt_name_match.group(2)

        # Validate claimed CRS against VDS metadata
        if vds_epsg:
            if claimed_epsg is None:
                return CRSValidationResult(
                    epsg_code=None,
                    is_valid=False,
                    crs_name=None,
                    crs_type=None,
                    unit=None,
                    warnings=warnings,
                    issue=f"Could not extract EPSG code from claimed CRS '{claimed_crs}'. VDS file has CRS ID {vds_epsg}"
                )

            if claimed_epsg != vds_epsg:
                return CRSValidationResult(
                    epsg_code=claimed_epsg,
                    is_valid=False,
                    crs_name=vds_crs_name,
                    crs_type=None,
                    unit=vds_crs_metadata.get('crs_units'),
                    warnings=warnings,
                    issue=f"Claimed EPSG:{claimed_epsg} does NOT match VDS internal CRS ID {vds_epsg}. Source: VDS file metadata (CRSWkt)"
                )

            # Match! Return valid result with VDS metadata
            crs_info = KNOWN_EPSG_CODES.get(vds_epsg, {})
            return CRSValidationResult(
                epsg_code=vds_epsg,
                is_valid=True,
                crs_name=crs_info.get('name', vds_crs_name),
                crs_type=crs_info.get('type'),
                unit=crs_info.get('unit', vds_crs_metadata.get('crs_units')),
                warnings=[f"✅ Validated against VDS internal metadata (SOURCE OF TRUTH)"] + warnings
            )

    # PRIORITY 2: Validate against known EPSG database (no VDS metadata available)
    if claimed_epsg is None:
        return CRSValidationResult(
            epsg_code=None,
            is_valid=False,
            crs_name=None,
            crs_type=None,
            unit=None,
            warnings=warnings,
            issue=f"Could not extract valid EPSG code from: '{claimed_crs}'. VDS metadata not available."
        )

    # Validate against known EPSG codes
    if claimed_epsg not in KNOWN_EPSG_CODES:
        warnings.append(
            f"EPSG:{claimed_epsg} not in known seismic CRS database. "
            f"Verify at https://epsg.io/{claimed_epsg}"
        )
        warnings.append("⚠️  VDS internal CRS metadata not available - cannot validate from source of truth")
        return CRSValidationResult(
            epsg_code=claimed_epsg,
            is_valid=False,
            crs_name=None,
            crs_type=None,
            unit=None,
            warnings=warnings,
            issue=f"EPSG:{claimed_epsg} not in validated seismic CRS list, and VDS metadata unavailable"
        )

    crs_info = KNOWN_EPSG_CODES[claimed_epsg]

    # PRIORITY 3: Cross-reference with external survey metadata (lowest priority)
    if survey_metadata and 'crs' in survey_metadata:
        metadata_crs = survey_metadata['crs']
        if str(claimed_epsg) not in str(metadata_crs) and crs_info['name'] not in str(metadata_crs):
            warnings.append(
                f"Claimed CRS EPSG:{claimed_epsg} does not match external survey metadata CRS: {metadata_crs}"
            )

    warnings.append("⚠️  VDS internal CRS metadata not available - validated against EPSG database only")

    return CRSValidationResult(
        epsg_code=claimed_epsg,
        is_valid=True,
        crs_name=crs_info['name'],
        crs_type=crs_info['type'],
        unit=crs_info['unit'],
        warnings=warnings
    )


def validate_grid_geometry(
    inline_vector: Tuple[float, float],
    crossline_vector: Tuple[float, float],
    claimed_bin_size: Optional[float] = None,
    tolerance: float = 0.01
) -> GeometryValidationResult:
    """
    Validate grid geometry calculations from inline/crossline vectors

    This addresses: ❌ Validate grid geometry calculations (NOT DONE - would need to compute bin size from vectors)

    Args:
        inline_vector: (dx, dy) for inline direction in world coordinates
        crossline_vector: (dx, dy) for crossline direction in world coordinates
        claimed_bin_size: Optional claimed bin size to verify
        tolerance: Tolerance for bin size comparison (1% default)

    Returns:
        GeometryValidationResult with validation details

    Example:
        Survey metadata might claim:
        - inline_vector: (12.5, 0.0)
        - crossline_vector: (0.0, 12.5)
        - bin_size: 12.5 meters

        We compute: sqrt(12.5² + 0.0²) = 12.5 meters ✓
    """
    # Compute bin size from inline vector
    inline_bin_size = math.sqrt(inline_vector[0]**2 + inline_vector[1]**2)

    # Compute bin size from crossline vector
    crossline_bin_size = math.sqrt(crossline_vector[0]**2 + crossline_vector[1]**2)

    # Check if inline and crossline bin sizes are equal (should be for regular grid)
    if abs(inline_bin_size - crossline_bin_size) > (inline_bin_size * tolerance):
        return GeometryValidationResult(
            is_valid=False,
            computed_bin_size_inline=inline_bin_size,
            computed_bin_size_crossline=crossline_bin_size,
            claimed_bin_size=claimed_bin_size,
            discrepancy=abs(inline_bin_size - crossline_bin_size),
            issue=f"Inline bin size ({inline_bin_size:.2f}m) != Crossline bin size ({crossline_bin_size:.2f}m). Non-regular grid detected."
        )

    # If claimed bin size provided, verify it
    if claimed_bin_size is not None:
        computed_bin_size = (inline_bin_size + crossline_bin_size) / 2
        discrepancy = abs(computed_bin_size - claimed_bin_size)

        if discrepancy > (claimed_bin_size * tolerance):
            return GeometryValidationResult(
                is_valid=False,
                computed_bin_size_inline=inline_bin_size,
                computed_bin_size_crossline=crossline_bin_size,
                claimed_bin_size=claimed_bin_size,
                discrepancy=discrepancy,
                issue=f"Claimed bin size ({claimed_bin_size:.2f}m) does not match computed ({computed_bin_size:.2f}m). Error: {discrepancy:.2f}m ({discrepancy/claimed_bin_size*100:.1f}%)"
            )

    # Check if vectors are orthogonal (dot product should be ~0 for regular grid)
    dot_product = inline_vector[0] * crossline_vector[0] + inline_vector[1] * crossline_vector[1]

    if abs(dot_product) > (inline_bin_size * tolerance):
        return GeometryValidationResult(
            is_valid=False,
            computed_bin_size_inline=inline_bin_size,
            computed_bin_size_crossline=crossline_bin_size,
            claimed_bin_size=claimed_bin_size,
            discrepancy=None,
            issue=f"Inline and crossline vectors are not orthogonal (dot product: {dot_product:.2f}). Grid may be rotated or sheared."
        )

    return GeometryValidationResult(
        is_valid=True,
        computed_bin_size_inline=inline_bin_size,
        computed_bin_size_crossline=crossline_bin_size,
        claimed_bin_size=claimed_bin_size,
        discrepancy=None
    )


async def validate_edge_cases(
    vds_client,
    survey_id: str,
    inline_range: Tuple[int, int],
    crossline_range: Tuple[int, int]
) -> EdgeCaseValidationResult:
    """
    Validate edge cases by testing boundary coordinates

    This addresses: ❌ Check edge cases (extract inline 9961, 10361 to verify bounds)

    Args:
        vds_client: VDS client for data extraction
        survey_id: Survey ID to test
        inline_range: (min_inline, max_inline)
        crossline_range: (min_crossline, max_crossline)

    Returns:
        EdgeCaseValidationResult with test results

    Tests:
        1. Extract first inline (min_inline)
        2. Extract last inline (max_inline)
        3. Extract first crossline (min_crossline)
        4. Extract last crossline (max_crossline)
        5. Test one before first (should fail)
        6. Test one after last (should fail)
    """
    tested_coordinates = []
    failures = []

    min_inline, max_inline = inline_range
    min_crossline, max_crossline = crossline_range

    # Test cases to run
    test_cases = [
        # Boundary inlines (should succeed)
        {"type": "inline", "value": min_inline, "should_succeed": True, "description": "First inline"},
        {"type": "inline", "value": max_inline, "should_succeed": True, "description": "Last inline"},

        # Boundary crosslines (should succeed)
        {"type": "crossline", "value": min_crossline, "should_succeed": True, "description": "First crossline"},
        {"type": "crossline", "value": max_crossline, "should_succeed": True, "description": "Last crossline"},

        # Out of bounds (should fail)
        {"type": "inline", "value": min_inline - 1, "should_succeed": False, "description": "Before first inline"},
        {"type": "inline", "value": max_inline + 1, "should_succeed": False, "description": "After last inline"},
        {"type": "crossline", "value": min_crossline - 1, "should_succeed": False, "description": "Before first crossline"},
        {"type": "crossline", "value": max_crossline + 1, "should_succeed": False, "description": "After last crossline"},
    ]

    for test_case in test_cases:
        test_type = test_case["type"]
        value = test_case["value"]
        should_succeed = test_case["should_succeed"]
        description = test_case["description"]

        try:
            if test_type == "inline":
                # Try to extract inline
                result = await vds_client.extract_inline(
                    survey_id=survey_id,
                    inline_number=value
                )
            else:  # crossline
                # Try to extract crossline
                result = await vds_client.extract_crossline(
                    survey_id=survey_id,
                    crossline_number=value
                )

            # Extraction succeeded
            tested_coordinates.append({
                "type": test_type,
                "value": value,
                "description": description,
                "succeeded": True,
                "expected_success": should_succeed
            })

            # If we expected failure but got success, that's a problem
            if not should_succeed:
                failures.append({
                    "type": test_type,
                    "value": value,
                    "description": description,
                    "issue": f"Extraction succeeded but coordinate {value} is out of bounds"
                })

        except Exception as e:
            # Extraction failed
            tested_coordinates.append({
                "type": test_type,
                "value": value,
                "description": description,
                "succeeded": False,
                "expected_success": should_succeed,
                "error": str(e)
            })

            # If we expected success but got failure, that's a problem
            if should_succeed:
                failures.append({
                    "type": test_type,
                    "value": value,
                    "description": description,
                    "issue": f"Extraction failed but coordinate {value} is within bounds. Error: {str(e)}"
                })

    is_valid = len(failures) == 0
    issue = None if is_valid else f"{len(failures)} edge case tests failed"

    return EdgeCaseValidationResult(
        is_valid=is_valid,
        tested_coordinates=tested_coordinates,
        failures=failures,
        issue=issue
    )


def extract_crs_from_text(text: str) -> List[str]:
    """
    Extract all CRS references from text

    Returns list of CRS strings found
    """
    crs_patterns = [
        r'EPSG:?\s*\d+',
        r'WGS\s*84[^,\n]*UTM[^,\n]*zone\s*\d+[NS]',
        r'NAD\s*\d{2}',
        r'SIRGAS\s*\d+',
        r'ED\s*50',
    ]

    found_crs = []

    for pattern in crs_patterns:
        matches = re.finditer(pattern, text, re.IGNORECASE)
        for match in matches:
            found_crs.append(match.group(0))

    return found_crs


def extract_grid_geometry_claims(text: str) -> Dict[str, Any]:
    """
    Extract grid geometry claims from text

    Returns dict with inline_vector, crossline_vector, bin_size if found
    """
    geometry = {}

    # Pattern: "bin size: 12.5 m" or "bin size: 12.5m" or "12.5 meter bins"
    bin_size_match = re.search(
        r'bin\s*size[:\s]+(\d+\.?\d*)\s*m(?:eters?)?',
        text,
        re.IGNORECASE
    )
    if bin_size_match:
        geometry['bin_size'] = float(bin_size_match.group(1))

    # Pattern: "inline vector: (12.5, 0.0)"
    inline_vec_match = re.search(
        r'inline\s*vector[:\s]+\(?\s*(\d+\.?\d*)\s*,\s*(\d+\.?\d*)\s*\)?',
        text,
        re.IGNORECASE
    )
    if inline_vec_match:
        geometry['inline_vector'] = (
            float(inline_vec_match.group(1)),
            float(inline_vec_match.group(2))
        )

    # Pattern: "crossline vector: (0.0, 12.5)"
    crossline_vec_match = re.search(
        r'crossline\s*vector[:\s]+\(?\s*(\d+\.?\d*)\s*,\s*(\d+\.?\d*)\s*\)?',
        text,
        re.IGNORECASE
    )
    if crossline_vec_match:
        geometry['crossline_vector'] = (
            float(crossline_vec_match.group(1)),
            float(crossline_vec_match.group(2))
        )

    return geometry


def format_crs_validation_report(result: CRSValidationResult) -> str:
    """Format CRS validation result for display"""
    if result.is_valid:
        report = f"✅ CRS Validation: PASSED\n"
        report += f"   EPSG:{result.epsg_code} - {result.crs_name}\n"
        report += f"   Type: {result.crs_type}, Unit: {result.unit}\n"
    else:
        report = f"❌ CRS Validation: FAILED\n"
        report += f"   Issue: {result.issue}\n"

    if result.warnings:
        report += f"   Warnings:\n"
        for warning in result.warnings:
            report += f"      ⚠️  {warning}\n"

    return report


def format_geometry_validation_report(result: GeometryValidationResult) -> str:
    """Format geometry validation result for display"""
    if result.is_valid:
        report = f"✅ Grid Geometry Validation: PASSED\n"
        report += f"   Computed inline bin size: {result.computed_bin_size_inline:.2f}m\n"
        report += f"   Computed crossline bin size: {result.computed_bin_size_crossline:.2f}m\n"
        if result.claimed_bin_size:
            report += f"   Claimed bin size: {result.claimed_bin_size:.2f}m ✓\n"
    else:
        report = f"❌ Grid Geometry Validation: FAILED\n"
        report += f"   Issue: {result.issue}\n"
        if result.computed_bin_size_inline:
            report += f"   Computed inline bin size: {result.computed_bin_size_inline:.2f}m\n"
        if result.computed_bin_size_crossline:
            report += f"   Computed crossline bin size: {result.computed_bin_size_crossline:.2f}m\n"
        if result.claimed_bin_size:
            report += f"   Claimed bin size: {result.claimed_bin_size:.2f}m\n"

    return report


def format_edge_case_validation_report(result: EdgeCaseValidationResult) -> str:
    """Format edge case validation result for display"""
    if result.is_valid:
        report = f"✅ Edge Case Validation: PASSED\n"
        report += f"   Tested {len(result.tested_coordinates)} boundary coordinates\n"
    else:
        report = f"❌ Edge Case Validation: FAILED\n"
        report += f"   Issue: {result.issue}\n"
        report += f"   Failures:\n"
        for failure in result.failures:
            report += f"      ❌ {failure['description']}: {failure['issue']}\n"

    return report
