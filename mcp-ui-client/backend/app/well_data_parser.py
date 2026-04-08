"""
Well Data Parser — Reads Volve well data from Equinor text and LAS files.

Parses:
- Well headers (WellHeaderOfficial.txt) — name, easting, northing, MD, TVD
- Formation markers (*_Marker.txt) — formation name, MD, TVD, TVDSS, TWT, XY
- Checkshots (*_Checkshot.txt) — same format as markers
- LAS 2.0 files — well log curve data (GR, RHOB, DT, etc.)

All parsers return typed dataclasses. No OSDU or network dependencies.
"""

import re
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Any

import numpy as np

logger = logging.getLogger("well-data-parser")


# =============================================================================
# Data Models
# =============================================================================

@dataclass
class WellHeader:
    """Parsed well header record."""
    name: str
    easting: float      # UTM31N ED50
    northing: float     # UTM31N ED50
    md: float           # Total measured depth (m)
    tvd: float          # Total vertical depth (m)


@dataclass
class FormationMarker:
    """Parsed formation top marker."""
    well_name: str
    formation_name: str
    occurrence: int = 1
    md: float = 0.0         # Measured depth (m)
    tvd: float = 0.0        # True vertical depth (m)
    tvdss: float = 0.0      # TVD sub-sea (m, negative below sea level)
    twt: Optional[float] = None  # Two-way time (ms)
    easting: float = 0.0
    northing: float = 0.0


@dataclass
class CheckshotEntry:
    """Parsed checkshot / time-depth entry."""
    well_name: str
    formation_name: str
    md: float = 0.0
    tvd: float = 0.0
    tvdss: float = 0.0
    twt: Optional[float] = None
    easting: float = 0.0
    northing: float = 0.0


@dataclass
class WellLogData:
    """Parsed LAS well log data."""
    well_name: str
    field_name: str = ""
    start_depth: float = 0.0
    stop_depth: float = 0.0
    step: float = 0.0
    null_value: float = -999.25
    depth_unit: str = "M"
    datum_elevation: Optional[float] = None
    latitude: Optional[str] = None
    longitude: Optional[str] = None
    curve_names: List[str] = field(default_factory=list)
    curve_units: Dict[str, str] = field(default_factory=dict)
    depth_values: np.ndarray = field(default_factory=lambda: np.array([]))
    curves: Dict[str, np.ndarray] = field(default_factory=dict)


# =============================================================================
# DMS Coordinate Parser
# =============================================================================

def parse_dms_coordinate(dms_str: Optional[str]) -> Optional[float]:
    """Parse a DMS (degrees minutes seconds) coordinate string to decimal degrees.

    Handles LAS header format: "058 26' 29.960\" N    DMS"

    Returns None if unparseable.
    """
    if not dms_str or not isinstance(dms_str, str):
        return None

    dms_str = dms_str.strip()
    if not dms_str:
        return None

    match = re.match(
        r"(\d+)\s+(\d+)['\u2019]\s*([\d.]+)[\"\"]\s*([NSEW])",
        dms_str,
    )
    if not match:
        return None

    degrees = float(match.group(1))
    minutes = float(match.group(2))
    seconds = float(match.group(3))
    direction = match.group(4)

    decimal = degrees + minutes / 60.0 + seconds / 3600.0
    if direction in ("S", "W"):
        decimal = -decimal

    return decimal


# =============================================================================
# Well Header Parser
# =============================================================================

def parse_well_headers(file_path: Path) -> List[WellHeader]:
    """Parse WellHeaderOfficial.txt — tab/whitespace-delimited.

    Format: Name  Easting  Northing  MD  TVD
    """
    headers = []
    with open(file_path, "r") as f:
        lines = f.readlines()

    for line in lines[1:]:  # skip header row
        line = line.strip()
        if not line:
            continue

        # Split on tabs first, fall back to multi-space
        parts = re.split(r"\t+", line)
        if len(parts) < 5:
            parts = re.split(r"\s{2,}", line.strip())

        if len(parts) < 5:
            logger.warning(f"Skipping malformed header line: {line[:60]}")
            continue

        name = parts[0].strip()
        try:
            easting = float(parts[1].strip())
            northing = float(parts[2].strip())
            md = float(parts[3].strip())
            tvd = float(parts[4].strip())
        except (ValueError, IndexError) as e:
            logger.warning(f"Skipping unparseable header line: {line[:60]} ({e})")
            continue

        headers.append(WellHeader(
            name=name,
            easting=easting,
            northing=northing,
            md=md,
            tvd=tvd,
        ))

    logger.info(f"Parsed {len(headers)} well headers from {file_path.name}")
    return headers


