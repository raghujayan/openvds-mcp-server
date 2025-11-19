"""
Comprehensive test suite for enhanced VDS metadata validation features

Tests:
1. Discovery mode - explore metadata without validation
2. WKT parsing - extract EPSG codes from WKT strings
3. Field aliases - find fields using alternative names
4. Fuzzy matching - partial string matches
5. Unit equivalence - semantic unit matching
6. Batch validation - overall scoring
7. Backwards compatibility - existing API still works
"""

import asyncio
import requests
import json
import time
from typing import Dict, Any

# API base URL
BASE_URL = "http://localhost:8000"

# Test VDS file (from backend logs, we know this exists)
TEST_SURVEY = "/vds-data/Brazil/Santos/0282_BM_S_FASE2_3D_Sepia_Crop_IAI_FS_tol1.vds"

# Colors for output
class Colors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    RESET = '\033[0m'
    BOLD = '\033[1m'

def print_header(title: str):
    """Print a formatted test header"""
    print(f"\n{'='*80}")
    print(f"{Colors.BOLD}{Colors.BLUE}{title}{Colors.RESET}")
    print(f"{'='*80}")

def print_result(test_name: str, passed: bool, details: str = ""):
    """Print test result"""
    status = f"{Colors.GREEN}✅ PASS{Colors.RESET}" if passed else f"{Colors.RED}❌ FAIL{Colors.RESET}"
    print(f"\n{status} - {test_name}")
    if details:
        print(f"   {details}")

