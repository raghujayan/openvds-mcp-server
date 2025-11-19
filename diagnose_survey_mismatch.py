#!/usr/bin/env python3
"""
Diagnostic script to identify survey ID vs file path mismatches in Elasticsearch
"""

import requests
import json

ES_URL = "http://localhost:9200"

def check_survey_consistency():
    """Check for inconsistencies in survey ID resolution"""

    print("=" * 80)
    print("VDS METADATA CONSISTENCY CHECK")
    print("=" * 80)

    # Get all documents
    response = requests.get(
        f"{ES_URL}/vds-metadata/_search",
        params={"size": 5000}
    )

    if response.status_code != 200:
        print(f"ERROR: Failed to query Elasticsearch: {response.status_code}")
        return

    docs = response.json()["hits"]["hits"]
    print(f"\nTotal documents: {len(docs)}\n")

    # Check for mismatches
    mismatches = []
    missing_survey_id = []
    duplicate_basenames = {}

    for doc in docs:
        source = doc["_source"]
        file_path = source.get("file_path", "")
        survey_id = source.get("survey_id", "")

        # Extract basename from file_path
        basename = file_path.split("/")[-1].replace(".vds", "")

        # Check 1: Missing survey_id field
        if not survey_id:
            missing_survey_id.append({
                "file_path": file_path,
                "basename": basename
            })

        # Check 2: Survey ID doesn't match basename
        elif survey_id != basename:
            mismatches.append({
                "file_path": file_path,
                "basename": basename,
                "survey_id": survey_id
            })

        # Check 3: Duplicate basenames (same filename in different paths)
        if basename:
            if basename not in duplicate_basenames:
                duplicate_basenames[basename] = []
            duplicate_basenames[basename].append(file_path)

    # Report findings
    print("\n" + "=" * 80)
    print("ISSUE 1: Missing survey_id field")
    print("=" * 80)
    if missing_survey_id:
        print(f"Found {len(missing_survey_id)} documents without survey_id:")
        for item in missing_survey_id[:10]:
            print(f"  - {item['file_path']}")
        if len(missing_survey_id) > 10:
            print(f"  ... and {len(missing_survey_id) - 10} more")
    else:
        print("✅ All documents have survey_id field")

    print("\n" + "=" * 80)
    print("ISSUE 2: Survey ID vs Basename Mismatch")
    print("=" * 80)
    if mismatches:
        print(f"Found {len(mismatches)} mismatches:")
        for item in mismatches[:10]:
            print(f"\n  File: {item['file_path']}")
            print(f"    Basename: {item['basename']}")
            print(f"    Survey ID: {item['survey_id']}")
        if len(mismatches) > 10:
            print(f"\n  ... and {len(mismatches) - 10} more")
    else:
        print("✅ All survey IDs match file basenames")

    print("\n" + "=" * 80)
    print("ISSUE 3: Duplicate Basenames (Same Filename, Different Paths)")
    print("=" * 80)
    duplicates = {k: v for k, v in duplicate_basenames.items() if len(v) > 1}

    if duplicates:
        print(f"Found {len(duplicates)} basenames with multiple file paths:")
        for basename, paths in list(duplicates.items())[:10]:
            print(f"\n  {basename}.vds:")
            for path in paths:
                print(f"    - {path}")
        if len(duplicates) > 10:
            print(f"\n  ... and {len(duplicates) - 10} more")
    else:
        print("✅ All basenames are unique")

    # Check specific problem case
    print("\n" + "=" * 80)
    print("SPECIFIC CASE: ST10010ZC11_PZ_PSDM_T_MIG-v2")
    print("=" * 80)

    target_basename = "ST10010ZC11_PZ_PSDM_T_MIG-v2"
    matching_docs = [
        doc for doc in docs
        if target_basename in doc["_source"].get("file_path", "")
    ]

    if matching_docs:
        print(f"Found {len(matching_docs)} document(s):")
        for doc in matching_docs:
            source = doc["_source"]
            print(f"\n  File Path: {source.get('file_path')}")
            print(f"  Survey ID: {source.get('survey_id', 'MISSING')}")
            print(f"  Region: {source.get('region', 'N/A')}")
            print(f"  Inline Range: {source.get('axis_descriptors', [{}])[2].get('coordinateMin', 'N/A')} - {source.get('axis_descriptors', [{}])[2].get('coordinateMax', 'N/A')}")
    else:
        print("❌ Document not found in Elasticsearch!")

    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Total documents: {len(docs)}")
    print(f"Missing survey_id: {len(missing_survey_id)}")
    print(f"Survey ID mismatches: {len(mismatches)}")
    print(f"Duplicate basenames: {len(duplicates)}")
    print()

    # Return findings for further analysis
    return {
        "total": len(docs),
        "missing_survey_id": missing_survey_id,
        "mismatches": mismatches,
        "duplicates": duplicates
    }

if __name__ == "__main__":
    check_survey_consistency()
