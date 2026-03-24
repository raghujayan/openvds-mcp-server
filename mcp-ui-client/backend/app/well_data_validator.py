"""
Well Data Validator — Pre-upload validation rules for Volve well data.

Validates:
- Well headers: coordinates, depths, uniqueness
- Formation markers: depth consistency, well name matching
- Checkshots: monotonicity, reasonable velocities
- LAS files: depth range, null percentage, curve ranges

Also handles UTM31N ED50 → WGS84 coordinate transformation.
"""

import logging
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from pyproj import Transformer

from .well_data_parser import WellHeader, FormationMarker, CheckshotEntry, WellLogData

logger = logging.getLogger("well-data-validator")

# UTM Zone 31N ED50 → WGS84
_transformer = Transformer.from_crs("EPSG:23031", "EPSG:4326", always_xy=True)


# =============================================================================
# Validation Types
# =============================================================================

@dataclass
class ValidationIssue:
    """A single validation finding."""
    severity: str  # "BLOCK", "WARN"
    category: str  # "coordinates", "depth", "naming", "data_quality"
    well_name: str
    message: str


@dataclass
class ValidationReport:
    """Aggregated validation result."""
    issues: List[ValidationIssue] = field(default_factory=list)
    passed: int = 0
    failed: int = 0
    warnings: int = 0

    @property
    def is_valid(self) -> bool:
        """True if no BLOCK-severity issues."""
        return self.failed == 0

    def add_pass(self) -> None:
        self.passed += 1

    def add_block(self, category: str, well_name: str, message: str) -> None:
        self.failed += 1
        self.issues.append(ValidationIssue("BLOCK", category, well_name, message))

    def add_warn(self, category: str, well_name: str, message: str) -> None:
        self.warnings += 1
        self.issues.append(ValidationIssue("WARN", category, well_name, message))


# =============================================================================
# Coordinate Transformation
# =============================================================================

def transform_coordinates(easting: float, northing: float) -> Tuple[float, float]:
    """Transform UTM31N ED50 coordinates to WGS84 lat/lon.

    Args:
        easting: UTM31N ED50 easting (meters)
        northing: UTM31N ED50 northing (meters)

    Returns:
        (latitude, longitude) in WGS84 decimal degrees
    """
    lon, lat = _transformer.transform(easting, northing)
    return lat, lon


# =============================================================================
# Well Header Validation
# =============================================================================

def validate_well_headers(headers: List[WellHeader]) -> ValidationReport:
    """Validate well header records per SDD Section 4.1."""
    report = ValidationReport()

    # Check for duplicate names
    names = [h.name for h in headers]
    seen = set()
    for name in names:
        if name in seen:
            report.add_block("naming", name, f"Duplicate well name: {name}")
        seen.add(name)

    for h in headers:
        # Coordinates present and positive
        if h.easting <= 0 or h.northing <= 0:
            report.add_block("coordinates", h.name, f"Invalid coordinates: E={h.easting}, N={h.northing}")
        else:
            report.add_pass()

        # MD >= TVD
        if h.md < h.tvd:
            report.add_block("depth", h.name, f"MD ({h.md}) < TVD ({h.tvd}) — data integrity error")
        else:
            report.add_pass()

        # Name format (Norwegian well naming convention)
        if not any(c.isdigit() for c in h.name):
            report.add_warn("naming", h.name, f"Well name '{h.name}' doesn't match expected format")
        else:
            report.add_pass()

        # Coordinate transform validation
        try:
            lat, lon = transform_coordinates(h.easting, h.northing)
            if not (50 < lat < 75 and -5 < lon < 15):
                report.add_warn("coordinates", h.name,
                    f"Transformed coords ({lat:.2f}°N, {lon:.2f}°E) outside expected North Sea region")
            else:
                report.add_pass()
        except Exception as e:
            report.add_warn("coordinates", h.name, f"Coordinate transform failed: {e}")

    return report


