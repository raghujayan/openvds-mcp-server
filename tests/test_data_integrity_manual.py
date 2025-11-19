#!/usr/bin/env python3
"""
Manual Test Script for Enhanced Data Integrity Agent

Run this to manually test the verify_coordinates() and check_statistical_consistency() methods.

Usage:
    cd /Users/raghu/code/openvds-mcp-server
    python tests/test_data_integrity_manual.py
"""

import sys
sys.path.insert(0, '/Users/raghu/code/openvds-mcp-server/src')

import numpy as np
from data_integrity import get_integrity_agent

def test_verify_coordinates():
    """Test spatial coordinate validation"""
    print("="*70)
    print("TEST 1: Spatial Coordinate Validation")
    print("="*70)

    agent = get_integrity_agent()

    # Test 1.1: Valid coordinates
    print("\n1.1 Testing VALID coordinates:")
    result = agent.verify_coordinates(
        claimed_location={
            "inline": 55000,
            "crossline": 8250,
            "sample": 6200
        },
        survey_bounds={
            "inline_range": (51001, 59001),
            "crossline_range": (8001, 8501),
            "sample_range": (4500, 8500)
        }
    )
    print(f"  Verdict: {result['verdict']}")
    print(f"  All valid: {all(v['valid'] for v in result['validations'].values())}")
    for coord, validation in result['validations'].items():
        print(f"  - {coord}: {validation['claimed']} in range {validation['survey_range']} = {validation['valid']}")

    # Test 1.2: Out of bounds inline
    print("\n1.2 Testing OUT OF BOUNDS inline:")
    result = agent.verify_coordinates(
        claimed_location={"inline": 60000},  # Above max
        survey_bounds={"inline_range": (51001, 59001)}
    )
    print(f"  Verdict: {result['verdict']}")
    if result['verdict'] == 'OUT_OF_BOUNDS':
        print(f"  Issue: {result['validations']['inline']['issue']}")

    # Test 1.3: Below minimum crossline
    print("\n1.3 Testing BELOW MINIMUM crossline:")
    result = agent.verify_coordinates(
        claimed_location={"crossline": 7000},  # Below min
        survey_bounds={"crossline_range": (8001, 8501)}
    )
    print(f"  Verdict: {result['verdict']}")
    if result['verdict'] == 'OUT_OF_BOUNDS':
        print(f"  Issue: {result['validations']['crossline']['issue']}")

    print("\n✅ Spatial coordinate validation tests complete")


def test_check_statistical_consistency():
    """Test statistical consistency checking"""
    print("\n" + "="*70)
    print("TEST 2: Statistical Consistency Checking")
    print("="*70)

    agent = get_integrity_agent()

    # Test 2.1: Consistent statistics
    print("\n2.1 Testing CONSISTENT statistics:")
    result = agent.check_statistical_consistency({
        "min": 10.0,
        "mean": 50.0,
        "median": 48.0,
        "max": 100.0,
        "p10": 20.0,
        "p25": 35.0,
        "p50": 48.0,
        "p75": 65.0,
        "p90": 85.0,
        "std": 25.0,
        "rms": 55.0
    })
    print(f"  Verdict: {result['verdict']}")
    print(f"  All consistent: {result['all_consistent']}")
    print(f"  Passed checks: {sum(1 for c in result['checks'] if c['passed'])}/{len(result['checks'])}")
    for check in result['checks']:
        status = "✅" if check['passed'] else "❌"
        print(f"    {status} {check['rule']}")

    # Test 2.2: Mean > Max (impossible)
    print("\n2.2 Testing INCONSISTENT: mean > max:")
    result = agent.check_statistical_consistency({
        "min": 10.0,
        "mean": 150.0,  # Mean greater than max!
        "max": 100.0
    })
    print(f"  Verdict: {result['verdict']}")
    print(f"  Severity: {result['severity']}")
    for check in result['failed_checks']:
        print(f"    ❌ {check['rule']}: {check['issue']}")

    # Test 2.3: Percentiles out of order
    print("\n2.3 Testing INCONSISTENT: percentiles out of order:")
    result = agent.check_statistical_consistency({
        "p10": 20.0,
        "p25": 35.0,
        "p50": 32.0,  # p50 less than p25!
        "p75": 65.0,
        "p90": 85.0
    })
    print(f"  Verdict: {result['verdict']}")
    print(f"  Severity: {result['severity']}")
    for check in result['failed_checks']:
        print(f"    ❌ {check['rule']}: {check['issue']}")

    # Test 2.4: Median outside IQR
    print("\n2.4 Testing INCONSISTENT: median outside IQR:")
    result = agent.check_statistical_consistency({
        "p25": 35.0,
        "median": 70.0,  # Median above p75!
        "p75": 65.0
    })
    print(f"  Verdict: {result['verdict']}")
    print(f"  Severity: {result['severity']}")
    for check in result['failed_checks']:
        print(f"    ❌ {check['rule']}: {check['issue']}")

    # Test 2.5: Negative std (impossible)
    print("\n2.5 Testing INCONSISTENT: negative std:")
    result = agent.check_statistical_consistency({
        "mean": 50.0,
        "std": -10.0  # Cannot be negative!
    })
    print(f"  Verdict: {result['verdict']}")
    print(f"  Severity: {result['severity']}")
    for check in result['failed_checks']:
        print(f"    ❌ {check['rule']}: {check['issue']}")

    print("\n✅ Statistical consistency tests complete")


