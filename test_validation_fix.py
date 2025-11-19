#!/usr/bin/env python3
"""
Test script to verify validate_vds_metadata fix
"""
import sys
sys.path.insert(0, '/app/src')

import asyncio
from vds_client import VDSClient

async def test():
    print("=" * 80)
    print("Testing validate_vds_metadata fix")
    print("=" * 80)

    # Initialize client
    print("\n1. Initializing VDS Client...")
    client = VDSClient()
    await client.initialize()

    print(f"   - Available surveys type: {type(client.available_surveys)}")
    print(f"   - Available surveys count: {len(client.available_surveys)}")

    if not client.available_surveys:
        print("   ERROR: No surveys available!")
        return

    # Get first survey for testing
    first_survey = client.available_surveys[0]
    survey_id = first_survey.get('file_path') or first_survey.get('id')

    print(f"\n2. Testing with survey:")
    print(f"   - ID: {first_survey.get('id', 'N/A')}")
    print(f"   - File path: {first_survey.get('file_path', 'N/A')}")
    print(f"   - Survey ID for test: {survey_id}")

    # Test discovery mode
    print(f"\n3. Testing discovery mode...")
    try:
        result = await client.validate_vds_metadata(
            survey_id=survey_id,
            discovery_mode=True
        )

        if 'error' in result:
            print(f"   ❌ FAILED with error: {result['error']}")
            if 'details' in result:
                print(f"   Details: {result['details']}")
        else:
            print(f"   ✅ SUCCESS!")
            print(f"   - Mode: {result.get('mode', 'N/A')}")
            print(f"   - Category: {result.get('category', 'N/A')}")
            print(f"   - Available fields: {len(result.get('available_fields', {}))}")

            # Show some sample fields
            fields = result.get('available_fields', {})
            if fields:
                print(f"\n   Sample fields (first 5):")
                for i, (key, value) in enumerate(list(fields.items())[:5]):
                    val_str = str(value)[:60] + "..." if len(str(value)) > 60 else str(value)
                    print(f"     - {key}: {val_str}")

    except Exception as e:
        print(f"   ❌ EXCEPTION: {e}")
        import traceback
        traceback.print_exc()

    print("\n" + "=" * 80)

if __name__ == "__main__":
    asyncio.run(test())
