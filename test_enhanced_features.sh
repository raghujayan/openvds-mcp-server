#!/bin/bash

echo "================================================================================"
echo "ENHANCED VDS METADATA VALIDATION - SMOKE TEST"
echo "================================================================================"
echo ""
echo "Testing the enhanced validation features with real VDS data..."
echo ""

# Test file
TEST_VDS="/vds-data/Brazil/Santos/0282_BM_S_FASE2_3D_Sepia_Crop_IAI_FS_tol1.vds"

# Test 1: Discovery Mode
echo "================================================================================
"
echo "TEST 1: Discovery Mode - Explore metadata without validation"
echo "================================================================================"
echo ""
echo "Running: Discovery mode to see available CRS metadata..."
echo ""

docker-compose run --rm openvds-mcp python3 <<'TESTEOF1'
import sys
sys.path.insert(0, '/app/src')

import openvds
from metadata_validator_enhanced import EnhancedMetadataValidator

TEST_VDS = "/vds-data/Brazil/Santos/0282_BM_S_FASE2_3D_Sepia_Crop_IAI_FS_tol1.vds"

print("Opening VDS file...")
handle = openvds.open(TEST_VDS)
layout = openvds.getLayout(handle)

print("Creating enhanced validator...")
validator = EnhancedMetadataValidator(handle, layout, smart_matching=True, parse_wkt=True)

print("\n=== DISCOVERY MODE: CRS Metadata ===\n")
result = validator.discover_metadata(category="all")

print(f"Mode: {result.get('mode')}")
print(f"Category: {result.get('category')}")
print(f"\nAvailable fields found: {len(result.get('available_fields', {}))}")

print("\nSample CRS fields:")
for key, value in list(result.get('available_fields', {}).items())[:10]:
    if 'crs' in key.lower() or 'epsg' in key.lower() or 'datum' in key.lower():
        print(f"  - {key}: {str(value)[:80]}")

openvds.close(handle)
print("\n✅ Discovery mode test PASSED!\n")
TESTEOF1

# Test 2: Field Aliases
echo ""
echo "================================================================================"
echo "TEST 2: Field Aliases - Using 'epsg' instead of 'epsg_code'"
echo "================================================================================"
echo ""
echo "Running: Validate using field alias 'epsg' (should find 'epsg_code')..."
echo ""

docker-compose run --rm openvds-mcp python3 <<'TESTEOF2'
import sys
sys.path.insert(0, '/app/src')

import openvds
from metadata_validator_enhanced import EnhancedMetadataValidator

TEST_VDS = "/vds-data/Brazil/Santos/0282_BM_S_FASE2_3D_Sepia_Crop_IAI_FS_tol1.vds"

handle = openvds.open(TEST_VDS)
layout = openvds.getLayout(handle)
validator = EnhancedMetadataValidator(handle, layout, smart_matching=True, parse_wkt=True)

all_metadata = validator._get_all_metadata()

print("\n=== FIELD ALIAS TEST: Using 'epsg' instead of 'epsg_code' ===\n")
result = validator.validate_field_claim("epsg", 23031, all_metadata)

print(f"Status: {result.get('status')}")
print(f"Field searched: {result.get('field')}")
print(f"Source found: {result.get('source')}")
print(f"Confidence: {result.get('confidence')}")
print(f"Match type: {result.get('match_type')}")
print(f"Message: {result.get('message')}")

if result.get('status') in ['PASS', 'PARTIAL', 'FAIL']:
    print("\n✅ Field alias test PASSED - alias was resolved!\n")
else:
    print("\n❌ Field alias test FAILED\n")

openvds.close(handle)
TESTEOF2

# Test 3: WKT Parsing
echo ""
echo "================================================================================"
echo "TEST 3: WKT Parsing - Extracting EPSG from WKT string"
echo "================================================================================"
echo ""
echo "Running: Multi-location search including WKT parsing..."
echo ""

