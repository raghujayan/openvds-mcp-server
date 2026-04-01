"""
Wells API Router

REST endpoints for well location data (Phase 3: Wells on Map).
Fetches wells from OSDU and returns GeoJSON-friendly format for map display.
"""

import logging
from typing import Dict, Any, Optional

from fastapi import APIRouter, HTTPException

from ..osdu_client import get_osdu_client
from .osdu_tools import _extract_well_coordinates

logger = logging.getLogger("wells-api")

router = APIRouter(prefix="/api/wells", tags=["wells"])


@router.get("/geo")
async def get_wells_geo() -> Dict[str, Any]:
    """Return well locations from OSDU for map display.

    Response: {wells: [{id, name, lat, lon}], count: N}
    Wells without coordinates are included with lat: null, lon: null.
    """
    client = get_osdu_client()
    if not client:
        raise HTTPException(
            status_code=503,
            detail="OSDU client not connected. Configure OSDU in Settings first.",
        )

    try:
        result = await client.search(
            kind="osdu:wks:master-data--Well:1.0.0",
            query="*",
            limit=1000,
        )
    except Exception as e:
        logger.error(f"Failed to fetch wells from OSDU: {e}", exc_info=True)
        raise HTTPException(
            status_code=502,
            detail=f"Failed to fetch wells from OSDU: {e}",
        )

    wells = []
    for record in result.results:
        data = record.get("data", {})
        raw_lat, raw_lon = _extract_well_coordinates(data)

        # Defensive type handling at the boundary
        lat: Optional[float] = None
        lon: Optional[float] = None
        if raw_lat is not None and raw_lon is not None:
            try:
                lat = float(raw_lat)
                lon = float(raw_lon)
            except (TypeError, ValueError):
                lat = None
                lon = None

        wells.append({
            "id": record.get("id"),
            "name": data.get("FacilityName"),
            "lat": lat,
            "lon": lon,
        })

    return {"wells": wells, "count": len(wells)}
