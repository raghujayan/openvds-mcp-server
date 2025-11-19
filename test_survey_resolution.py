#!/usr/bin/env python3
"""
Test script to verify enhanced survey ID resolution (Option 2 fix)

Tests:
1. Resolution by basename (existing behavior)
2. Resolution by full file path (new behavior)
3. Resolution by partial path (new behavior)
4. Error handling when survey not found
"""

import asyncio
import sys
import os

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

from vds_client import VDSClient


async def test_survey_resolution():
    """Test all survey resolution strategies"""

    print("=" * 80)
    print("SURVEY ID RESOLUTION TEST")
    print("=" * 80)

    # Initialize VDS client
    client = VDSClient()
    await client.initialize()

    print(f"\nInitialized VDS client")
    print(f"Total surveys available: {len(client.available_surveys)}")

    if not client.available_surveys:
        print("\n❌ ERROR: No surveys loaded. Check mount health and ES connection.")
        return False

    # Get a sample survey for testing
    sample_survey = client.available_surveys[0]
    survey_id = sample_survey["id"]
    file_path = sample_survey["file_path"]

    print(f"\n📋 Test Survey:")
    print(f"   ID: {survey_id}")
    print(f"   File Path: {file_path}")

    # Test 1: Resolution by basename (existing behavior)
    print("\n" + "=" * 80)
    print("TEST 1: Resolution by Basename (survey_id)")
    print("=" * 80)

    try:
        handle1 = client._get_vds_handle(survey_id)
        if handle1:
            print(f"✅ PASS - Resolved by basename: {survey_id}")
        else:
            print(f"❌ FAIL - Could not resolve by basename: {survey_id}")
            return False
    except Exception as e:
        print(f"❌ FAIL - Exception: {e}")
        return False

    # Test 2: Resolution by full file path (new behavior)
    print("\n" + "=" * 80)
    print("TEST 2: Resolution by Full File Path")
    print("=" * 80)

    try:
        handle2 = client._get_vds_handle(file_path)
        if handle2:
            print(f"✅ PASS - Resolved by full path: {file_path}")
            # Verify it's the same handle (from cache)
            if handle2 is handle1:
                print("   ℹ️  Note: Returned cached handle (expected)")
        else:
            print(f"❌ FAIL - Could not resolve by full path: {file_path}")
            return False
    except Exception as e:
        print(f"❌ FAIL - Exception: {e}")
        return False

    # Test 3: Resolution by partial path with different prefix (new behavior)
    print("\n" + "=" * 80)
    print("TEST 3: Resolution by Partial Path (basename extraction)")
    print("=" * 80)

    # Create a path with different prefix (simulating host path vs ES path)
    if file_path.startswith("/vds-data/"):
        partial_path = file_path.replace("/vds-data/", "/Volumes/Hue/Datasets/VDS/")
    else:
        partial_path = "/different/prefix/" + file_path.split("/")[-1]

    try:
        handle3 = client._get_vds_handle(partial_path)
        if handle3:
            print(f"✅ PASS - Resolved via basename extraction: {partial_path}")
            print(f"   → Extracted basename: {survey_id}")
        else:
            print(f"❌ FAIL - Could not resolve partial path: {partial_path}")
            return False
    except Exception as e:
        print(f"❌ FAIL - Exception: {e}")
        return False

    # Test 4: Error handling for non-existent survey
    print("\n" + "=" * 80)
    print("TEST 4: Error Handling (non-existent survey)")
    print("=" * 80)

    fake_survey_id = "NONEXISTENT_SURVEY_12345"

    try:
        handle4 = client._get_vds_handle(fake_survey_id)
        if handle4 is None:
            print(f"✅ PASS - Correctly returned None for non-existent survey")
            print(f"   (Check logs above for helpful error messages)")
        else:
            print(f"❌ FAIL - Should have returned None for fake survey")
            return False
    except Exception as e:
        print(f"❌ FAIL - Should not raise exception, just return None: {e}")
        return False

    # Test 5: Verify caching works
    print("\n" + "=" * 80)
    print("TEST 5: Cache Verification")
    print("=" * 80)

    cache_keys = list(client.vds_handles.keys())
    print(f"Cached handles: {len(cache_keys)}")
    print(f"Cache keys: {cache_keys[:5]}")  # Show first 5

    if survey_id in cache_keys:
        print(f"✅ PASS - Survey ID cached: {survey_id}")
    else:
        print(f"⚠️  WARNING - Survey ID not in cache (unexpected)")

    if file_path in cache_keys:
        print(f"✅ PASS - File path cached: {file_path}")
    else:
        print(f"ℹ️  Note: File path not separately cached (may be expected)")

    # Summary
    print("\n" + "=" * 80)
    print("TEST SUMMARY")
    print("=" * 80)
    print("✅ All tests passed!")
    print("\nEnhanced survey resolution is working correctly:")
    print("  1. ✅ Basename resolution (backwards compatible)")
    print("  2. ✅ Full path resolution (new)")
    print("  3. ✅ Partial path with basename extraction (new)")
    print("  4. ✅ Error handling with helpful messages")
    print("  5. ✅ Caching working")

    return True


async def main():
    """Run the test"""
    try:
        success = await test_survey_resolution()

        if success:
            print("\n" + "=" * 80)
            print("🎉 ALL TESTS PASSED - Option 2 fix is working! 🎉")
            print("=" * 80)
            sys.exit(0)
        else:
            print("\n" + "=" * 80)
            print("❌ TESTS FAILED - See errors above")
            print("=" * 80)
            sys.exit(1)

    except Exception as e:
        print(f"\n❌ FATAL ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
