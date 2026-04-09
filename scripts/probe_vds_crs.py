#!/usr/bin/env python3
"""Probe VDS files for CRS metadata keys."""
import sys
import os

# License
os.environ.setdefault("HUE_LICENSE_FILE", "5053@license.cloud.bluware.com")

import openvds

SDMS_URL = "https://bluwareadme.energy.azure.com/seistore-svc/api/v3"

# Get token from environment or first argument
TOKEN = os.environ.get("OSDU_TOKEN") or (sys.argv[1] if len(sys.argv) > 1 else None)
if not TOKEN:
    print("Set OSDU_TOKEN env var or pass token as first argument")
    sys.exit(1)

CONNECTION = f"SdAuthorityUrl={SDMS_URL};SdApiKey=geoagent;SdToken={TOKEN}"

SURVEYS = [
    "sd://opendes/converter/VolveCompressedWithCRS",
    "sd://opendes/demo/ST0202R08_PZ_PSDM_FULL_OFFSET_PP_TIME.MIG_FIN.POST_STACK.3D.JS-017534",
]

CRS_KEYS = [
    ("SurveyCoordinateSystem", "CRSWkt", "string"),
    ("SurveyCoordinateSystem", "Origin", "dvec2"),
    ("SurveyCoordinateSystem", "InlineSpacing", "dvec2"),
    ("SurveyCoordinateSystem", "CrosslineSpacing", "dvec2"),
    ("ShellCRS", "CRSID", "int"),
    ("ShellCRS", "CRSMapUnits", "string"),
]

for survey_url in SURVEYS:
    print(f"\n{'='*60}")
    print(f"Survey: {survey_url}")
    print(f"{'='*60}")
    try:
        handle = openvds.open(survey_url, CONNECTION)
        layout = openvds.getLayout(handle)

        # Check specific CRS keys
        for category, name, dtype in CRS_KEYS:
            try:
                if dtype == "string":
                    val = layout.getMetadataString(category, name)
                elif dtype == "int":
                    val = layout.getMetadataInt(category, name)
                elif dtype == "dvec2":
                    val = layout.getMetadataDoubleVector2(category, name)
                    val = (val[0], val[1])
                print(f"  [FOUND] {category}/{name} = {val}")
            except Exception as e:
                print(f"  [MISSING] {category}/{name} — {e}")

        # Dump ALL metadata keys
        print(f"\n  All metadata keys:")
        try:
            for i in range(layout.getMetadataCount()):
                key = layout.getMetadataKey(i)
                cat = key.getCategory()
                nm = key.getName()
                mtype = key.getType()
                print(f"    {cat}/{nm} (type={mtype})")
        except Exception as e:
            print(f"    Error enumerating keys: {e}")

        openvds.close(handle)
    except Exception as e:
        print(f"  ERROR opening: {e}")
