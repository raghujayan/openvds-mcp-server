"""
Shared test fixtures for GeoAgent backend tests.

Provides mock OSDU environment, test settings, and httpx transport mocks.
"""

import sys
import json
import pytest
from pathlib import Path
from typing import Dict, Any

# Add project root to path for verity imports
_project_root = Path(__file__).parent.parent.parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))


# ---------------------------------------------------------------------------
# OSDU test constants (from Bluware Azure ADME RM23 environment)
# ---------------------------------------------------------------------------

OSDU_BASE_URL = "https://bluwareadme.energy.azure.com"
OSDU_TENANT_ID = "242f3933-0d14-45d1-96f9-105765b32e6f"
OSDU_CLIENT_ID = "6ce962ab-3b12-4045-b815-b10bac27b90e"
OSDU_CLIENT_SECRET = "test-secret-for-testing-only"
OSDU_PARTITION = "opendes"
OSDU_TOKEN_URL = f"https://login.microsoftonline.com/{OSDU_TENANT_ID}/oauth2/token"
OSDU_SDMS_URL = f"{OSDU_BASE_URL}/seistore-svc/api/v3"

FAKE_ACCESS_TOKEN = "eyJ0eXAiOiJKV1QiLCJhbGciOiJSUzI1NiIsImtpZCI6IlRFU1QifQ.eyJzdWIiOiJ0ZXN0In0.fake"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def osdu_config() -> Dict[str, Any]:
    """Standard OSDU configuration for tests."""
    return {
        "base_url": OSDU_BASE_URL,
        "tenant_id": OSDU_TENANT_ID,
        "client_id": OSDU_CLIENT_ID,
        "client_secret": OSDU_CLIENT_SECRET,
        "data_partition_id": OSDU_PARTITION,
        "token_url": OSDU_TOKEN_URL,
        "sdms_url": OSDU_SDMS_URL,
    }


@pytest.fixture
def fake_token() -> str:
    """A fake JWT access token for testing."""
    return FAKE_ACCESS_TOKEN


@pytest.fixture
def fake_token_response() -> Dict[str, Any]:
    """Mock Azure AD token response."""
    return {
        "token_type": "Bearer",
        "expires_in": 86399,
        "ext_expires_in": 86399,
        "access_token": FAKE_ACCESS_TOKEN,
    }


@pytest.fixture
def sample_seismic_survey() -> Dict[str, Any]:
    """Sample OSDU SeismicAcquisitionSurvey record."""
    return {
        "id": f"{OSDU_PARTITION}:master-data--SeismicAcquisitionSurvey:volve-st0202",
        "kind": "osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0",
        "version": 1,
        "acl": {
            "viewers": [f"data.default.viewers@{OSDU_PARTITION}.dataservices.energy"],
            "owners": [f"data.default.owners@{OSDU_PARTITION}.dataservices.energy"],
        },
        "legal": {
            "legaltags": [f"{OSDU_PARTITION}-public-usa-dataset"],
            "otherRelevantDataCountries": ["US"],
        },
        "data": {
            "Name": "Volve ST0202",
            "Description": "Volve 3D seismic survey",
            "ProjectName": "Volve",
            "GeographicBoundingBox": {
                "Wgs84Coordinates": {
                    "type": "Polygon",
                    "coordinates": [
                        [[1.8, 58.3], [2.1, 58.3], [2.1, 58.5], [1.8, 58.5], [1.8, 58.3]]
                    ],
                }
            },
        },
    }


@pytest.fixture
def sample_search_response(sample_seismic_survey) -> Dict[str, Any]:
    """Mock OSDU Search response with one survey result."""
    return {
        "results": [sample_seismic_survey],
        "totalCount": 1,
    }


@pytest.fixture
def sample_activity_record() -> Dict[str, Any]:
    """Sample OSDU Activity record."""
    return {
        "id": f"{OSDU_PARTITION}:work-product-component--Activity:test-activity-001",
        "kind": "osdu:wks:work-product-component--Activity:1.2.0",
        "version": 1,
        "acl": {
            "viewers": [f"data.default.viewers@{OSDU_PARTITION}.dataservices.energy"],
            "owners": [f"data.default.owners@{OSDU_PARTITION}.dataservices.energy"],
        },
        "legal": {
            "legaltags": [f"{OSDU_PARTITION}-public-usa-dataset"],
            "otherRelevantDataCountries": ["US"],
        },
        "ancestry": {"parents": []},
        "data": {
            "Name": "Test AI Operation",
            "Description": "Seismic metadata query via GeoAgent",
            "ActivityTemplateID": f"{OSDU_PARTITION}:master-data--ActivityTemplate:AIOperation:1.0.0",
            "Parameters": [
                {
                    "Title": "User Query",
                    "Index": 0,
                    "StringParameter": "Show me Volve survey metadata",
                    "ParameterKindID": "osdu:reference-data--ParameterKind:input",
                }
            ],
            "Source": "GeoAgent",
        },
    }


@pytest.fixture
def tmp_settings_file(tmp_path) -> Path:
    """Create a temporary settings file for testing."""
    settings_file = tmp_path / "geoagent-settings.json"
    settings_file.write_text(json.dumps({
        "datahub": {
            "url": "https://datahub-qa-uat-1-1-31.azure.bluware.com",
        },
        "scaleout": {
            "url": "https://aws-tanmoy-hackathon.cloud.bluware.com",
            "username": "scaleout",
            "password": "thebest",
        },
        "osdu": {
            "url": OSDU_BASE_URL,
            "tenant_id": OSDU_TENANT_ID,
            "client_id": OSDU_CLIENT_ID,
            "data_partition_id": OSDU_PARTITION,
        },
    }, indent=2))
    return settings_file
