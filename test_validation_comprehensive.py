#!/usr/bin/env python3
"""Comprehensive validation test"""
import sys
sys.path.insert(0, '/app/src')
import asyncio
from vds_client import VDSClient

async def test():
    print("=" * 80)
    print("Comprehensive validate_vds_metadata Test")
    print("=" * 80)

    client = VDSClient()
    await client.initialize()

    survey = client.available_surveys[0]
    survey_id = survey.get('file_path')
    
    print(f"\nTesting with: {survey_id}\n")

    # Test 1: Discovery mode
    print("Test 1: Discovery Mode")
    print("-" * 40)
    result = await client.validate_vds_metadata(
        survey_id=survey_id,
        discovery_mode=True
    )
    if 'error' in result:
        print(f"❌ FAILED: {result['error']}")
    else:
        print(f"✅ PASSED")
        print(f"   Mode: {result.get('mode')}")
        print(f"   Fields found: {len(result.get('available_fields', {}))}")
        
    # Test 2: CRS Discovery
    print("\nTest 2: CRS Category Discovery")
    print("-" * 40)
    result = await client.validate_vds_metadata(
        survey_id=survey_id,
        discovery_mode=True,
        validation_type="crs"
    )
    if 'error' in result:
        print(f"❌ FAILED: {result['error']}")
    else:
        print(f"✅ PASSED")
        crs_fields = result.get('available_fields', {})
        print(f"   CRS fields: {len(crs_fields)}")
        for key in list(crs_fields.keys())[:3]:
            val = str(crs_fields[key])[:50]
            print(f"   - {key}: {val}...")

    # Test 3: Dimensions Discovery  
    print("\nTest 3: Dimensions Discovery")
    print("-" * 40)
    result = await client.validate_vds_metadata(
        survey_id=survey_id,
        discovery_mode=True,
        validation_type="dimensions"
    )
    if 'error' in result:
        print(f"❌ FAILED: {result['error']}")
    else:
        print(f"✅ PASSED")
        dims = result.get('available_fields', {})
        print(f"   Dimensions found: {len(dims)}")
        for key, value in list(dims.items())[:2]:
            print(f"   - {key}: {value}")

    # Test 4: Validation Mode (if we can extract sample values)
    print("\nTest 4: Validation Mode")
    print("-" * 40)
    # First get available fields to know what to validate
    disco = await client.validate_vds_metadata(
        survey_id=survey_id,
        discovery_mode=True,
        validation_type="dimensions"
    )
    
    if 'available_fields' in disco and disco['available_fields']:
        # Try to validate with one of the discovered fields
        fields = disco['available_fields']
        print(f"   Using discovered fields for validation test")
        
        # Build a claim from discovered data
        claimed = {}
        for field_name, field_value in list(fields.items())[:1]:
            if isinstance(field_value, dict):
                claimed[field_name.split('.')[-1]] = field_value
        
        if claimed:
            result = await client.validate_vds_metadata(
                survey_id=survey_id,
                claimed_metadata={"dimensions": claimed},
                validation_type="dimensions"
            )
            if 'error' in result:
                print(f"❌ FAILED: {result['error']}")
            else:
                print(f"✅ PASSED")
                print(f"   Overall status: {result.get('overall_status')}")
                print(f"   Validation score: {result.get('validation_score', 'N/A')}")
        else:
            print("   ⚠️  SKIPPED - no suitable fields for validation")
    else:
        print("   ⚠️  SKIPPED - no fields discovered")

    print("\n" + "=" * 80)
    print("All tests completed!")
    print("=" * 80)

asyncio.run(test())
