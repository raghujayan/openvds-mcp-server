#!/usr/bin/env python3
"""
Volve Well Data Loader — Upload Volve well data to OSDU Well DDMS.

Reads well headers, formation markers, checkshots, and LAS files from local
disk and uploads to OSDU Well DDMS v3 + Storage Service.

Usage:
    # Dry run (validate only, no upload)
    python scripts/load_volve_wells.py --dry-run

    # Upload everything
    python scripts/load_volve_wells.py

    # Upload specific wells
    python scripts/load_volve_wells.py --wells "15/9-F-11 B" "15/9-F-1 A"

    # Skip LAS log upload
    python scripts/load_volve_wells.py --skip-logs
"""

import asyncio
import argparse
import json
import logging
import sys
import os
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.well_data_parser import (
    parse_well_headers, parse_formation_markers, parse_checkshots, parse_las_file,
)
from app.well_data_validator import (
    validate_well_headers, validate_formation_markers,
    validate_checkshots, validate_las_file,
    transform_coordinates, ValidationReport,
)
from app.well_ddms_client import (
    WellDDMSClient, WellRecord, WellboreRecord, MarkerSetRecord,
    TrajectoryRecord, WellLogRecord,
)
from app.osdu_auth import AzureADTokenProvider
from app.models.osdu import OSDUSettings

# Paths
VOLVE_BASE = Path("/Volumes/FATSO/VDS/Equinor/Volve")
WELLS_DIR = VOLVE_BASE / "Fault_Well_Repo" / "Wells"
ORIGINAL_WELLS = VOLVE_BASE / "Original Wells"
HEADER_FILE = WELLS_DIR / "Well_Header" / "WellHeaderOfficial.txt"
MARKERS_DIR = WELLS_DIR / "Well_Markers"
CHECKSHOTS_DIR = WELLS_DIR / "Well_Checkshots"
LAS_DIR = ORIGINAL_WELLS / "Well_logs_pr_WELL"

def _discover_petrophysical_las() -> dict:
    """Auto-discover all wells with petrophysical LAS files."""
    targets = {}
    if not LAS_DIR.exists():
        return targets
    for well_dir in sorted(LAS_DIR.iterdir()):
        if not well_dir.is_dir():
            continue
        petro_dir = well_dir / "05.PETROPHYSICAL INTERPRETATION"
        if not petro_dir.exists():
            continue
        # Find the INPUT LAS (has raw curves, not computed output)
        for las_file in petro_dir.glob("*INPUT*.LAS"):
            # Convert folder name to well name: 15_9-F-11 B → 15/9-F-11 B
            well_name = well_dir.name.replace("15_9", "15/9", 1)
            targets[well_name] = las_file
            break
    return targets

# Well name to marker/checkshot filename mapping
WELL_FILE_MAP = {
    "15/9-11": "15_9_11",
    "15/9-17": "15_9_17",
    "15/9-4": "15_9_4",
    "15/9-8": "15_9_8",
    "15/9-A-15": "15_9_A_15",
    "15/9-B-6": "15_9_B_6",
    "15/9-C-2 AH": "15_9_C_2_AH",
    "15/9-F-11 B": "15_9_F_11_B",
}

MANIFEST_DIR = Path(__file__).parent.parent / "migration-manifests"