def call_mcp_tool(tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Call an MCP tool via the REST API"""
    url = f"{BASE_URL}/api/mcp/call-tool"
    payload = {
        "tool_name": tool_name,
        "arguments": arguments
    }

    response = requests.post(url, json=payload)

    if response.status_code != 200:
        raise Exception(f"API call failed: {response.status_code} - {response.text}")

    result = response.json()

    # Extract the actual result from MCP response format
    if "content" in result and isinstance(result["content"], list):
        for content_item in result["content"]:
            if content_item.get("type") == "text":
                return json.loads(content_item["text"])

    return result

def test_1_discovery_mode():
    """Test 1: Discovery mode - explore metadata without validation"""
    print_header("TEST 1: Discovery Mode")

    try:
        # Call with discovery_mode=true
        result = call_mcp_tool("validate_vds_metadata", {
            "survey_id": TEST_SURVEY,
            "discovery_mode": True
        })

        # Check response format
        has_mode = "mode" in result and result["mode"] == "discovery"
        has_fields = "available_fields" in result
        has_suggestions = "suggested_claims" in result

        passed = has_mode and has_fields and has_suggestions

        if passed:
            num_fields = len(result.get("available_fields", {}))
            print_result("Discovery mode returns correct format", True,
                        f"Found {num_fields} available fields")

            # Print sample of available fields
            if has_fields:
                print(f"\n   Sample fields:")
                for key, value in list(result["available_fields"].items())[:5]:
                    print(f"   - {key}: {str(value)[:60]}...")
        else:
            print_result("Discovery mode returns correct format", False,
                        f"Missing fields: mode={has_mode}, fields={has_fields}, suggestions={has_suggestions}")

        return passed

    except Exception as e:
        print_result("Discovery mode", False, f"Exception: {str(e)}")
        return False

def test_2_wkt_parsing():
    """Test 2: WKT parsing - extract EPSG codes from WKT strings"""
    print_header("TEST 2: WKT Parsing")

    try:
        # First discover what CRS metadata is available
        discovery = call_mcp_tool("validate_vds_metadata", {
            "survey_id": TEST_SURVEY,
            "discovery_mode": True,
            "validation_type": "crs"
        })

        print(f"\n   Available CRS fields:")
        for key, value in discovery.get("available_fields", {}).items():
            if "crs" in key.lower() or "wkt" in key.lower() or "epsg" in key.lower():
                print(f"   - {key}: {str(value)[:80]}...")

        # Now validate with WKT parsing enabled
        # Try to validate EPSG code that should be extracted from WKT
        result = call_mcp_tool("validate_vds_metadata", {
            "survey_id": TEST_SURVEY,
            "claimed_metadata": {
                "crs": {
                    "epsg_code": 23031  # Common EPSG for ED50 / UTM zone 31N
                }
            },
            "validation_type": "crs",
            "parse_wkt": True,
            "smart_matching": True
        })

        # Check if WKT parsing was used
        details = result.get("details", {})
        epsg_result = details.get("crs.epsg_code") or details.get("epsg_code")

        if epsg_result:
            source = epsg_result.get("source", "")
            has_wkt_source = "wkt" in source.lower() or "crs" in source.lower()

            print_result("WKT parsing extracts EPSG", has_wkt_source,
                        f"Source: {source}, Status: {epsg_result.get('status')}")
            return has_wkt_source
        else:
            print_result("WKT parsing extracts EPSG", False,
                        "No EPSG field found in validation result")
            print(f"   Available details keys: {list(details.keys())}")
            return False

    except Exception as e:
        print_result("WKT parsing", False, f"Exception: {str(e)}")
        return False

def test_3_field_aliases():
    """Test 3: Field aliases - find fields using alternative names"""
    print_header("TEST 3: Field Aliases")

    try:
        # Use alias "epsg" instead of "epsg_code"
        result = call_mcp_tool("validate_vds_metadata", {
            "survey_id": TEST_SURVEY,
            "claimed_metadata": {
                "crs": {
                    "epsg": 23031  # Using alias instead of epsg_code
                }
            },
            "validation_type": "crs",
            "smart_matching": True
        })

        details = result.get("details", {})
        epsg_result = details.get("crs.epsg") or details.get("epsg")

        if epsg_result:
            # Check if it found the field even though we used an alias
            status = epsg_result.get("status")
            found = status in ["PASS", "PARTIAL", "FAIL"]  # Any status means it found the field

            print_result("Field aliases work", found,
                        f"Alias 'epsg' resolved, status: {status}")
            return found
        else:
            print_result("Field aliases work", False,
                        "Alias 'epsg' not resolved")
            return False

    except Exception as e:
        print_result("Field aliases", False, f"Exception: {str(e)}")
        return False

def test_4_fuzzy_matching():
    """Test 4: Fuzzy matching - partial string matches"""
    print_header("TEST 4: Fuzzy String Matching")

    try:
        # First discover what projection name exists
        discovery = call_mcp_tool("validate_vds_metadata", {
            "survey_id": TEST_SURVEY,
            "discovery_mode": True
        })

        # Try fuzzy match on projection name (with case variation)
        result = call_mcp_tool("validate_vds_metadata", {
            "survey_id": TEST_SURVEY,
            "claimed_metadata": {
                "crs": {
                    "projection_name": "ed50 / utm zone 31n"  # lowercase variation
                }
            },
            "validation_type": "crs",
            "smart_matching": True
        })

        details = result.get("details", {})
        proj_result = (details.get("crs.projection_name") or
                      details.get("projection_name"))

        if proj_result:
            match_type = proj_result.get("match_type", "")
            is_fuzzy = "fuzzy" in match_type.lower() or "case" in match_type.lower()
            confidence = proj_result.get("confidence", 0)

            print_result("Fuzzy matching works", is_fuzzy or confidence > 0,
                        f"Match type: {match_type}, Confidence: {confidence}")
            return is_fuzzy or confidence > 0
        else:
            print_result("Fuzzy matching works", False,
                        "No projection field found")
            return False

    except Exception as e:
        print_result("Fuzzy matching", False, f"Exception: {str(e)}")
        return False

def test_5_unit_equivalence():
    """Test 5: Unit equivalence - semantic unit matching"""
    print_header("TEST 5: Unit Equivalence")

    try:
        # First discover what units exist
        discovery = call_mcp_tool("validate_vds_metadata", {
            "survey_id": TEST_SURVEY,
            "discovery_mode": True
        })

        print(f"\n   Looking for unit fields...")
        for key, value in discovery.get("available_fields", {}).items():
            if "unit" in key.lower():
                print(f"   - {key}: {value}")

        # Try to validate unit with equivalent form
        result = call_mcp_tool("validate_vds_metadata", {
            "survey_id": TEST_SURVEY,
            "claimed_metadata": {
                "import_info": {
                    "sample_unit": "milliseconds"  # Should match "ms"
                }
            },
            "validation_type": "import_info",
            "smart_matching": True
        })

        details = result.get("details", {})
        unit_result = (details.get("import_info.sample_unit") or
                      details.get("sample_unit"))

        if unit_result:
            match_type = unit_result.get("match_type", "")
            is_unit_equiv = "unit" in match_type.lower() or "equivalent" in match_type.lower()
            status = unit_result.get("status")

            print_result("Unit equivalence works", is_unit_equiv or status == "PASS",
                        f"Match type: {match_type}, Status: {status}")
            return is_unit_equiv or status == "PASS"
        else:
            print_result("Unit equivalence works", False,
                        "No unit field found in validation result")
            return False

    except Exception as e:
        print_result("Unit equivalence", False, f"Exception: {str(e)}")
        return False

def test_6_batch_validation():
    """Test 6: Batch validation - overall scoring"""
    print_header("TEST 6: Batch Validation with Scoring")

    try:
        # Validate multiple claims at once
        result = call_mcp_tool("validate_vds_metadata", {
            "survey_id": TEST_SURVEY,
            "claimed_metadata": {
                "crs": {
                    "epsg_code": 23031,
                    "datum": "ED50"
                },
                "dimensions": {
                    "Inline": {"min": 51000, "max": 58000}
                }
            },
            "validation_type": "all",
            "smart_matching": True
        })

        # Check batch validation fields
        has_overall_status = "overall_status" in result
        has_score = "validation_score" in result
        has_counts = all(k in result for k in ["total_claims", "passed", "failed"])
        has_details = "details" in result and len(result["details"]) > 0

        passed = has_overall_status and has_score and has_counts and has_details

        if passed:
            score = result.get("validation_score", 0)
            total = result.get("total_claims", 0)
            passed_count = result.get("passed", 0)

            print_result("Batch validation returns correct format", True,
                        f"Score: {score:.2f}, Passed: {passed_count}/{total}")

            print(f"\n   Batch validation summary:")
            print(f"   - Overall status: {result.get('overall_status')}")
            print(f"   - Validation score: {score:.2f}")
            print(f"   - Total claims: {total}")
            print(f"   - Passed: {passed_count}")
            print(f"   - Failed: {result.get('failed', 0)}")
            print(f"   - Partial: {result.get('partial', 0)}")
        else:
            print_result("Batch validation returns correct format", False,
                        f"Missing: status={has_overall_status}, score={has_score}, counts={has_counts}, details={has_details}")

        return passed

    except Exception as e:
        print_result("Batch validation", False, f"Exception: {str(e)}")
        return False

def test_7_backwards_compatibility():
    """Test 7: Backwards compatibility - old API still works"""
    print_header("TEST 7: Backwards Compatibility")

    try:
        # Call with old API format (no new parameters)
        result = call_mcp_tool("validate_vds_metadata", {
            "survey_id": TEST_SURVEY,
            "claimed_metadata": {
                "dimensions": {
                    "Inline": {"min": 51000}
                }
            },
            "validation_type": "dimensions"
        })

        # Should still return a result (even if format is enhanced)
        has_result = result is not None
        has_survey_id = "survey_id" in result

        passed = has_result and has_survey_id

        print_result("Backwards compatibility maintained", passed,
                    f"Old API call works, has survey_id: {has_survey_id}")

        return passed

    except Exception as e:
        print_result("Backwards compatibility", False, f"Exception: {str(e)}")
        return False

def main():
    """Run all tests"""
    print(f"\n{Colors.BOLD}{Colors.BLUE}╔═══════════════════════════════════════════════════════════════════════════╗{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.BLUE}║   ENHANCED VDS METADATA VALIDATION - COMPREHENSIVE TEST SUITE            ║{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.BLUE}╚═══════════════════════════════════════════════════════════════════════════╝{Colors.RESET}")

    # Check API is available
    print(f"\n{Colors.YELLOW}Checking API availability...{Colors.RESET}")
    try:
        response = requests.get(f"{BASE_URL}/health")
        if response.status_code != 200:
            print(f"{Colors.RED}❌ API not available at {BASE_URL}{Colors.RESET}")
            return False
        print(f"{Colors.GREEN}✅ API is healthy{Colors.RESET}")
    except Exception as e:
        print(f"{Colors.RED}❌ Cannot connect to API: {e}{Colors.RESET}")
        return False

    # Run all tests
    results = {
        "Discovery Mode": test_1_discovery_mode(),
        "WKT Parsing": test_2_wkt_parsing(),
        "Field Aliases": test_3_field_aliases(),
        "Fuzzy Matching": test_4_fuzzy_matching(),
        "Unit Equivalence": test_5_unit_equivalence(),
        "Batch Validation": test_6_batch_validation(),
        "Backwards Compatibility": test_7_backwards_compatibility()
    }

    # Summary
    print_header("TEST SUMMARY")

    total = len(results)
    passed = sum(1 for r in results.values() if r)
    failed = total - passed

    print(f"\n{Colors.BOLD}Results:{Colors.RESET}")
    for test_name, result in results.items():
        status = f"{Colors.GREEN}✅ PASS{Colors.RESET}" if result else f"{Colors.RED}❌ FAIL{Colors.RESET}"
        print(f"  {status} - {test_name}")

    print(f"\n{Colors.BOLD}Overall:{Colors.RESET}")
    print(f"  Total tests: {total}")
    print(f"  {Colors.GREEN}Passed: {passed}{Colors.RESET}")
    print(f"  {Colors.RED}Failed: {failed}{Colors.RESET}")
    print(f"  Success rate: {(passed/total*100):.1f}%")

    if passed == total:
        print(f"\n{Colors.GREEN}{Colors.BOLD}🎉 ALL TESTS PASSED! 🎉{Colors.RESET}")
    elif passed >= total * 0.7:
        print(f"\n{Colors.YELLOW}{Colors.BOLD}⚠️  MOST TESTS PASSED ({passed}/{total}){Colors.RESET}")
    else:
        print(f"\n{Colors.RED}{Colors.BOLD}❌ MULTIPLE TESTS FAILED ({failed}/{total}){Colors.RESET}")

    print(f"\n{'='*80}\n")

    return passed == total

if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
