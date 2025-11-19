#!/usr/bin/env python3
"""
Test extraction through VDSClient to replicate agent's exact code path
"""
import asyncio
import sys
import os

# Ensure we use the local src
sys.path.insert(0, '/app')
os.chdir('/app')

from src.vds_client import VDSClient
import numpy as np

async def test_extraction():
    print("="*70)
    print("TESTING AGENT'S EXACT CODE PATH via VDSClient")
    print("="*70)

    client = VDSClient()

    # Check if updated code is loaded
    print("\n1. VERIFYING CODE VERSION:")
    has_safe_wait = hasattr(client, '_safe_wait_for_completion')
    has_safe_coord = hasattr(client, '_safe_coordinate_to_index')
    has_max_elements = hasattr(client, 'max_data_elements')

    print(f"   _safe_wait_for_completion: {has_safe_wait}")
    print(f"   _safe_coordinate_to_index: {has_safe_coord}")
    print(f"   max_data_elements: {has_max_elements}")

    if not (has_safe_wait and has_safe_coord):
        print("\n   ❌ OLD CODE LOADED - fixes not present!")
        return

    print("\n   ✅ Updated code is loaded")

    # Find Sepia survey
    print("\n2. FINDING SEPIA SURVEY:")
    surveys = await client.list_surveys()
    sepia = [s for s in surveys if '0282_bm_s_fase2_3d_sepia' in s['id'].lower()]

    if not sepia:
        print("   ❌ Sepia survey not found!")
        return

    survey_id = sepia[0]['id']
    print(f"   Found: {survey_id}")

    # Test inline 55000 (what agent tested)
    print("\n3. EXTRACTING INLINE 55000:")
    result = await client.extract_inline(
        survey_id=survey_id,
        inline_number=55000,
        sample_range=None,
        return_data=True
    )

    if "error" in result:
        print(f"   ❌ ERROR: {result['error']}")
        return

    print(f"   Shape: {result.get('shape')}")

    if "data_summary" in result:
        summary = result["data_summary"]
        amp_range = summary.get('amplitude_range', [0, 0])
        mean_amp = summary.get('mean_amplitude', 0)

        print(f"\n   DATA_SUMMARY from extract_inline:")
        print(f"     Amplitude range: [{amp_range[0]:.2f}, {amp_range[1]:.2f}]")
        print(f"     Mean: {mean_amp:.2f}")
        print(f"     Std: {summary.get('std_amplitude', 0):.2f}")
        print(f"     Null traces: {summary.get('null_traces', 0)}")

        if amp_range[1] > 1e10:
            print(f"\n   🚨 EXTREME VALUES IN DATA_SUMMARY!")
            print(f"   This is the bug - values are corrupted in summary")
        else:
            print(f"\n   ✅ Normal values in summary")

    if "data" in result:
        data = np.array(result["data"])
        print(f"\n   RAW DATA ARRAY:")
        print(f"     Min: {data.min():.2f}")
        print(f"     Max: {data.max():.2f}")
        print(f"     Mean: {data.mean():.2f}")

        if data.max() > 1e10:
            print(f"   🚨 EXTREME VALUES IN RAW DATA!")
        else:
            print(f"   ✅ Normal values in raw data")

    # Test crossline
    print("\n4. EXTRACTING CROSSLINE 8475:")
    result2 = await client.extract_crossline(
        survey_id=survey_id,
        crossline_number=8475,
        sample_range=None,
        return_data=True
    )

    if "error" in result2:
        print(f"   ❌ ERROR: {result2['error']}")
    elif "data_summary" in result2:
        summary2 = result2["data_summary"]
        amp_range2 = summary2.get('amplitude_range', [0, 0])
        mean_amp2 = summary2.get('mean_amplitude', 0)

        print(f"   Amplitude range: [{amp_range2[0]:.2f}, {amp_range2[1]:.2f}]")
        print(f"   Mean: {mean_amp2:.2f}")

        if np.isinf(mean_amp2) or mean_amp2 > 1e10:
            print(f"   🚨 EXTREME/INFINITE VALUES!")
        else:
            print(f"   ✅ Normal values")

    print("\n" + "="*70)

if __name__ == "__main__":
    asyncio.run(test_extraction())
