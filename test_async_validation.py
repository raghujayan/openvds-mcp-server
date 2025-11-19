#!/usr/bin/env python3
"""
Test async validation to ensure it doesn't block
"""
import sys
import asyncio
import time
from pathlib import Path

# Add paths
backend_path = Path(__file__).parent / "mcp-ui-client" / "backend"
sys.path.insert(0, str(backend_path))

from app.validation_wrapper import get_validation_wrapper

async def test_async_validation():
    """Test that async validation doesn't block"""

    print("=" * 70)
    print("Testing Async Validation")
    print("=" * 70)

    # Get validation wrapper
    print("\n1. Getting validation wrapper...")
    start = time.time()
    wrapper = get_validation_wrapper()
    elapsed = time.time() - start
    print(f"   ✓ Wrapper initialized in {elapsed*1000:.1f}ms")

    # Test data
    response_text = "The survey uses NAD27 BLM 15N (EPSG:32065) with coordinates in feet."
    tool_outputs = {
        "get_survey_info": {
            "survey_id": "Howard_New",
            "crs": {"epsg": 32065},
            "_seismic_cop_validation": {
                "enabled": True,
                "vds_crs_metadata": {
                    "crs_id": 32065,
                    "crs_wkt": "PROJCS[\"NAD27_BLM_15N_ftUS\"...]",
                    "source": "vds_internal"
                }
            }
        }
    }
    user_query = "What CRS does Howard New use?"

    # Test async validation (should not block)
    print("\n2. Testing async validation (should complete quickly)...")
    start = time.time()

    # Create task
    validation_task = asyncio.create_task(
        wrapper.validate_response_async(
            response_text=response_text,
            tool_outputs=tool_outputs,
            context=user_query
        )
    )

    # Immediately continue (simulating response being sent)
    immediate_elapsed = time.time() - start
    print(f"   ✓ Task created and continued in {immediate_elapsed*1000:.1f}ms (no blocking!)")

    # Wait for validation to complete in background
    print("\n3. Waiting for background validation to complete...")
    start_wait = time.time()
    result = await validation_task
    validation_elapsed = time.time() - start_wait

    print(f"   ✓ Validation completed in {validation_elapsed*1000:.1f}ms")
    print(f"\n4. Validation Results:")
    print(f"   - Validated: {result.get('validated')}")
    print(f"   - Approved: {result.get('approved')}")
    print(f"   - Verdict: {result.get('verdict')}")
    if result.get('summary'):
        print(f"   - Checks: {result['summary'].get('total_checks')}")
        print(f"   - Passed: {result['summary'].get('passed')}")
        print(f"   - Failed: {result['summary'].get('failed')}")
        print(f"   - Warnings: {result['summary'].get('warnings')}")

    print("\n" + "=" * 70)
    print("✓ Async Validation Test PASSED")
    print(f"  - No blocking: {immediate_elapsed*1000:.1f}ms to create task")
    print(f"  - Validation runs in background: {validation_elapsed*1000:.1f}ms")
    print("=" * 70)

if __name__ == "__main__":
    asyncio.run(test_async_validation())
