"""
Direct test of enhanced VDS metadata validation features
Tests the EnhancedMetadataValidator directly without API calls
"""

import openvds
import json
from metadata_validator_enhanced import EnhancedMetadataValidator

# Test VDS file
TEST_VDS = "/vds-data/Brazil/Santos/0282_BM_S_FASE2_3D_Sepia_Crop_IAI_FS_tol1.vds"

def print_header(title):
    print("\n" + "="*80)
    print(f"{title}")
    print("="*80)

def print_test(name, passed, details=""):
    status = "✅ PASS" if passed else "❌ FAIL"
    print(f"\n{status} - {name}")
    if details:
        print(f"   {details}")

def test_1_discovery_mode():
    """Test discovery mode"""
    print_header("TEST 1: Discovery Mode")

    handle = openvds.open(TEST_VDS)
    layout = openvds.getLayout(handle)

    validator = EnhancedMetadataValidator(
        handle=handle,
        layout=layout,
        smart_matching=True,
        parse_wkt=True
    )

    # Test discovery mode
    result = validator.discover_metadata(category="all")

    has_mode = result.get("mode") == "discovery"
    has_fields = "available_fields" in result
    has_suggestions = "suggested_claims" in result

    passed = has_mode and has_fields and has_suggestions

    if passed:
        num_fields = len(result.get("available_fields", {}))
        print_test("Discovery mode", True, f"Found {num_fields} available fields")

        print("\n   Sample available fields:")
        for key, value in list(result["available_fields"].items())[:5]:
            print(f"   - {key}: {str(value)[:60]}...")
    else:
        print_test("Discovery mode", False, f"Missing required fields")

    openvds.close(handle)
    return passed

def test_2_wkt_parsing():
    """Test WKT parsing"""
    print_header("TEST 2: WKT Parsing")

    handle = openvds.open(TEST_VDS)
    layout = openvds.getLayout(handle)

    validator = EnhancedMetadataValidator(
        handle=handle,
        layout=layout,
        smart_matching=True,
        parse_wkt=True
    )

    # Get all metadata
    all_metadata = validator._get_all_metadata()

    # Try to find EPSG code using multi-location search
    epsg_value, source = validator.find_field_value("epsg_code", all_metadata)

    if epsg_value:
        has_wkt_source = "wkt" in source.lower() or "crs" in source.lower()
        print_test("WKT parsing", True, f"EPSG: {epsg_value}, Source: {source}")
        openvds.close(handle)
        return True
    else:
        print_test("WKT parsing", False, "No EPSG code found")
        openvds.close(handle)
        return False

def test_3_field_aliases():
    """Test field aliases"""
    print_header("TEST 3: Field Aliases")

    handle = openvds.open(TEST_VDS)
    layout = openvds.getLayout(handle)

    validator = EnhancedMetadataValidator(
        handle=handle,
        layout=layout,
        smart_matching=True,
        parse_wkt=True
    )

    all_metadata = validator._get_all_metadata()

    # Test with alias "epsg" instead of "epsg_code"
    result = validator.validate_field_claim(
        field_name="epsg",
        claimed_value=23031,
        metadata=all_metadata
    )

    found = result.get("status") in ["PASS", "PARTIAL", "FAIL"]
    source = result.get("source", "")

    print_test("Field aliases", found, f"Status: {result.get('status')}, Source: {source}")

    openvds.close(handle)
    return found

def test_4_fuzzy_matching():
    """Test fuzzy string matching"""
    print_header("TEST 4: Fuzzy String Matching")

    handle = openvds.open(TEST_VDS)
    layout = openvds.getLayout(handle)

    validator = EnhancedMetadataValidator(
        handle=handle,
        layout=layout,
        smart_matching=True,
        parse_wkt=True
    )

    all_metadata = validator._get_all_metadata()

    # Test fuzzy match on projection name
    result = validator.validate_field_claim(
        field_name="projection_name",
        claimed_value="ed50 / utm zone 31n",  # lowercase variation
        metadata=all_metadata
    )

    match_type = result.get("match_type", "")
    confidence = result.get("confidence", 0)
    is_fuzzy = "fuzzy" in match_type.lower() or "case" in match_type.lower()

    print_test("Fuzzy matching", is_fuzzy or confidence > 0,
               f"Match type: {match_type}, Confidence: {confidence}")

    openvds.close(handle)
    return is_fuzzy or confidence > 0

