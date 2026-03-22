"""
Tests for OSDU Settings Integration — RED PHASE

Tests extension of settings_store.py with OSDU namespace,
and the OSDU API router endpoints.
"""

import json
import pytest
from pathlib import Path
from typing import Dict, Any

from app.settings_store import SettingsStore, GeoAgentSettings

from tests.conftest import (
    OSDU_BASE_URL,
    OSDU_TENANT_ID,
    OSDU_CLIENT_ID,
    OSDU_PARTITION,
)


# =============================================================================
# Settings Store — OSDU Namespace
# =============================================================================

class TestOSDUSettingsStore:
    def test_geoagent_settings_has_osdu_field(self):
        """GeoAgentSettings must have an 'osdu' namespace."""
        settings = GeoAgentSettings()
        assert hasattr(settings, "osdu"), "GeoAgentSettings must have an 'osdu' field"

    def test_osdu_settings_defaults(self):
        """OSDU settings should have sensible defaults from ADME profile."""
        settings = GeoAgentSettings()
        # With ADME profile as default, fields resolve from profile
        assert settings.osdu.url == "https://bluwareadme.energy.azure.com"
        assert settings.osdu.data_partition_id == "opendes"
        assert settings.osdu.active_profile == "adme"
        assert "adme" in settings.osdu.profiles

    def test_osdu_settings_from_json(self, tmp_settings_file):
        """Settings should load OSDU config from JSON file."""
        store = SettingsStore(settings_file=tmp_settings_file)
        settings = store.get_all()

        assert settings.osdu.url == OSDU_BASE_URL
        assert settings.osdu.tenant_id == OSDU_TENANT_ID
        assert settings.osdu.client_id == OSDU_CLIENT_ID
        assert settings.osdu.data_partition_id == OSDU_PARTITION

    def test_osdu_settings_serialization_roundtrip(self, tmp_settings_file):
        """OSDU settings should survive save/reload cycle."""
        store = SettingsStore(settings_file=tmp_settings_file)

        # Modify a value
        store.set_osdu_url("https://new-osdu.example.com")

        # Force reload
        store.reload()
        settings = store.get_all()

        assert settings.osdu.url == "https://new-osdu.example.com"

    def test_get_osdu_url(self, tmp_settings_file):
        """get_osdu_url should return the configured OSDU URL."""
        store = SettingsStore(settings_file=tmp_settings_file)
        assert store.get_osdu_url() == OSDU_BASE_URL

    def test_get_osdu_partition(self, tmp_settings_file):
        """get_osdu_partition should return the configured partition."""
        store = SettingsStore(settings_file=tmp_settings_file)
        assert store.get_osdu_partition() == OSDU_PARTITION

    def test_get_osdu_auth_config(self, tmp_settings_file):
        """get_osdu_auth_config should return tenant/client/secret tuple."""
        store = SettingsStore(settings_file=tmp_settings_file)
        config = store.get_osdu_auth_config()

        assert config["tenant_id"] == OSDU_TENANT_ID
        assert config["client_id"] == OSDU_CLIENT_ID

    def test_set_osdu_url(self, tmp_settings_file):
        """set_osdu_url should persist the new URL."""
        store = SettingsStore(settings_file=tmp_settings_file)
        store.set_osdu_url("https://updated.energy.azure.com")

        assert store.get_osdu_url() == "https://updated.energy.azure.com"

        # Verify it's persisted to disk
        with open(tmp_settings_file) as f:
            data = json.load(f)
        assert data["osdu"]["url"] == "https://updated.energy.azure.com"

    def test_update_all_with_osdu(self, tmp_settings_file):
        """update_all should handle the osdu namespace."""
        store = SettingsStore(settings_file=tmp_settings_file)
        store.update_all({
            "osdu": {
                "url": "https://new.energy.azure.com",
                "tenant_id": "new-tenant",
                "data_partition_id": "new-partition",
            }
        })

        settings = store.get_all()
        assert settings.osdu.url == "https://new.energy.azure.com"
        assert settings.osdu.tenant_id == "new-tenant"
        assert settings.osdu.data_partition_id == "new-partition"


# =============================================================================
# API Router — OSDU Endpoints
# =============================================================================

class TestOSDUSettingsAPI:
    """Tests for OSDU-related settings API endpoints.

    These require the FastAPI test client and the OSDU router registered.
    """

    @pytest.fixture
    def app_client(self, tmp_settings_file):
        """Create a FastAPI test client with OSDU settings router."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.api.osdu_settings import router

        app = FastAPI()
        app.include_router(router)

        # Patch the settings store to use our temp file
        import app.api.osdu_settings as osdu_mod
        original_store = osdu_mod._get_store

        def _patched_store():
            return SettingsStore(settings_file=tmp_settings_file)

        osdu_mod._get_store = _patched_store
        yield TestClient(app)
        osdu_mod._get_store = original_store

    def test_get_osdu_settings(self, app_client):
        """GET /api/settings/osdu should return OSDU configuration."""
        resp = app_client.get("/api/settings/osdu")
        assert resp.status_code == 200
        data = resp.json()
        assert "url" in data
        assert "data_partition_id" in data
        assert "tenant_id" in data
        # Password/secret should NOT be exposed
        assert "client_secret" not in data

    def test_put_osdu_settings(self, app_client):
        """PUT /api/settings/osdu should update OSDU configuration."""
        resp = app_client.put("/api/settings/osdu", json={
            "url": "https://updated.energy.azure.com",
            "data_partition_id": "updated-partition",
        })
        assert resp.status_code == 200
        assert resp.json()["success"] is True

    def test_post_osdu_test_connection(self, app_client):
        """POST /api/settings/osdu/test should test OSDU connectivity."""
        resp = app_client.post("/api/settings/osdu/test")
        assert resp.status_code in (200, 500)  # depends on mocking
        data = resp.json()
        assert "connected" in data

    def test_get_osdu_auth_status(self, app_client):
        """GET /api/settings/osdu/auth-status should return auth state."""
        resp = app_client.get("/api/settings/osdu/auth-status")
        assert resp.status_code == 200
        data = resp.json()
        assert "authenticated" in data

    def test_post_osdu_token(self, app_client):
        """POST /api/settings/osdu/token should set a manual token."""
        resp = app_client.post("/api/settings/osdu/token", json={
            "token": "manual-bearer-token-for-testing"
        })
        assert resp.status_code == 200
        assert resp.json()["success"] is True