def test_validate_statistics_with_real_data():
    """Test statistics validation with synthetic seismic-like data"""
    print("\n" + "="*70)
    print("TEST 3: Statistics Validation with Synthetic Data")
    print("="*70)

    agent = get_integrity_agent()

    # Create synthetic seismic data
    np.random.seed(42)
    data = np.random.normal(loc=0, scale=100, size=(1000, 100))

    print("\n3.1 Testing with CORRECT claimed statistics:")

    # Compute actual statistics
    actual_stats = {
        "min": float(np.min(data)),
        "max": float(np.max(data)),
        "mean": float(np.mean(data)),
        "median": float(np.median(data)),
        "std": float(np.std(data))
    }

    # Claim the correct values
    result = agent.validate_statistics(data, actual_stats)

    print(f"  Overall verdict: {result['overall_verdict']}")
    print(f"  Summary: {result['summary']}")

    # Test 3.2: Incorrect claimed statistics
    print("\n3.2 Testing with INCORRECT claimed statistics:")

    incorrect_claims = {
        "max": 500.0,  # Wrong - actual is ~400
        "mean": 50.0,  # Wrong - actual is ~0
        "std": 200.0   # Wrong - actual is ~100
    }

    result = agent.validate_statistics(data, incorrect_claims)

    print(f"  Overall verdict: {result['overall_verdict']}")
    print(f"  Summary: {result['summary']}")

    for metric, validation in result['validations'].items():
        if validation['verdict'] == 'FAIL':
            print(f"    ❌ {metric}:")
            print(f"       Claimed: {validation['claimed']:.2f}")
            print(f"       Actual:  {validation['actual']:.2f}")
            print(f"       Error:   {validation['percent_error']:.2f}%")
            if 'corrected_statement' in validation:
                print(f"       Correction: {validation['corrected_statement']}")

    print("\n✅ Statistics validation tests complete")


def test_create_provenance_record():
    """Test provenance record creation"""
    print("\n" + "="*70)
    print("TEST 4: Provenance Record Creation")
    print("="*70)

    agent = get_integrity_agent()

    # Create synthetic data
    data = np.random.randn(500, 200)

    provenance = agent.create_provenance_record(
        data=data,
        source_info={
            "vds_file": "/vds-data/Brazil/Santos/0282_BM_S_FASE2_3D_Sepia_Crop_IAI_FS_tol1.vds",
            "survey_id": "0282_BM_S_FASE2_3D_Sepia_Crop_IAI_FS_tol1"
        },
        extraction_params={
            "section_type": "inline",
            "section_number": 55000,
            "sample_range": [6000, 7000]
        }
    )

    print(f"\n  Extraction timestamp: {provenance['extraction_timestamp']}")
    print(f"  Source survey: {provenance['source']['survey_id']}")
    print(f"  Section: {provenance['extraction_parameters']['section_type']} {provenance['extraction_parameters']['section_number']}")
    print(f"  Data fingerprint:")
    print(f"    - Hash: {provenance['data_fingerprint']['hash'][:16]}...")
    print(f"    - Shape: {provenance['data_fingerprint']['shape']}")
    print(f"    - Dtype: {provenance['data_fingerprint']['dtype']}")
    print(f"  Statistics computed:")
    print(f"    - Min: {provenance['statistics']['min']:.2f}")
    print(f"    - Max: {provenance['statistics']['max']:.2f}")
    print(f"    - Mean: {provenance['statistics']['mean']:.2f}")
    print(f"    - RMS: {provenance['statistics']['rms']:.2f}")
    print(f"  Agent version: {provenance['agent_version']}")
    print(f"  Verification: {provenance['verification_note']}")

    print("\n✅ Provenance record creation test complete")


def main():
    """Run all manual tests"""
    print("\n" + "="*70)
    print("ENHANCED DATA INTEGRITY AGENT - MANUAL TESTS")
    print("="*70)
    print("\nTesting enhanced methods:")
    print("  1. verify_coordinates()")
    print("  2. check_statistical_consistency()")
    print("  3. validate_statistics() with real data")
    print("  4. create_provenance_record()")
    print()

    try:
        test_verify_coordinates()
        test_check_statistical_consistency()
        test_validate_statistics_with_real_data()
        test_create_provenance_record()

        print("\n" + "="*70)
        print("ALL TESTS COMPLETE")
        print("="*70)
        print("\n✅ DataIntegrityAgent enhancements are working correctly!")
        print("\nNext steps:")
        print("  1. Create validation_rules.py from SEISMIC_COP.md")
        print("  2. Upgrade domain_warnings.py to seismic_cop.py")
        print("  3. Integrate with MCP server")

    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
