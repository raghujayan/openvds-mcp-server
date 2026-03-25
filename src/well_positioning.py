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
from typing import Optional, Tuple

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
