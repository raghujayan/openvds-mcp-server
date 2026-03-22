"""
Tests for SurveyResolver — RED PHASE

Single source of truth for resolving survey identifiers to metadata and handles.
Replaces the overlapping resolution strategies in _get_vds_handle and get_survey_metadata.
"""

import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from survey_resolver import SurveyResolver


# =============================================================================
# Classification
# =============================================================================

class TestClassify:
    def test_sd_url_is_cloud(self):
        r = SurveyResolver()
        assert r.classify("sd://opendes/converter/Volve") == "cloud"

    def test_s3_url_is_cloud(self):
        r = SurveyResolver()
        assert r.classify("s3://bucket/path/") == "cloud"

    def test_azure_url_is_cloud(self):
        r = SurveyResolver()
        assert r.classify("azureSAS://account.blob/container/path?sas=x") == "cloud"

    def test_absolute_path_is_local(self):
        r = SurveyResolver()
        assert r.classify("/mnt/fatso/Brazil/volve.vds") == "local_path"

    def test_relative_path_with_vds_is_local(self):
        r = SurveyResolver()
        assert r.classify("/vds-data/folder/file.vds") == "local_path"

    def test_simple_name_is_catalog(self):
        r = SurveyResolver()
        assert r.classify("volve-st0202") == "catalog"

    def test_name_with_dots_is_catalog(self):
        r = SurveyResolver()
        assert r.classify("Fault_Amplitude_t2.55") == "catalog"


# =============================================================================
# Cloud — never touches ES
# =============================================================================

class TestCloudResolution:
    def test_cloud_classify_never_returns_catalog(self):
        """Cloud URLs must never be classified as catalog."""
        r = SurveyResolver()
        cloud_urls = [
            "sd://opendes/converter/Volve",
            "s3://my-bucket/path/to/vds/",
            "azure://account/container/blob",
            "azureSAS://account.blob.core.windows.net/container/path?sas=token",
        ]
        for url in cloud_urls:
            result = r.classify(url)
            assert result == "cloud", f"{url} classified as {result}, expected cloud"

    def test_cloud_url_not_sent_to_es(self):
        """Resolving a cloud URL must not call any ES method."""
        r = SurveyResolver()
        r.es_client = MagicMock()
        # classify should return 'cloud' — no ES interaction
        assert r.classify("sd://opendes/converter/test") == "cloud"
        r.es_client.assert_not_called()


# =============================================================================
# Catalog — uses ES
# =============================================================================

class TestCatalogResolution:
    def test_catalog_id_not_classified_as_cloud(self):
        """Simple survey names must not be classified as cloud."""
        r = SurveyResolver()
        assert r.classify("volve-st0202") != "cloud"

    def test_catalog_id_not_classified_as_local_path(self):
        """Simple survey names must not be classified as local_path."""
        r = SurveyResolver()
        assert r.classify("volve-st0202") != "local_path"


# =============================================================================
# Local path
# =============================================================================

class TestLocalPathResolution:
    def test_absolute_path_not_classified_as_cloud(self):
        r = SurveyResolver()
        assert r.classify("/mnt/fatso/volve.vds") != "cloud"

    def test_absolute_path_not_classified_as_catalog(self):
        r = SurveyResolver()
        assert r.classify("/mnt/fatso/volve.vds") != "catalog"


# =============================================================================
# Determinism — same input always same classification
# =============================================================================

class TestDeterminism:
    def test_same_input_same_result(self):
        """Classification must be deterministic."""
        r = SurveyResolver()
        inputs = [
            "sd://opendes/converter/Volve",
            "/mnt/fatso/volve.vds",
            "volve-st0202",
            "s3://bucket/key",
            "Fault_Amplitude_t2.55",
        ]
        for inp in inputs:
            r1 = r.classify(inp)
            r2 = r.classify(inp)
            assert r1 == r2, f"Non-deterministic for '{inp}': {r1} vs {r2}"

    def test_no_fuzzy_matching_for_cloud(self):
        """A cloud URL must not match anything in a catalog by substring."""
        r = SurveyResolver()
        # Even if 'converter' or 'Volve' exists in ES, sd:// must be cloud
        assert r.classify("sd://opendes/converter/Volve") == "cloud"
        # Even if it contains a known survey name
        assert r.classify("sd://opendes/anothersandbox/QA_demo-groningen") == "cloud"
