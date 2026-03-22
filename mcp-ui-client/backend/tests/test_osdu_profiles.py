"""
Tests for OSDU Profile System — RED PHASE

Tests profile-based OSDU configuration:
- Profile model with connection details
- Default ADME profile
- Active profile selection
- Auto-initialization from profile credentials
- Profile CRUD in settings store
"""

import json
import pytest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app.models.osdu import OSDUSettings, OSDUProfile
from app.settings_store import SettingsStore, GeoAgentSettings

from tests.conftest import (
    OSDU_BASE_URL,
    OSDU_TENANT_ID,
    OSDU_CLIENT_ID,
    OSDU_PARTITION,
)

ADME_URL = "https://bluwareadme.energy.azure.com"
ADME_TENANT = "242f3933-0d14-45d1-96f9-105765b32e6f"
ADME_CLIENT_ID = "6ce962ab-3b12-4045-b815-b10bac27b90e"


# =============================================================================
# Profile Model
# =============================================================================

class TestOSDUProfileModel:
    def test_profile_has_required_fields(self):
        """OSDUProfile must have name, url, tenant_id, client_id, client_secret."""
        profile = OSDUProfile(
            name="test",
            url="https://test.energy.azure.com",
            tenant_id="tenant-123",
            client_id="client-123",
            client_secret="secret-123",
        )
        assert profile.name == "test"
        assert profile.url == "https://test.energy.azure.com"
        assert profile.tenant_id == "tenant-123"
        assert profile.client_id == "client-123"
        assert profile.client_secret == "secret-123"

    def test_profile_has_partition_default(self):
        """Profile should default data_partition_id to 'opendes'."""
        profile = OSDUProfile(name="test", url="", tenant_id="", client_id="")
        assert profile.data_partition_id == "opendes"

    def test_profile_has_credentials(self):
        """Profile with client_secret should report has_credentials=True."""
        profile = OSDUProfile(
            name="test", url="x", tenant_id="t",
            client_id="c", client_secret="s"
        )
        assert profile.has_credentials is True

    def test_profile_without_credentials(self):
        """Profile without client_secret should report has_credentials=False."""
        profile = OSDUProfile(name="test", url="x", tenant_id="t", client_id="c")
        assert profile.has_credentials is False


# =============================================================================
# OSDU Settings — Profile Support
# =============================================================================

class TestOSDUSettingsProfiles:
    def test_osdu_settings_has_profiles(self):
        """OSDUSettings must have a profiles dict."""
        settings = OSDUSettings()
        assert hasattr(settings, "profiles")
        assert isinstance(settings.profiles, dict)

    def test_osdu_settings_has_active_profile(self):
        """OSDUSettings must have an active_profile field."""
        settings = OSDUSettings()
        assert hasattr(settings, "active_profile")

    def test_default_active_profile_is_adme(self):
        """Default active profile should be 'adme'."""
        settings = OSDUSettings()
        assert settings.active_profile == "adme"

    def test_adme_profile_exists_by_default(self):
        """ADME profile should exist in default profiles."""
        settings = OSDUSettings()
        assert "adme" in settings.profiles

    def test_adme_profile_has_correct_url(self):
        """ADME profile should have the Bluware ADME URL."""
        settings = OSDUSettings()
        adme = settings.profiles["adme"]
        assert adme.url == ADME_URL

    def test_adme_profile_has_correct_client_id(self):
        """ADME profile should have the correct client_id."""
        settings = OSDUSettings()
        adme = settings.profiles["adme"]
        assert adme.client_id == ADME_CLIENT_ID

    def test_adme_profile_has_correct_tenant(self):
        """ADME profile should have the correct tenant_id."""
        settings = OSDUSettings()
        adme = settings.profiles["adme"]
        assert adme.tenant_id == ADME_TENANT

    def test_get_active_profile_returns_adme(self):
        """get_active_profile() should return the ADME profile."""
        settings = OSDUSettings()
        profile = settings.get_active_profile()
        assert profile is not None
        assert profile.name == "adme"
        assert profile.url == ADME_URL

    def test_url_comes_from_active_profile(self):
        """OSDUSettings.url should resolve from the active profile."""
        settings = OSDUSettings()
        assert settings.url == ADME_URL

    def test_data_partition_comes_from_active_profile(self):
        """OSDUSettings.data_partition_id should resolve from active profile."""
        settings = OSDUSettings()
        assert settings.data_partition_id == "opendes"