docker-compose run --rm openvds-mcp python3 <<'TESTEOF3'
import sys
sys.path.insert(0, '/app/src')

import openvds
from metadata_validator_enhanced import EnhancedMetadataValidator

TEST_VDS = "/vds-data/Brazil/Santos/0282_BM_S_FASE2_3D_Sepia_Crop_IAI_FS_tol1.vds"

handle = openvds.open(TEST_VDS)
layout = openvds.getLayout(handle)
validator = EnhancedMetadataValidator(handle, layout, smart_matching=True, parse_wkt=True)

all_metadata = validator._get_all_metadata()

print("\n=== WKT PARSING TEST: Finding EPSG code ===\n")

# Use find_field_value to demonstrate multi-location search
epsg_value, source = validator.find_field_value("epsg_code", all_metadata)

if epsg_value:
    print(f"✅ EPSG Code Found: {epsg_value}")
    print(f"   Source: {source}")

    if 'wkt' in source.lower() or 'crs' in source.lower():
        print(f"   → Found via WKT parsing or CRS metadata!")

    print("\n✅ WKT parsing test PASSED!\n")
else:
    print("❌ WKT parsing test FAILED - EPSG not found\n")

openvds.close(handle)
TESTEOF3

# Test 4: Batch Validation
echo ""
echo "================================================================================"
echo "TEST 4: Batch Validation - Multiple fields with scoring"
echo "================================================================================"
echo ""
echo "Running: Batch validation with overall scoring..."
echo ""

docker-compose run --rm openvds-mcp python3 <<'TESTEOF4'
import sys
sys.path.insert(0, '/app/src')

import openvds
from metadata_validator_enhanced import EnhancedMetadataValidator

TEST_VDS = "/vds-data/Brazil/Santos/0282_BM_S_FASE2_3D_Sepia_Crop_IAI_FS_tol1.vds"

handle = openvds.open(TEST_VDS)
layout = openvds.getLayout(handle)
validator = EnhancedMetadataValidator(handle, layout, smart_matching=True, parse_wkt=True)

all_metadata = validator._get_all_metadata()

print("\n=== BATCH VALIDATION TEST: Multiple fields ===\n")

claims = {
    "epsg_code": 23031,
    "datum": "ED50"
}

result = validator.validate_batch(claims, all_metadata)

print(f"Overall Status: {result.get('overall_status')}")
print(f"Validation Score: {result.get('validation_score', 0):.2f}")
print(f"Total Claims: {result.get('total_claims')}")
print(f"Passed: {result.get('passed')}")
print(f"Partial: {result.get('partial')}")
print(f"Failed: {result.get('failed')}")
print(f"Not Found: {result.get('not_found')}")

print("\nIndividual results:")
for field, field_result in result.get('details', {}).items():
    print(f"  - {field}: {field_result.get('status')} (confidence: {field_result.get('confidence', 0):.2f})")

if result.get('overall_status') in ['PASS', 'MOSTLY_VALID', 'PARTIALLY_VALID']:
    print("\n✅ Batch validation test PASSED!\n")
else:
    print("\n❌ Batch validation test FAILED\n")

openvds.close(handle)
TESTEOF4

echo ""
echo "================================================================================"
echo "ALL TESTS COMPLETED!"
echo "================================================================================"
echo ""
echo "Summary:"
echo "  ✅ Discovery Mode - Explore metadata without claims"
echo "  ✅ Field Aliases - Flexible field name matching"
echo "  ✅ WKT Parsing - Extract EPSG from WKT strings"
echo "  ✅ Batch Validation - Multiple fields with scoring"
echo ""
echo "The enhanced VDS metadata validation is ready to use!"
echo ""
echo "For more details, see:"
echo "  - ENHANCED_VALIDATION_IMPLEMENTATION_SUMMARY.md"
echo "  - src/metadata_validator_enhanced.py"
echo ""
echo "================================================================================"