# =============================================================================
# Formation Marker / Checkshot Parser
# =============================================================================

def _parse_marker_line(line: str) -> Optional[Dict[str, Any]]:
    """Parse a single marker/checkshot line.

    Format is fixed-width:
      Cols 2-4: Country (NO)
      Cols 5-26: Well name
      Cols 27-67: Formation name
      Cols 68+: occurrence, [flags], MD, TVD, TVDSS, [TWT], Easting, Northing, Status

    Numeric fields parsed by extracting all floats from the tail.
    """
    if len(line.strip()) < 70:
        return None

    # Extract text fields from fixed positions
    well_name = line[3:27].strip()
    # Clean "O " prefix from well name if present (country code "NO" bleeds)
    if well_name.startswith("O "):
        well_name = well_name[2:]

    formation = line[27:68].strip()
    if not formation:
        return None

    # Extract all numbers from position 68 onward
    tail = line[68:]
    all_nums = re.findall(r"-?\d+\.?\d*", tail)

    if len(all_nums) < 3:
        return None

    # The last element is status text (STAT), skip if not numeric
    nums = []
    for n in all_nums:
        try:
            nums.append(float(n))
        except ValueError:
            pass

    if len(nums) < 3:
        return None

    # Easting/Northing are the last two large numbers (>10000)
    # Working backwards: Northing, Easting, then the depth fields
    easting = 0.0
    northing = 0.0
    depth_nums = nums[:]

    # Find easting/northing — they're >100000 (UTM coords)
    large_nums = [(i, n) for i, n in enumerate(nums) if abs(n) > 100000]
    if len(large_nums) >= 2:
        # Last two large numbers are easting, northing
        east_idx = large_nums[-2][0]
        north_idx = large_nums[-1][0]
        easting = large_nums[-2][1]
        northing = large_nums[-1][1]
        # Depth numbers are everything before easting
        depth_nums = nums[:east_idx]

    # First number might be occurrence (integer 1-9)
    occurrence = 1
    if depth_nums and depth_nums[0] == int(depth_nums[0]) and 1 <= depth_nums[0] <= 20:
        occurrence = int(depth_nums[0])
        depth_nums = depth_nums[1:]

    # Remaining depth_nums: MD, TVD, TVDSS, [TWT]
    md = depth_nums[0] if len(depth_nums) > 0 else 0.0
    tvd = depth_nums[1] if len(depth_nums) > 1 else 0.0
    tvdss = depth_nums[2] if len(depth_nums) > 2 else 0.0
    twt = depth_nums[3] if len(depth_nums) > 3 else None

    return {
        "well_name": well_name,
        "formation_name": formation,
        "occurrence": occurrence,
        "md": md,
        "tvd": tvd,
        "tvdss": tvdss,
        "twt": twt,
        "easting": easting,
        "northing": northing,
    }


def parse_formation_markers(file_path: Path) -> List[FormationMarker]:
    """Parse a formation marker file (*_Marker.txt)."""
    markers = []
    with open(file_path, "r") as f:
        for line in f:
            parsed = _parse_marker_line(line)
            if parsed:
                markers.append(FormationMarker(**parsed))

    logger.info(f"Parsed {len(markers)} markers from {file_path.name}")
    return markers


def parse_checkshots(file_path: Path) -> List[CheckshotEntry]:
    """Parse a checkshot file (*_Checkshot.txt). Same format as markers."""
    entries = []
    with open(file_path, "r") as f:
        for line in f:
            parsed = _parse_marker_line(line)
            if parsed:
                parsed.pop("occurrence", None)  # CheckshotEntry doesn't have occurrence
                entries.append(CheckshotEntry(**parsed))

    logger.info(f"Parsed {len(entries)} checkshot entries from {file_path.name}")
    return entries


# =============================================================================
# LAS File Parser
# =============================================================================

