#!/usr/bin/env python3
"""
Patch Well Coordinates — Add missing SpatialLocation to OSDU well master records.

15/9-F-11 T2 was ingested without coordinates because it's not in
WellHeaderOfficial.txt and its LAS header lacked parseable LATI/LONG.
Since F-11 T2 is a sidetrack from the F-11 platform, its surface location
matches the parent well 15/9-F-11 (58.4417°N, 1.8875°E).

Usage:
    # Dry run — fetch current record, show what would change
    python scripts/patch_well_coordinates.py --dry-run

    # Apply the patch
    python scripts/patch_well_coordinates.py

    # Patch a different well
    python scripts/patch_well_coordinates.py --well "15/9-F-11 T2" --lat 58.4417 --lon 1.8875
"""

import asyncio
import argparse
import json
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.osdu_client import OSDUClient
from app.osdu_auth import AzureADTokenProvider
from app.models.osdu import OSDUSettings

logger = logging.getLogger("patch-well-coordinates")

# Default: F-11 T2 gets parent well F-11's surface location
DEFAULT_WELL = "15/9-F-11 T2"
DEFAULT_LAT = 58.4417   # from 15/9-F-11 (parent well)
DEFAULT_LON = 1.8875    # from 15/9-F-11 (parent well)


def _slugify(name: str) -> str:
    import re
    return re.sub(r"[^a-zA-Z0-9_.-]", "-", name).lower()


def _build_spatial_location(lat: float, lon: float) -> dict:
    """Build OSDU SpatialLocation with GeoJSON FeatureCollection."""
    return {
        "Wgs84Coordinates": {
            "type": "FeatureCollection",
            "features": [{
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [lon, lat],
                },
            }],
        }
    }


async def main():
    parser = argparse.ArgumentParser(description="Patch OSDU well master record with coordinates")
    parser.add_argument("--well", default=DEFAULT_WELL, help=f"Well name (default: {DEFAULT_WELL})")
    parser.add_argument("--lat", type=float, default=DEFAULT_LAT, help=f"Latitude WGS84 (default: {DEFAULT_LAT})")
    parser.add_argument("--lon", type=float, default=DEFAULT_LON, help=f"Longitude WGS84 (default: {DEFAULT_LON})")
    parser.add_argument("--dry-run", action="store_true", help="Show what would change without applying")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    # --- Auth ---
    settings = OSDUSettings()
    profile = settings.get_active_profile()
    if not profile or not profile.has_credentials:
        print("ERROR: No OSDU profile with credentials configured in geoagent-settings.json")
        sys.exit(1)

    provider = AzureADTokenProvider(
        tenant_id=profile.tenant_id,
        client_id=profile.client_id,
        client_secret=profile.client_secret,
    )

    client = OSDUClient(
        base_url=profile.url,
        data_partition_id=profile.data_partition_id,
        token_provider=provider,
    )

    partition = profile.data_partition_id
    slug = _slugify(f"volve-{args.well}")
    record_id = f"{partition}:master-data--Well:{slug}"

    print(f"Well:      {args.well}")
    print(f"Record ID: {record_id}")
    print(f"Coords:    {args.lat}°N, {args.lon}°E")
    print()

    # --- Step 1: Fetch current record ---
    print("Step 1: Fetching current record from OSDU Storage...")
    try:
        record = await client.get_record(record_id)
    except Exception as e:
        print(f"ERROR: Could not fetch record: {e}")
        sys.exit(1)

    data = record.get("data", {})
    current_spatial = data.get("SpatialLocation")
    print(f"  FacilityName:    {data.get('FacilityName', '?')}")
    print(f"  Current spatial: {json.dumps(current_spatial, indent=2) if current_spatial else 'NULL (missing)'}")

    if current_spatial:
        # Extract existing coordinates for comparison
        features = current_spatial.get("Wgs84Coordinates", {}).get("features", [])
        if features:
            coords = features[0].get("geometry", {}).get("coordinates", [])
            if coords:
                print(f"  Existing coords: {coords[1]}°N, {coords[0]}°E")
                print(f"\n  ⚠ Well already has coordinates. Proceeding will overwrite them.")

    # --- Step 2: Build patched record ---
    new_spatial = _build_spatial_location(args.lat, args.lon)
    print(f"\n  New spatial:     {json.dumps(new_spatial, indent=2)}")

    if args.dry_run:
        print("\n✓ DRY RUN — no changes applied.")
        return

    # --- Step 3: Update via Storage Service PUT ---
    print("\nStep 2: Updating record via OSDU Storage Service...")

    # Patch the data field
    data["SpatialLocation"] = new_spatial
    record["data"] = data

    # Storage PUT requires these fields; strip version metadata that would conflict
    for key in ("version", "modifyUser", "modifyDate", "createUser", "createDate", "ancestry", "authority"):
        record.pop(key, None)

    try:
        result = await client.create_records([record])
        print(f"  ✓ Record updated: {result.recordCount} record(s) written")
        if result.recordIds:
            print(f"  Record IDs: {result.recordIds}")
        if result.recordIdVersions:
            print(f"  Versions:   {result.recordIdVersions}")
    except Exception as e:
        print(f"  ✗ Update failed: {e}")
        sys.exit(1)

    # --- Step 4: Verify ---
    print("\nStep 3: Verifying patch...")
    try:
        updated = await client.get_record(record_id)
        updated_spatial = updated.get("data", {}).get("SpatialLocation")
        if updated_spatial:
            features = updated_spatial.get("Wgs84Coordinates", {}).get("features", [])
            if features:
                coords = features[0].get("geometry", {}).get("coordinates", [])
                print(f"  ✓ Verified: {coords[1]}°N, {coords[0]}°E")
            else:
                print("  ⚠ SpatialLocation exists but no features found")
        else:
            print("  ✗ SpatialLocation still missing after update")
    except Exception as e:
        print(f"  ⚠ Verification failed: {e}")

    print("\n✓ Done. Well-seismic tie should now work for this well.")


if __name__ == "__main__":
    asyncio.run(main())
