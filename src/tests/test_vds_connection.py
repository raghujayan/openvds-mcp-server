"""
Tests for VDS Connection Resolver — RED PHASE

Tests that VDS source URLs are correctly resolved to OpenVDS open parameters:
- Local file paths → openvds.open(path)
- sd:// URLs → DMSOpenOptions with OAuth credentials
- s3:// URLs → AWSOpenOptions with credentials
- azure:// URLs → AzureOpenOptions with credentials
"""

import pytest
from unittest.mock import MagicMock, patch

from vds_connection import (
    VDSConnectionResolver,
    VDSSource,
    parse_vds_source,
)


# =============================================================================
# Source Parsing
# =============================================================================

class TestParseVDSSource:
    def test_local_file_path(self):
        """Absolute file path → LOCAL source."""
        source = parse_vds_source("/mnt/fatso/Brazil/Santos/volve.vds")
        assert source.source_type == "local"
        assert source.path == "/mnt/fatso/Brazil/Santos/volve.vds"

    def test_sd_url(self):
        """sd:// URL → SDMS source."""
        source = parse_vds_source("sd://opendes/converter/VolveMorten")
        assert source.source_type == "sdms"
        assert source.tenant == "opendes"
        assert source.subproject == "converter"
        assert source.dataset == "VolveMorten"

    def test_s3_url(self):
        """s3:// URL → AWS source."""
        source = parse_vds_source("s3://my-bucket/path/to/vds/")
        assert source.source_type == "aws"
        assert source.bucket == "my-bucket"
        assert source.key == "path/to/vds/"

    def test_azure_url(self):
        """azure:// or azureSAS:// URL → Azure source."""
        source = parse_vds_source("azureSAS://account.blob.core.windows.net/container/path?sas=token")
        assert source.source_type == "azure"

    def test_relative_path_treated_as_local(self):
        """Relative path → LOCAL source."""
        source = parse_vds_source("data/survey.vds")
        assert source.source_type == "local"


# =============================================================================
# Connection Resolver — SDMS
# =============================================================================

class TestResolverSDMS:
    def test_builds_connection_string_from_sd_url(self):
        """Resolver should produce url+connectionString for sd:// URLs."""
        resolver = VDSConnectionResolver(
            osdu_url="https://bluwareadme.energy.azure.com",
            osdu_token="test-bearer-token",
            osdu_client_id="client-123",
            osdu_client_secret="secret-456",
            osdu_tenant_id="tenant-789",
        )
        params = resolver.resolve("sd://opendes/converter/VolveMorten")

        assert params["method"] == "url_conn"
        assert params["url"] == "sd://opendes/converter/VolveMorten"
        conn = params["connectionString"]
        assert "SdAuthorityUrl=" in conn
        assert "bluwareadme" in conn
        assert "SdToken=test-bearer-token" in conn
        # ClientId/AuthTokenUrl intentionally excluded — OpenVDS conflicts with them
        assert "ClientId" not in conn

    def test_minimal_connection_string(self):
        """SDMS connection string should only have SdAuthorityUrl, SdApiKey, SdToken."""
        resolver = VDSConnectionResolver(
            osdu_url="https://bluwareadme.energy.azure.com",
            osdu_token="token",
            osdu_tenant_id="242f3933-0d14-45d1-96f9-105765b32e6f",
        )
        params = resolver.resolve("sd://opendes/converter/VolveMorten")
        conn = params["connectionString"]
        parts = conn.split(";")
        keys = [p.split("=")[0] for p in parts]
        assert keys == ["SdAuthorityUrl", "SdApiKey", "SdToken"]


# =============================================================================
# Connection Resolver — AWS
# =============================================================================

class TestResolverAWS:
    def test_builds_aws_params_from_s3_url(self):
        """Resolver should produce AWSOpenOptions params for s3:// URLs."""
        resolver = VDSConnectionResolver(
            aws_access_key="AKIAIOSFODNN7EXAMPLE",
            aws_secret_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
            aws_region="us-east-1",
        )
        params = resolver.resolve("s3://my-bucket/path/to/vds/")

        assert params["method"] == "options"
        opts = params["options"]
        assert opts["bucket"] == "my-bucket"
        assert opts["key"] == "path/to/vds/"
        assert opts["region"] == "us-east-1"
        assert opts["accessKeyId"] == "AKIAIOSFODNN7EXAMPLE"


# =============================================================================
# Connection Resolver — Local
# =============================================================================

class TestResolverLocal:
    def test_local_path_returns_url_method(self):
        """Local file paths should use url method (simple openvds.open(path))."""
        resolver = VDSConnectionResolver()
        params = resolver.resolve("/mnt/fatso/volve.vds")

        assert params["method"] == "url"
        assert params["url"] == "/mnt/fatso/volve.vds"


# =============================================================================
# Connection Resolver — Token Refresh
# =============================================================================

class TestResolverTokenRefresh:
    def test_update_token(self):
        """Resolver should allow updating the OAuth token."""
        resolver = VDSConnectionResolver(
            osdu_url="https://test.energy.azure.com",
            osdu_token="old-token",
        )
        resolver.update_token("new-token")
        params = resolver.resolve("sd://opendes/demo/test")
        assert "SdToken=new-token" in params["connectionString"]
