#!/usr/bin/env python3
"""
CLI script to migrate SDMS datasets to OSDU Search/Storage.

Usage:
    # Dry run (preview only)
    python scripts/migrate_sdms.py --dry-run

    # Migrate all subprojects
    python scripts/migrate_sdms.py

    # Migrate specific subprojects
    python scripts/migrate_sdms.py --subprojects converter demo

    # Migrate with verbose output
    python scripts/migrate_sdms.py -v
"""

import asyncio
import argparse
import logging
import sys
import os

# Add the backend directory to the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.osdu_migration import SDMSMigrator
from app.osdu_client import OSDUClient
from app.osdu_auth import AzureADTokenProvider
from app.models.osdu import OSDUSettings


async def main():
    parser = argparse.ArgumentParser(
        description="Migrate SDMS seismic datasets to OSDU Search/Storage"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Preview migration without creating records"
    )
    parser.add_argument(
        "--subprojects", nargs="+",
        help="Specific subprojects to migrate (default: all)"
    )
    parser.add_argument(
        "--datasets", nargs="+",
        help="Specific dataset names to migrate"
    )
    parser.add_argument(
        "--resume-from", type=str, default=None,
        help="Path to a previous migration manifest to resume from"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Verbose output"
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    # Load OSDU settings from default profile
    settings = OSDUSettings()
    profile = settings.get_active_profile()
    if not profile or not profile.has_credentials:
        print("ERROR: No OSDU profile with credentials configured.")
        print("Set up the ADME profile in Settings > OSDU or geoagent-settings.json")
        sys.exit(1)

    print(f"OSDU Profile: {profile.name}")
    print(f"URL: {profile.url}")
    print(f"Partition: {profile.data_partition_id}")
    print(f"Dry run: {args.dry_run}")
    if args.resume_from:
        print(f"Resuming from: {args.resume_from}")
    print()

    # Create token provider and client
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

    # Test connectivity
    print("Testing OSDU connection...")
    conn = await client.test_connection()
    if not conn.get("connected"):
        print(f"ERROR: Cannot connect to OSDU: {conn.get('message')}")
        sys.exit(1)
    print("Connected to OSDU.\n")

    # Run migration
    migrator = SDMSMigrator(
        client=client,
        partition=profile.data_partition_id,
        dry_run=args.dry_run,
    )

    print("Discovering SDMS datasets...")
    summary = await migrator.run(
        subprojects=args.subprojects,
        dataset_names=args.datasets,
        resume_from=args.resume_from,
    )

    # Print results
    print(f"\n{'=' * 60}")
    print(f"Migration {'Preview' if args.dry_run else 'Complete'}")
    print(f"{'=' * 60}")
    print(f"Discovered: {summary.total_discovered}")
    print(f"Created:    {summary.created}")
    print(f"Skipped:    {summary.skipped}")
    print(f"Failed:     {summary.failed}")

    if args.verbose:
        print(f"\nDetails:")
        for d in summary.details:
            status = "CREATED" if d.success else ("SKIPPED" if d.skipped else "FAILED")
            print(f"  [{status}] {d.name} ({d.subproject}) — {d.message}")

    if summary.failed > 0:
        print(f"\n{summary.failed} failures. Run with -v for details.")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