async def main():
    parser = argparse.ArgumentParser(description="Load Volve well data into OSDU")
    parser.add_argument("--dry-run", action="store_true", help="Validate only")
    parser.add_argument("--wells", nargs="+", help="Specific well names to upload")
    parser.add_argument("--skip-logs", action="store_true", help="Skip LAS log upload")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    print("=" * 60)
    print("Volve Well Data Loader")
    print("=" * 60)

    # Check data availability
    if not HEADER_FILE.exists():
        print("ERROR: FATSO drive not mounted — Volve data not available")
        sys.exit(1)

    # =========================================================================
    # Phase 1: Parse
    # =========================================================================
    print("\nPhase 1: Parsing well data...")

    headers = parse_well_headers(HEADER_FILE)
    print(f"  ✓ {len(headers)} well headers parsed")

    # Filter wells if requested
    if args.wells:
        headers = [h for h in headers if h.name in args.wells]
        print(f"  Filtered to {len(headers)} wells: {[h.name for h in headers]}")

    all_markers = {}
    all_checkshots = {}
    for h in headers:
        file_prefix = WELL_FILE_MAP.get(h.name)
        if file_prefix:
            marker_file = MARKERS_DIR / f"{file_prefix}_Marker.txt"
            checkshot_file = CHECKSHOTS_DIR / f"{file_prefix}_Checkshot.txt"
            if marker_file.exists():
                all_markers[h.name] = parse_formation_markers(marker_file)
            if checkshot_file.exists():
                all_checkshots[h.name] = parse_checkshots(checkshot_file)

    total_markers = sum(len(m) for m in all_markers.values())
    print(f"  ✓ {len(all_markers)} marker files parsed ({total_markers} formation tops)")
    print(f"  ✓ {len(all_checkshots)} checkshot files parsed")

    all_logs = {}
    if not args.skip_logs:
        las_targets = _discover_petrophysical_las()
        print(f"  Found {len(las_targets)} wells with petrophysical LAS")
        for well_name, las_path in las_targets.items():
            if args.wells and well_name not in args.wells:
                continue
            try:
                all_logs[well_name] = parse_las_file(las_path)
                print(f"  ✓ {well_name}: {len(all_logs[well_name].curve_names)} curves")
            except Exception as e:
                print(f"  ⚠ {well_name}: LAS parse error — {e}")

    # =========================================================================
    # Phase 2: Validate
    # =========================================================================
    print("\nPhase 2: Validating...")

    header_report = validate_well_headers(headers)
    print(f"  Headers: {header_report.passed} passed, {header_report.failed} blocked, {header_report.warnings} warnings")

    all_valid = header_report.is_valid
    for well_name, markers in all_markers.items():
        report = validate_formation_markers(markers, headers)
        if not report.is_valid:
            print(f"  ⚠ {well_name} markers: {report.failed} blocked")
            all_valid = False

    for well_name, checkshots in all_checkshots.items():
        report = validate_checkshots(checkshots)
        if not report.is_valid:
            print(f"  ⚠ {well_name} checkshots: {report.failed} blocked")
            all_valid = False

    for well_name, log_data in all_logs.items():
        report = validate_las_file(log_data)
        if not report.is_valid:
            print(f"  ⚠ {well_name} LAS: {report.failed} blocked")
            all_valid = False

    # Coordinate transforms
    print("\n  Coordinate transforms (UTM31N ED50 → WGS84):")
    well_coords = {}
    for h in headers:
        lat, lon = transform_coordinates(h.easting, h.northing)
        well_coords[h.name] = (lat, lon)
        print(f"    {h.name:20s} → {lat:.4f}°N, {lon:.4f}°E")

    if not all_valid:
        print("\n⚠ Validation has BLOCK issues. Review above and fix data before upload.")

    # =========================================================================
    # Phase 3: Summary
    # =========================================================================
    print(f"\nWould create:")
    print(f"  {len(headers)} Well records")
    print(f"  {len(headers)} Wellbore records")
    print(f"  {len(all_markers)} WellboreMarkerSet records ({total_markers} formation tops)")
    print(f"  {len(all_checkshots)} WellboreTrajectory records")
    if not args.skip_logs:
        print(f"  {len(all_logs)} WellLog records")

    if args.dry_run:
        print("\n--- DRY RUN — no records created ---")
        return

    # =========================================================================
    # Phase 4: Upload
    # =========================================================================
    print("\nPhase 4: Uploading to OSDU Well DDMS...")

    settings = OSDUSettings()
    profile = settings.get_active_profile()
    if not profile or not profile.has_credentials:
        print("ERROR: No OSDU profile with credentials configured")
        sys.exit(1)

    provider = AzureADTokenProvider(
        tenant_id=profile.tenant_id,
        client_id=profile.client_id,
        client_secret=profile.client_secret,
    )

    client = WellDDMSClient(
        base_url=profile.url,
        data_partition_id=profile.data_partition_id,
        token_provider=provider,
    )

    partition = profile.data_partition_id
    manifest = {
        "timestamp": datetime.now().isoformat(),
        "status": "in_progress",
        "record_ids": [],
        "details": [],
    }

    # Phase 4.1: Create Wells
    print("\n  Creating wells...")
    well_ids = {}
    for h in headers:
        lat, lon = well_coords[h.name]
        record = WellRecord(
            name=h.name,
            field_name="VOLVE",
            operator="Statoil Petroleum AS",
            latitude=lat,
            longitude=lon,
        )
        try:
            result = await client.create_well(record)
            well_id = result.get("id", record.to_osdu_record(partition)["id"])
            versioned_id = result.get("versioned_id", well_id)
            well_ids[h.name] = versioned_id  # Use versioned ID for child references
            manifest["record_ids"].append(well_id)
            print(f"    ✓ {h.name} → {versioned_id}")
        except Exception as e:
            print(f"    ✗ {h.name}: {e}")

    # Phase 4.2: Create Wellbores
    print("\n  Creating wellbores...")
    wellbore_ids = {}
    for h in headers:
        if h.name not in well_ids:
            continue
        record = WellboreRecord(
            name=h.name,
            well_id=well_ids[h.name],
            total_md=h.md,
            total_tvd=h.tvd,
        )
        try:
            result = await client.create_wellbore(record)
            wb_id = result.get("id", record.to_osdu_record(partition)["id"])
            versioned_wb_id = result.get("versioned_id", wb_id)
            wellbore_ids[h.name] = versioned_wb_id  # Use versioned ID for child references
            manifest["record_ids"].append(wb_id)
            print(f"    ✓ {h.name} → {versioned_wb_id}")
        except Exception as e:
            print(f"    ✗ {h.name}: {e}")

    # Phase 4.3: Create MarkerSets
    print("\n  Creating marker sets...")
    for well_name, markers in all_markers.items():
        if well_name not in wellbore_ids:
            continue
        osdu_markers = [
            {
                "MarkerName": m.formation_name,
                "MarkerMeasuredDepth": m.md,
            }
            for m in markers
        ]
        record = MarkerSetRecord(
            name=f"{well_name} Formation Tops",
            wellbore_id=wellbore_ids[well_name],
            markers=osdu_markers,
        )
        try:
            result = await client.create_marker_set(record)
            ms_id = result.get("id", record.to_osdu_record(partition)["id"])
            manifest["record_ids"].append(ms_id)
            print(f"    ✓ {well_name}: {len(osdu_markers)} markers → {ms_id}")
        except Exception as e:
            print(f"    ✗ {well_name}: {e}")

    # Phase 4.4: Create Trajectories
    print("\n  Creating trajectories...")
    for well_name, checkshots in all_checkshots.items():
        if well_name not in wellbore_ids:
            continue
        mds = [e.md for e in checkshots if e.md > 0]
        record = TrajectoryRecord(
            name=well_name,
            wellbore_id=wellbore_ids[well_name],
            top_md=min(mds) if mds else 0.0,
            bottom_md=max(mds) if mds else 0.0,
        )
        try:
            result = await client.create_trajectory(record)
            traj_id = result.get("id", record.to_osdu_record(partition)["id"])
            manifest["record_ids"].append(traj_id)
            print(f"    ✓ {well_name} → {traj_id}")
        except Exception as e:
            print(f"    ✗ {well_name}: {e}")

    # Phase 4.5: Create WellLogs (metadata only for now)
    if not args.skip_logs:
        print("\n  Creating well log records...")
        for well_name, log_data in all_logs.items():
            # Create well + wellbore on the fly if not in header file
            if well_name not in wellbore_ids:
                print(f"    Creating parent records for {well_name}...")
                try:
                    # Use REAL coordinates from LAS header — never fake
                    from app.well_data_parser import parse_dms_coordinate
                    lat = parse_dms_coordinate(log_data.latitude)
                    lon = parse_dms_coordinate(log_data.longitude)
                    if not lat or not lon:
                        print(f"      ⚠ {well_name}: no coordinates in LAS header — skipping")
                        continue
                    w_record = WellRecord(name=well_name, latitude=lat, longitude=lon)
                    w_result = await client.create_well(w_record)
                    w_id = w_result.get("versioned_id", w_result.get("id"))
                    well_ids[well_name] = w_id
                    manifest["record_ids"].append(w_result.get("id"))

                    wb_record = WellboreRecord(name=well_name, well_id=w_id,
                                                total_md=log_data.stop_depth)
                    wb_result = await client.create_wellbore(wb_record)
                    wb_id = wb_result.get("versioned_id", wb_result.get("id"))
                    wellbore_ids[well_name] = wb_id
                    manifest["record_ids"].append(wb_result.get("id"))
                    print(f"      ✓ {well_name} well + wellbore created")
                except Exception as e:
                    print(f"      ✗ {well_name} parent creation failed: {e}")
                    continue
            # Build Curves metadata — CurveID must match ALL parquet column names including DEPTH
            curves = [{"CurveID": "DEPTH", "Mnemonic": "DEPTH"}]
            curves += [{"CurveID": c, "Mnemonic": c} for c in log_data.curve_names]
            record = WellLogRecord(
                name=well_name,
                wellbore_id=wellbore_ids[well_name],
                top_md=log_data.start_depth,
                bottom_md=log_data.stop_depth,
                curves=curves,
            )
            try:
                result = await client.create_well_log(record)
                log_id = result.get("id", record.to_osdu_record(partition)["id"])
                manifest["record_ids"].append(log_id)
                print(f"    ✓ {well_name}: {len(curves)} curves → {log_id}")

                # Upload bulk curve data as parquet
                import pandas as pd
                import numpy as np
                import io

                data_dict = {"DEPTH": log_data.depth_values}
                for cname in log_data.curve_names:
                    arr = log_data.curves[cname].copy()
                    arr = np.where(arr == log_data.null_value, np.nan, arr)
                    data_dict[cname] = arr

                df = pd.DataFrame(data_dict)
                buf = io.BytesIO()
                df.to_parquet(buf, index=False)
                parquet_bytes = buf.getvalue()

                try:
                    upload_result = await client.upload_log_data(log_id, parquet_bytes)
                    rows = upload_result.get("rowCount", 0)
                    print(f"      ↳ bulk data: {rows} rows, {len(parquet_bytes)/1024:.0f} KB")
                except Exception as e:
                    print(f"      ↳ bulk data upload failed: {e}")
            except Exception as e:
                print(f"    ✗ {well_name}: {e}")

    # Save manifest
    manifest["status"] = "completed"
    manifest["well_count"] = len(well_ids)
    manifest["wellbore_count"] = len(wellbore_ids)
    manifest["total_records"] = len(manifest["record_ids"])
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    manifest_path = MANIFEST_DIR / f"well_upload_{ts}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))

    print(f"\n{'='*60}")
    print(f"Upload Complete")
    print(f"{'='*60}")
    print(f"Wells: {len(well_ids)}")
    print(f"Wellbores: {len(wellbore_ids)}")
    print(f"Total records: {len(manifest['record_ids'])}")
    print(f"Manifest: {manifest_path}")


if __name__ == "__main__":
    asyncio.run(main())