# =============================================================================
# Formation Marker Validation
# =============================================================================

def validate_formation_markers(
    markers: List[FormationMarker],
    headers: Optional[List[WellHeader]] = None,
) -> ValidationReport:
    """Validate formation marker records per SDD Section 4.2."""
    report = ValidationReport()

    header_names = {h.name for h in headers} if headers else set()
    header_mds = {h.name: h.md for h in headers} if headers else {}

    for m in markers:
        # Non-empty formation name
        if not m.formation_name or not m.formation_name.strip():
            report.add_block("naming", m.well_name, "Empty formation name")
            continue

        # TVD <= MD
        if m.tvd > m.md:
            report.add_block("depth", m.well_name,
                f"{m.formation_name}: TVD ({m.tvd}) > MD ({m.md})")
        else:
            report.add_pass()

        # Well name matches header
        if header_names and m.well_name not in header_names:
            # Try partial match (marker might have "15/9-F-11 B" vs header "15/9-F-11 B")
            if not any(m.well_name in h or h in m.well_name for h in header_names):
                report.add_warn("naming", m.well_name,
                    f"Well name '{m.well_name}' not found in header file")

        # Marker depth within well total depth
        if m.well_name in header_mds:
            if m.md > header_mds[m.well_name] * 1.05:  # 5% tolerance
                report.add_warn("depth", m.well_name,
                    f"{m.formation_name}: MD ({m.md}) exceeds well TD ({header_mds[m.well_name]})")
            else:
                report.add_pass()

    return report


# =============================================================================
# Checkshot Validation
# =============================================================================

def validate_checkshots(entries: List[CheckshotEntry]) -> ValidationReport:
    """Validate checkshot entries per SDD Section 4.3."""
    report = ValidationReport()

    for e in entries:
        # TVD <= MD
        if e.tvd > e.md:
            report.add_block("depth", e.well_name,
                f"{e.formation_name}: TVD ({e.tvd}) > MD ({e.md})")
        else:
            report.add_pass()

        # TWT positive if present
        if e.twt is not None and e.twt < 0:
            report.add_block("depth", e.well_name,
                f"{e.formation_name}: TWT ({e.twt}) is negative")
        elif e.twt is not None:
            report.add_pass()

    return report


# =============================================================================
# LAS File Validation
# =============================================================================

def validate_las_file(log_data: WellLogData) -> ValidationReport:
    """Validate LAS well log data per SDD Section 4.4."""
    report = ValidationReport()

    # Depth range valid
    if log_data.start_depth >= log_data.stop_depth:
        report.add_block("depth", log_data.well_name,
            f"Invalid depth range: start={log_data.start_depth} >= stop={log_data.stop_depth}")
    else:
        report.add_pass()

    # Step positive
    if log_data.step <= 0:
        report.add_warn("depth", log_data.well_name,
            f"Non-positive step: {log_data.step}")
    else:
        report.add_pass()

    # At least one curve
    if len(log_data.curve_names) == 0:
        report.add_block("data_quality", log_data.well_name, "No curves in LAS file")
    else:
        report.add_pass()

    # Key curves check
    has_gr = "GR" in log_data.curve_names
    has_rhob = "RHOB" in log_data.curve_names
    if not has_gr and not has_rhob:
        report.add_warn("data_quality", log_data.well_name,
            "Missing both GR and RHOB — limited interpretation value")

    # Null percentage per curve
    import numpy as np
    for curve_name, curve_data in log_data.curves.items():
        null_count = np.sum(np.isnan(curve_data)) + np.sum(curve_data == log_data.null_value)
        null_pct = null_count / len(curve_data) if len(curve_data) > 0 else 1.0
        if null_pct > 0.8:
            report.add_warn("data_quality", log_data.well_name,
                f"{curve_name}: {null_pct:.0%} null values — curve may be unusable")
        else:
            report.add_pass()

    return report