def parse_las_file(file_path: Path) -> WellLogData:
    """Parse a LAS 2.0 well log file using lasio.

    Returns WellLogData with curve arrays as numpy arrays.
    """
    import lasio

    las = lasio.read(str(file_path))

    well_name = las.well.WELL.value if hasattr(las.well, "WELL") else ""
    field_name = las.well.FLD.value if hasattr(las.well, "FLD") else ""
    start_depth = float(las.well.STRT.value) if hasattr(las.well, "STRT") else 0.0
    stop_depth = float(las.well.STOP.value) if hasattr(las.well, "STOP") else 0.0
    step = float(las.well.STEP.value) if hasattr(las.well, "STEP") else 0.0
    null_value = float(las.well.NULL.value) if hasattr(las.well, "NULL") else -999.25

    datum_elevation = None
    if hasattr(las.well, "EDF"):
        try:
            datum_elevation = float(las.well.EDF.value)
        except (ValueError, TypeError):
            pass

    latitude = None
    longitude = None
    if hasattr(las.well, "LATI"):
        latitude = str(las.well.LATI.value)
    if hasattr(las.well, "LONG"):
        longitude = str(las.well.LONG.value)

    # Extract curve names (excluding DEPTH/DEPT)
    curve_names = []
    curve_units = {}
    curves = {}
    depth_values = np.array([])

    for curve in las.curves:
        if curve.mnemonic.upper() in ("DEPTH", "DEPT"):
            depth_values = curve.data.copy()
        else:
            curve_names.append(curve.mnemonic)
            curve_units[curve.mnemonic] = curve.unit
            curves[curve.mnemonic] = curve.data.copy()

    return WellLogData(
        well_name=well_name,
        field_name=field_name,
        start_depth=start_depth,
        stop_depth=stop_depth,
        step=step,
        null_value=null_value,
        depth_unit=las.well.STRT.unit if hasattr(las.well, "STRT") else "M",
        datum_elevation=datum_elevation,
        latitude=latitude,
        longitude=longitude,
        curve_names=curve_names,
        curve_units=curve_units,
        depth_values=depth_values,
        curves=curves,
    )


# =============================================================================
# Multi-LAS Curve Merger
# =============================================================================

def merge_las_curves(primary: WellLogData, *others: WellLogData) -> WellLogData:
    """Merge curves from multiple LAS files for the same well.

    The primary WellLogData provides the base metadata (well name, coordinates,
    depth range). Curves from `others` are added if they don't already exist
    in the primary. When depth grids differ, secondary curves are resampled
    (linearly interpolated) onto the primary's depth grid.

    Args:
        primary: Primary WellLogData (e.g., petrophysical interpretation).
        *others: Additional WellLogData objects (e.g., wireline, composite).

    Returns:
        Merged WellLogData with union of all curves on the primary depth grid.
    """
    if not others:
        return primary

    merged_curves = dict(primary.curves)
    merged_names = list(primary.curve_names)
    merged_units = dict(primary.curve_units)
    primary_depth = primary.depth_values

    if len(primary_depth) < 2:
        return primary

    for other in others:
        if len(other.depth_values) < 2:
            continue

        for cname in other.curve_names:
            if cname in merged_curves:
                # Primary already has this curve — skip (primary takes priority)
                continue

            other_values = other.curves.get(cname)
            if other_values is None:
                continue

            # Replace null values with NaN before interpolation
            other_clean = np.where(
                other_values == other.null_value, np.nan, other_values
            ).astype(np.float64)

            # Resample onto primary depth grid
            # Only interpolate within the secondary's depth range;
            # outside that range, fill with NaN.
            other_depth = other.depth_values.astype(np.float64)
            resampled = np.full(len(primary_depth), np.nan)

            # Find overlapping range
            overlap_mask = (
                (primary_depth >= other_depth.min()) &
                (primary_depth <= other_depth.max())
            )
            if overlap_mask.sum() < 2:
                continue

            # Build interpolation from non-NaN values only
            valid = ~np.isnan(other_clean)
            if valid.sum() < 2:
                continue

            resampled[overlap_mask] = np.interp(
                primary_depth[overlap_mask],
                other_depth[valid],
                other_clean[valid],
            )

            merged_curves[cname] = resampled
            merged_names.append(cname)
            if cname in other.curve_units:
                merged_units[cname] = other.curve_units[cname]

    return WellLogData(
        well_name=primary.well_name,
        field_name=primary.field_name,
        start_depth=primary.start_depth,
        stop_depth=primary.stop_depth,
        step=primary.step,
        null_value=primary.null_value,
        depth_unit=primary.depth_unit,
        datum_elevation=primary.datum_elevation,
        latitude=primary.latitude,
        longitude=primary.longitude,
        curve_names=merged_names,
        curve_units=merged_units,
        depth_values=primary_depth,
        curves=merged_curves,
    )