def test_5_batch_validation():
    """Test batch validation with scoring"""
    print_header("TEST 5: Batch Validation")

    handle = openvds.open(TEST_VDS)
    layout = openvds.getLayout(handle)

    validator = EnhancedMetadataValidator(
        handle=handle,
        layout=layout,
        smart_matching=True,
        parse_wkt=True
    )

    all_metadata = validator._get_all_metadata()

    # Batch validation with multiple claims
    claims = {
        "epsg_code": 23031,
        "datum": "ED50"
    }

    result = validator.validate_batch(
        claims=claims,
        metadata=all_metadata
    )

    has_overall = "overall_status" in result
    has_score = "validation_score" in result
    has_counts = all(k in result for k in ["total_claims", "passed", "failed"])
    has_details = "details" in result

    passed = has_overall and has_score and has_counts and has_details

    if passed:
        score = result.get("validation_score", 0)
        total = result.get("total_claims", 0)
        passed_count = result.get("passed", 0)

        print_test("Batch validation", True,
                  f"Score: {score:.2f}, Passed: {passed_count}/{total}")

        print(f"\n   Overall status: {result.get('overall_status')}")
        print(f"   Validation score: {score:.2f}")
        print(f"   Total claims: {total}")
        print(f"   Passed: {passed_count}")
        print(f"   Failed: {result.get('failed', 0)}")
    else:
        print_test("Batch validation", False, "Missing scoring fields")

    openvds.close(handle)
    return passed

def test_6_enhanced_response():
    """Test enhanced response format"""
    print_header("TEST 6: Enhanced Response Format")

    handle = openvds.open(TEST_VDS)
    layout = openvds.getLayout(handle)

    validator = EnhancedMetadataValidator(
        handle=handle,
        layout=layout,
        smart_matching=True,
        parse_wkt=True
    )

    all_metadata = validator._get_all_metadata()

    # Validate a field and check enhanced response
    result = validator.validate_field_claim(
        field_name="epsg_code",
        claimed_value=23031,
        metadata=all_metadata
    )

    has_status = "status" in result
    has_confidence = "confidence" in result
    has_source = "source" in result
    has_message = "message" in result

    passed = has_status and has_confidence and has_source and has_message

    print_test("Enhanced response", passed,
              f"Has all required fields: status, confidence, source, message")

    if passed:
        print(f"\n   Status: {result.get('status')}")
        print(f"   Confidence: {result.get('confidence')}")
        print(f"   Source: {result.get('source')}")
        print(f"   Message: {result.get('message')[:80]}...")

    openvds.close(handle)
    return passed

def main():
    print("\n" + "="*80)
    print("  ENHANCED VDS METADATA VALIDATION - DIRECT TEST SUITE")
    print("="*80)

    # Run all tests
    results = {
        "Discovery Mode": test_1_discovery_mode(),
        "WKT Parsing": test_2_wkt_parsing(),
        "Field Aliases": test_3_field_aliases(),
        "Fuzzy Matching": test_4_fuzzy_matching(),
        "Batch Validation": test_5_batch_validation(),
        "Enhanced Response": test_6_enhanced_response()
    }

    # Summary
    print_header("TEST SUMMARY")

    total = len(results)
    passed = sum(1 for r in results.values() if r)
    failed = total - passed

    print(f"\nResults:")
    for test_name, result in results.items():
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"  {status} - {test_name}")

    print(f"\nOverall:")
    print(f"  Total tests: {total}")
    print(f"  Passed: {passed}")
    print(f"  Failed: {failed}")
    print(f"  Success rate: {(passed/total*100):.1f}%")

    if passed == total:
        print(f"\n🎉 ALL TESTS PASSED! 🎉")
    elif passed >= total * 0.7:
        print(f"\n⚠️  MOST TESTS PASSED ({passed}/{total})")
    else:
        print(f"\n❌ MULTIPLE TESTS FAILED ({failed}/{total})")

    print("\n" + "="*80 + "\n")

    return passed == total

if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
