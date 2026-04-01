"""
Well-to-Survey Coordinate Mapping

Maps well XY coordinates (easting/northing) to survey inline/crossline
using VDS CRS metadata: Origin, InlineSpacing, CrosslineSpacing.

The VDS metadata defines an affine transform:
  XY = Origin + IL * InlineSpacing + XL * CrosslineSpacing

Inverting this gives IL/XL from any XY point.
"""

import logging
from dataclasses import dataclass
from typing import Optional, Tuple, Any

import numpy as np

logger = logging.getLogger("well-positioning")


@dataclass
class WellPosition:
    """Result of mapping a well to a survey's inline/crossline grid."""
    inline: float
    crossline: float
    inside_survey: bool


def xy_to_inline_crossline(
    easting: float,
    northing: float,
    origin: Tuple[float, float],
    il_spacing: Tuple[float, float],
    xl_spacing: Tuple[float, float],
    il_range: Tuple[float, float],
    xl_range: Tuple[float, float],
) -> Optional[WellPosition]:
    """Convert XY coordinates to inline/crossline using VDS CRS metadata.

    The VDS stores an affine mapping:
        XY = metadata_origin + IL * il_spacing + XL * xl_spacing

    where metadata_origin is at IL=0, XL=0 (theoretical, not actual data start).

    This function inverts the mapping to find IL, XL for a given XY.

    Args:
        easting: Well easting (in survey CRS units, typically meters)
        northing: Well northing
        origin: VDS metadata origin (at IL=0, XL=0) from SurveyCoordinateSystem/Origin
        il_spacing: Inline spacing vector (dx, dy) from SurveyCoordinateSystem/InlineSpacing
        xl_spacing: Crossline spacing vector (dx, dy) from SurveyCoordinateSystem/CrosslineSpacing
        il_range: (il_min, il_max) from survey axis descriptor
        xl_range: (xl_min, xl_max) from survey axis descriptor

    Returns:
        WellPosition with inline, crossline, and inside_survey flag.
        None if the transform is degenerate (singular matrix).
    """
    # Build the 2x2 system:
    # [easting - origin_x]   = [il_spacing_x  xl_spacing_x] * [IL]
    # [northing - origin_y]    [il_spacing_y  xl_spacing_y]   [XL]
    A = np.array([
        [il_spacing[0], xl_spacing[0]],
        [il_spacing[1], xl_spacing[1]],
    ])

    b = np.array([
        easting - origin[0],
        northing - origin[1],
    ])

    # Check for singular matrix
    det = np.linalg.det(A)
    if abs(det) < 1e-10:
        logger.warning("Degenerate CRS spacing vectors — cannot compute well position")
        return None

    il_xl = np.linalg.solve(A, b)
    il = float(il_xl[0])
    xl = float(il_xl[1])

    inside = (il_range[0] <= il <= il_range[1]) and (xl_range[0] <= xl <= xl_range[1])

    return WellPosition(
        inline=round(il, 1),
        crossline=round(xl, 1),
        inside_survey=inside,
    )


def compute_well_survey_position(
    well_lat: Any,
    well_lon: Any,
    vds_handle: Any,
    crs_extractor: Any = None,
) -> Optional[WellPosition]:
    """Compute a well's inline/crossline position in a survey from lat/lon.

    Full pipeline:
    1. Extract CRS WKT from VDS metadata via crs_extractor
    2. Transform WGS84 (lat/lon) to survey CRS via pyproj
    3. Solve affine transform for IL/XL using VDS origin + spacing vectors
    4. Report inside_survey flag

    Args:
        well_lat: WGS84 latitude (float or string — defensively converted)
        well_lon: WGS84 longitude
        vds_handle: Open VDS handle (openvds handle object)
        crs_extractor: Callable(vds_handle) -> dict with keys:
            origin, inline_spacing, crossline_spacing, crs_wkt.
            If None, uses vds_client.extract_crs_from_vds pattern.

    Returns:
        WellPosition with inline, crossline, inside_survey.
        None if CRS missing, coordinates invalid, or transform fails.
    """
    # Defensive type conversion for coordinates
    try:
        lat = float(well_lat) if well_lat is not None else None
        lon = float(well_lon) if well_lon is not None else None
    except (TypeError, ValueError) as e:
        logger.warning(f"Invalid well coordinates: lat={well_lat}, lon={well_lon}: {e}")
        return None

    if lat is None or lon is None:
        logger.warning("Well has no coordinates (lat or lon is None)")
        return None

    # Extract CRS from VDS metadata
    try:
        if crs_extractor is not None:
            crs = crs_extractor(vds_handle)
        else:
            # Try the standard VDSClient pattern
            import openvds as _ovds
            metadata_keys = {
                'origin': 'SurveyCoordinateSystem/Origin',
                'inline_spacing': 'SurveyCoordinateSystem/InlineSpacing',
                'crossline_spacing': 'SurveyCoordinateSystem/CrosslineSpacing',
                'crs_wkt': 'SurveyCoordinateSystem/CRSWkt',
            }
            layout = _ovds.getLayout(vds_handle)
            crs = {}
            for key, meta_key in metadata_keys.items():
                try:
                    cat, name = meta_key.rsplit('/', 1)
                    val = layout.getMetadataDoubleVector2(cat, name) if 'Spacing' in name or 'Origin' in name \
                        else layout.getMetadataString(cat, name)
                    if hasattr(val, '__len__') and len(val) == 2:
                        crs[key] = (val[0], val[1])
                    else:
                        crs[key] = val
                except Exception:
                    pass
    except Exception as e:
        logger.warning(f"Failed to extract CRS from VDS: {e}")
        return None

    if not crs or 'origin' not in crs or 'inline_spacing' not in crs or 'crossline_spacing' not in crs:
        logger.warning("VDS lacks CRS metadata (origin/spacing) — cannot compute well position")
        return None

    # Transform WGS84 to survey CRS
    try:
        from pyproj import CRS as ProjCRS, Transformer

        # Parse CRS from VDS WKT — never hardcode EPSG
        if crs.get('crs_wkt'):
            survey_crs = ProjCRS.from_wkt(crs['crs_wkt'])
        else:
            logger.warning("VDS has no CRS WKT — cannot transform coordinates")
            return None

        transformer = Transformer.from_crs("EPSG:4326", survey_crs, always_xy=True)
        well_e, well_n = transformer.transform(lon, lat)
    except Exception as e:
        logger.warning(f"Coordinate transform failed: {e}")
        return None

    # Get IL/XL ranges from VDS layout
    try:
        import openvds as _ovds
        layout = _ovds.getLayout(vds_handle)
        il_range = (layout.getAxisDescriptor(2).getCoordinateMin(),
                    layout.getAxisDescriptor(2).getCoordinateMax())
        xl_range = (layout.getAxisDescriptor(1).getCoordinateMin(),
                    layout.getAxisDescriptor(1).getCoordinateMax())
    except Exception as e:
        logger.warning(f"Failed to get axis ranges from VDS: {e}")
        return None

    return xy_to_inline_crossline(
        well_e, well_n,
        crs['origin'], crs['inline_spacing'], crs['crossline_spacing'],
        il_range, xl_range,
    )
