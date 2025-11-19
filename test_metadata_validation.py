"""
Test script for VDS metadata validation

This script tests the new validate_vds_metadata tool with a real VDS file.
"""
import asyncio
import sys
import os

# Add src directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

from vds_client import VDSClient


async def test_metadata_validation():
    """Test metadata validation with a real VDS file"""

    # Initialize client
    client = VDSClient(
        es_client=None,  # We'll use file path directly
        mount_health=None,
        demo_mode=False
    )

    # Test file path from the summary
    test_survey_id = "/Volumes/Hue/Datasets/VDS/Brazil/Santos/0282_BM_S_FASE2_3D_Sepia_Crop_IAI_FS_tol1.vds"

    print("=" * 70)
    print("VDS METADATA VALIDATION TEST")
    print("=" * 70)
    print(f"\nTest file: {test_survey_id}")

    # Test 1: Validate dimensions
    print("\n" + "=" * 70)
    print("TEST 1: Validate Dimension Claims")
    print("=" * 70)

    claimed_dims = {
        "dimensions": {
            "Inline": {"min": 51000, "max": 59001},
            "Crossline": {"min": 8001, "max": 9001},
            "Sample": {"count": 7001}
        }
    }

    result = await client.validate_vds_metadata(
        survey_id=test_survey_id,
        claimed_metadata=claimed_dims,
        validation_type="dimensions"
    )

    print(f"\nOverall Status: {result['overall_status']}")
    print(f"Total Checks: {result['total_checks']}")
    print(f"Passed: {result['passed_checks']}")
    print(f"Failed: {result['failed_checks']}")

    if result['results']:
        print("\nResults:")
        for res in result['results'][:5]:  # Show first 5
            status = "✅" if res.get('valid') else "❌"
            print(f"  {status} {res.get('dimension', '')}/{res.get('field', '')}: {res.get('details', '')}")

    # Test 2: Validate CRS (if available)
    print("\n" + "=" * 70)
    print("TEST 2: Validate CRS Claims")
    print("=" * 70)

    claimed_crs = {
        "crs": {
            "utm_zone": 23,
            "hemisphere": "S",
            "datum": "WGS84"
        }
    }

    result = await client.validate_vds_metadata(
        survey_id=test_survey_id,
        claimed_metadata=claimed_crs,
        validation_type="crs"
    )

    print(f"\nOverall Status: {result['overall_status']}")
    print(f"Total Checks: {result['total_checks']}")

    if result['results']:
        print("\nResults:")
        for res in result['results']:
            status = "✅" if res.get('valid') else "❌"
            print(f"  {status} {res.get('field', '')}: {res.get('details', '')}")
    else:
        print("  No CRS information found in VDS file")

    # Test 3: Validate SEGY header claim
    print("\n" + "=" * 70)
    print("TEST 3: Validate SEGY Header Claims")
    print("=" * 70)

    claimed_segy = {
        "segy_header": {
            "sample_interval": "4000"  # 4ms
        }
    }

    result = await client.validate_vds_metadata(
        survey_id=test_survey_id,
        claimed_metadata=claimed_segy,
        validation_type="segy_header"
    )

    print(f"\nOverall Status: {result['overall_status']}")

    if result['results']:
        for res in result['results']:
            status = "✅" if res.get('valid') else "❌"
            print(f"  {status} {res.get('field', '')}: {res.get('details', '')}")
    else:
        print("  No SEGY header found")

    # Test 4: Validate all types
    print("\n" + "=" * 70)
    print("TEST 4: Validate All Metadata Types")
    print("=" * 70)

    all_claims = {
        "dimensions": {
            "Inline": {"min": 51000}
        },
        "crs": {
            "datum": "WGS84"
        }
    }

    result = await client.validate_vds_metadata(
        survey_id=test_survey_id,
        claimed_metadata=all_claims,
        validation_type="all"
    )

    print(f"\nOverall Status: {result['overall_status']}")
    print(f"Total Checks: {result['total_checks']}")
    print(f"Passed: {result['passed_checks']}")
    print(f"Failed: {result['failed_checks']}")

    print("\n" + "=" * 70)
    print("TESTS COMPLETE")
    print("=" * 70)

    return result


if __name__ == "__main__":
    result = asyncio.run(test_metadata_validation())

    # Exit with error code if any tests failed
    if result['overall_status'] == "FAIL":
        sys.exit(1)
    else:
        sys.exit(0)