# =============================================================================
# Settings Store — Profile Persistence
# =============================================================================

class TestSettingsStoreProfiles:
    @pytest.fixture
    def profile_settings_file(self, tmp_path) -> Path:
        """Create a settings file with profile-based OSDU config."""
        settings_file = tmp_path / "geoagent-settings.json"
        settings_file.write_text(json.dumps({
            "osdu": {
                "active_profile": "adme",
                "profiles": {
                    "adme": {
                        "name": "adme",
                        "url": ADME_URL,
                        "tenant_id": ADME_TENANT,
                        "client_id": ADME_CLIENT_ID,
                        "client_secret": "test-secret",
                        "data_partition_id": "opendes",
                    }
                }
            }
        }, indent=2))
        return settings_file

    def test_load_profiles_from_file(self, profile_settings_file):
        """Settings store should load profiles from JSON file."""
        store = SettingsStore(settings_file=profile_settings_file)
        settings = store.get_all()
        assert "adme" in settings.osdu.profiles
        assert settings.osdu.profiles["adme"].url == ADME_URL

    def test_get_active_profile_from_store(self, profile_settings_file):
        """get_osdu_active_profile should return the active profile."""
        store = SettingsStore(settings_file=profile_settings_file)
        profile = store.get_osdu_active_profile()
        assert profile is not None
        assert profile.url == ADME_URL

    def test_set_active_profile(self, profile_settings_file):
        """set_osdu_active_profile should switch the active profile."""
        store = SettingsStore(settings_file=profile_settings_file)
        # Add a second profile first
        store.add_osdu_profile(OSDUProfile(
            name="other",
            url="https://other.energy.azure.com",
            tenant_id="other-tenant",
            client_id="other-client",
        ))
        store.set_osdu_active_profile("other")
        assert store.get_osdu_active_profile().url == "https://other.energy.azure.com"


# =============================================================================
# Auto-Initialization from Profile
# =============================================================================

class TestAutoInitialization:
    def test_initialize_from_profile_creates_token_provider(self):
        """initialize_osdu_from_profile should create AzureADTokenProvider."""
        from app.api.osdu_settings import initialize_osdu_from_profile
        from app.osdu_auth import get_token_provider, reset_token_provider, AzureADTokenProvider

        try:
            profile = OSDUProfile(
                name="test",
                url=ADME_URL,
                tenant_id=ADME_TENANT,
                client_id=ADME_CLIENT_ID,
                client_secret="test-secret",
                data_partition_id="opendes",
            )
            initialize_osdu_from_profile(profile)

            provider = get_token_provider()
            assert provider is not None
            assert isinstance(provider, AzureADTokenProvider)
        finally:
            reset_token_provider()

    def test_initialize_from_profile_creates_osdu_client(self):
        """initialize_osdu_from_profile should create OSDUClient singleton."""
        from app.api.osdu_settings import initialize_osdu_from_profile
        from app.osdu_client import get_osdu_client, reset_osdu_client
        from app.osdu_auth import reset_token_provider

        try:
            profile = OSDUProfile(
                name="test",
                url=ADME_URL,
                tenant_id=ADME_TENANT,
                client_id=ADME_CLIENT_ID,
                client_secret="test-secret",
                data_partition_id="opendes",
            )
            initialize_osdu_from_profile(profile)

            client = get_osdu_client()
            assert client is not None
            assert client.base_url == ADME_URL
            assert client.data_partition_id == "opendes"
        finally:
            reset_osdu_client()
            reset_token_provider()

    def test_initialize_skips_without_credentials(self):
        """initialize_osdu_from_profile should skip if no client_secret."""
        from app.api.osdu_settings import initialize_osdu_from_profile
        from app.osdu_client import get_osdu_client, reset_osdu_client
        from app.osdu_auth import get_token_provider, reset_token_provider

        try:
            profile = OSDUProfile(
                name="no-creds",
                url=ADME_URL,
                tenant_id=ADME_TENANT,
                client_id=ADME_CLIENT_ID,
                # No client_secret
            )
            initialize_osdu_from_profile(profile)

            # Should NOT create a token provider (no credentials)
            assert get_token_provider() is None
        finally:
            reset_osdu_client()
            reset_token_provider()
