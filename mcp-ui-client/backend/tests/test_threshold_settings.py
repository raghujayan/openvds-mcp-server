"""
Tests for VERITY threshold settings: store persistence, API endpoints, and wrapper wiring.

TDD RED phase — these tests must FAIL before implementation.
"""

import json
import sys
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

# Add backend app to path
backend_path = Path(__file__).parent.parent
if str(backend_path) not in sys.path:
    sys.path.insert(0, str(backend_path))

# Add project root for verity imports
project_root = Path(__file__).parent.parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from verity.core.models import ThresholdConfig


# ===========================================================================
# Settings Store Tests
# ===========================================================================

class TestThresholdSettingsStore:
    """Test threshold persistence in SettingsStore."""

    def test_get_thresholds_returns_defaults_when_not_set(self, tmp_settings_file):
        """Fresh settings file should return SDD default thresholds."""
        from app.settings_store import SettingsStore

        store = SettingsStore(settings_file=tmp_settings_file)
        thresholds = store.get_thresholds()

        # Should return a dict matching ThresholdConfig defaults
        assert isinstance(thresholds, dict)
        assert thresholds["seismic_extraction"]["dynamic_range_excellent_db"] == 40
        assert thresholds["seismic_extraction"]["belief_cap"] == 0.7
        assert thresholds["amplitude_analysis"]["sigma_strong"] == 3.0
        assert thresholds["snr"]["excellent_db"] == 20
        assert thresholds["coherence"]["drop_strong"] == 0.4
        assert thresholds["well_log"]["null_ratio_acceptable"] == 0.05
        assert thresholds["interpretation"]["base_cap"] == 0.5
        assert thresholds["chain_decay"]["alpha"] == 0.99
        assert thresholds["independence"]["default_cross_discount"] == 0.85

    def test_set_thresholds_persists_partial_update(self, tmp_settings_file):
        """Partial threshold update should merge with defaults and persist."""
        from app.settings_store import SettingsStore

        store = SettingsStore(settings_file=tmp_settings_file)
        store.set_thresholds({
            "seismic_extraction": {"belief_cap": 0.8},
            "snr": {"excellent_db": 25},
        })

        # Reload from disk
        store2 = SettingsStore(settings_file=tmp_settings_file)
        thresholds = store2.get_thresholds()

        # Updated values
        assert thresholds["seismic_extraction"]["belief_cap"] == 0.8
        assert thresholds["snr"]["excellent_db"] == 25
        # Untouched values remain default
        assert thresholds["seismic_extraction"]["dynamic_range_excellent_db"] == 40
        assert thresholds["amplitude_analysis"]["sigma_strong"] == 3.0

    def test_set_thresholds_writes_to_json_file(self, tmp_settings_file):
        """Thresholds should be persisted in the JSON settings file."""
        from app.settings_store import SettingsStore

        store = SettingsStore(settings_file=tmp_settings_file)
        store.set_thresholds({
            "coherence": {"drop_strong": 0.5, "trace_count_min": 7},
        })

        # Read raw JSON
        raw = json.loads(tmp_settings_file.read_text())
        assert "thresholds" in raw
        assert raw["thresholds"]["coherence"]["drop_strong"] == 0.5
        assert raw["thresholds"]["coherence"]["trace_count_min"] == 7

    def test_reset_thresholds_restores_defaults(self, tmp_settings_file):
        """Reset should restore all thresholds to SDD defaults."""
        from app.settings_store import SettingsStore

        store = SettingsStore(settings_file=tmp_settings_file)
        store.set_thresholds({"seismic_extraction": {"belief_cap": 0.9}})
        store.reset_thresholds()

        thresholds = store.get_thresholds()
        assert thresholds["seismic_extraction"]["belief_cap"] == 0.7

    def test_get_threshold_config_returns_dataclass(self, tmp_settings_file):
        """get_threshold_config() should return a ThresholdConfig dataclass."""
        from app.settings_store import SettingsStore

        store = SettingsStore(settings_file=tmp_settings_file)
        store.set_thresholds({"interpretation": {"base_cap": 0.6}})

        config = store.get_threshold_config()
        assert isinstance(config, ThresholdConfig)
        assert config.interpretation.base_cap == 0.6
        assert config.seismic_extraction.dynamic_range_excellent_db == 40


