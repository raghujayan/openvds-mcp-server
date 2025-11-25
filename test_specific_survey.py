#!/usr/bin/env python3
"""
Test validate_vds_metadata with specific survey ID
"""
import sys
sys.path.insert(0, '/app/src')

import asyncio
from vds_client import VDSClient

async def test():
    print("=" * 80)
    print("Testing validate_vds_metadata with ST10010ZDC12-PZ-PSDM-KIRCH-FULL-T")
    print("=" * 80)

    # Initialize client
    print("\n1. Initializing VDS Client...")
    client = VDSClient()
    await client.initialize()

    survey_id = "ST10010ZDC12-PZ-PSDM-KIRCH-FULL-T"

    print(f"\n2. Testing discovery mode with survey: {survey_id}")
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
                print(f"\n   Sample fields (first 10):")
                for i, (key, value) in enumerate(list(fields.items())[:10]):
                    val_str = str(value)[:80] + "..." if len(str(value)) > 80 else str(value)
                    print(f"     - {key}: {val_str}")

    except Exception as e:
        print(f"   ❌ EXCEPTION: {e}")
        import traceback
        traceback.print_exc()

    print("\n" + "=" * 80)

if __name__ == "__main__":
    asyncio.run(test())
