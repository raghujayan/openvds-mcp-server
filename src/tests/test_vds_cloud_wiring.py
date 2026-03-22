"""
Tests for VDS Cloud Access Wiring — RED PHASE

Tests that:
1. VDSClient accepts a connection resolver
2. configure_cloud_access tool sets up the resolver
3. sd:// URLs work as survey_id in extraction tools
4. Backend initializes cloud access on startup
"""

import pytest
from unittest.mock import MagicMock, patch, AsyncMock

from vds_connection import VDSConnectionResolver


# =============================================================================
# VDSClient Resolver Integration
# =============================================================================

class TestVDSClientResolver:
    def test_vds_client_has_connection_resolver(self):
        """VDSClient must have a connection_resolver attribute."""
        from vds_client import VDSClient
        client = VDSClient()
        assert hasattr(client, 'connection_resolver')

    def test_set_connection_resolver(self):
        """VDSClient should accept a VDSConnectionResolver."""
        from vds_client import VDSClient
        client = VDSClient()
        resolver = VDSConnectionResolver(
            osdu_url="https://test.energy.azure.com",
            osdu_token="test-token",
        )
        client.connection_resolver = resolver
        assert client.connection_resolver is resolver

    def test_configure_cloud_access_method(self):
        """VDSClient must have configure_cloud_access method."""
        from vds_client import VDSClient
        client = VDSClient()
        assert hasattr(client, 'configure_cloud_access')

    def test_configure_cloud_access_creates_resolver(self):
        """configure_cloud_access should set up the connection resolver."""
        from vds_client import VDSClient
        client = VDSClient()
        client.configure_cloud_access(
            osdu_url="https://bluwareadme.energy.azure.com",
            osdu_token="my-token",
            osdu_client_id="client-123",
            osdu_client_secret="secret-456",
            osdu_tenant_id="tenant-789",
        )
        assert client.connection_resolver is not None
        params = client.connection_resolver.resolve("sd://opendes/demo/test")
        assert "SdToken=my-token" in params["connectionString"]


    def test_configure_cloud_access_updates_token(self):
        """Calling configure_cloud_access again should update the token."""
        from vds_client import VDSClient
        client = VDSClient()
        client.configure_cloud_access(
            osdu_url="https://test.energy.azure.com",
            osdu_token="token-v1",
        )
        client.configure_cloud_access(
            osdu_url="https://test.energy.azure.com",
            osdu_token="token-v2",
        )
        params = client.connection_resolver.resolve("sd://opendes/demo/test")
        assert "SdToken=token-v2" in params["connectionString"]