# ===========================================================================
# API Endpoint Tests
# ===========================================================================

class TestThresholdAPI:
    """Test threshold API endpoints."""

    @pytest.fixture
    def client(self, tmp_settings_file):
        """Create a FastAPI test client with temp settings."""
        from fastapi.testclient import TestClient
        from app.settings_store import SettingsStore

        # Patch the singleton to use tmp file
        test_store = SettingsStore(settings_file=tmp_settings_file)
        with patch("app.api.settings.get_settings_store", return_value=test_store):
            from app.api.settings import router
            from fastapi import FastAPI
            app = FastAPI()
            app.include_router(router)
            yield TestClient(app)

    def test_get_thresholds_returns_defaults(self, client):
        """GET /api/settings/thresholds should return all defaults."""
        response = client.get("/api/settings/thresholds")
        assert response.status_code == 200
        data = response.json()

        assert "thresholds" in data
        assert "defaults" in data
        thresholds = data["thresholds"]
        assert thresholds["seismic_extraction"]["dynamic_range_excellent_db"] == 40
        assert thresholds["interpretation"]["base_cap"] == 0.5

    def test_put_thresholds_updates_values(self, client):
        """PUT /api/settings/thresholds should update and persist."""
        response = client.put(
            "/api/settings/thresholds",
            json={
                "seismic_extraction": {"belief_cap": 0.85},
                "coherence": {"drop_strong": 0.35},
            },
        )
        assert response.status_code == 200
        assert response.json()["success"] is True

        # Verify via GET
        get_response = client.get("/api/settings/thresholds")
        thresholds = get_response.json()["thresholds"]
        assert thresholds["seismic_extraction"]["belief_cap"] == 0.85
        assert thresholds["coherence"]["drop_strong"] == 0.35

    def test_post_reset_thresholds(self, client):
        """POST /api/settings/thresholds/reset should restore defaults."""
        # First change something
        client.put(
            "/api/settings/thresholds",
            json={"snr": {"excellent_db": 30}},
        )

        # Reset
        response = client.post("/api/settings/thresholds/reset")
        assert response.status_code == 200

        # Verify reset
        get_response = client.get("/api/settings/thresholds")
        thresholds = get_response.json()["thresholds"]
        assert thresholds["snr"]["excellent_db"] == 20

    def test_get_thresholds_includes_defaults_for_comparison(self, client):
        """GET response should include SDD defaults alongside current values."""
        # Change a value first
        client.put(
            "/api/settings/thresholds",
            json={"seismic_extraction": {"belief_cap": 0.9}},
        )

        response = client.get("/api/settings/thresholds")
        data = response.json()

        # Current should show the override
        assert data["thresholds"]["seismic_extraction"]["belief_cap"] == 0.9
        # Defaults should always show SDD values
        assert data["defaults"]["seismic_extraction"]["belief_cap"] == 0.7


# ===========================================================================
# Validation Wrapper Wiring Tests
# ===========================================================================

class TestThresholdWrapperWiring:
    """Test that ValidationWrapper loads thresholds from settings store."""

    def test_validation_pipeline_receives_custom_config(self, tmp_settings_file):
        """ValidationPipeline should be initialized with config from settings store."""
        from app.settings_store import SettingsStore

        store = SettingsStore(settings_file=tmp_settings_file)
        store.set_thresholds({"interpretation": {"base_cap": 0.6}})

        # The wrapper should load thresholds and pass to ValidationPipeline
        with patch("app.settings_store.get_settings_store", return_value=store), \
             patch("app.validation_wrapper.VERITY_AVAILABLE", True), \
             patch("app.validation_wrapper.ValidationPipeline") as MockPipeline, \
             patch("app.validation_wrapper.ChatInterceptor"), \
             patch("app.validation_wrapper.RemediationLoop"), \
             patch("app.validation_wrapper.SQLiteStore"):
            from app.validation_wrapper import ValidationWrapper
            wrapper = ValidationWrapper()

            # ValidationPipeline should have been called with a config
            if MockPipeline.called:
                call_kwargs = MockPipeline.call_args
                if call_kwargs.kwargs.get("config"):
                    config = call_kwargs.kwargs["config"]
                    assert isinstance(config, ThresholdConfig)
                    assert config.interpretation.base_cap == 0.6
                else:
                    pytest.fail("ValidationPipeline was not passed a config kwarg")
