"""
E2E test: threshold settings round-trip.

Save thresholds via API → verify mass functions use new values.
"""

import json
import sys
import pytest
from pathlib import Path
from unittest.mock import patch

backend_path = Path(__file__).parent.parent
if str(backend_path) not in sys.path:
    sys.path.insert(0, str(backend_path))

project_root = Path(__file__).parent.parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from verity.core.models import ThresholdConfig
from verity.core.mass_functions import seismic_extraction_mass, interpretation_mass


@pytest.mark.e2e
class TestThresholdRoundTrip:
    """E2E: save thresholds via store → verify mass functions use them."""

    def test_custom_belief_cap_affects_mass_function(self, tmp_settings_file):
        """Change belief_cap via settings → seismic_extraction_mass respects it."""
        from app.settings_store import SettingsStore

        store = SettingsStore(settings_file=tmp_settings_file)

        # Default: belief_cap = 0.7
        default_config = store.get_threshold_config()
        m_default = seismic_extraction_mass(
            dynamic_range_db=45, null_trace_ratio=0.0, config=default_config,
        )

        # Override: belief_cap = 0.9
        store.set_thresholds({"seismic_extraction": {"belief_cap": 0.9}})
        custom_config = store.get_threshold_config()
        m_custom = seismic_extraction_mass(
            dynamic_range_db=45, null_trace_ratio=0.0, config=custom_config,
        )

        # Custom should yield higher belief than default
        assert m_custom.m_h > m_default.m_h
        assert custom_config.seismic_extraction.belief_cap == 0.9

    def test_custom_interpretation_cap_affects_mass(self, tmp_settings_file):
        """Change interpretation base_cap → interpretation_mass respects it."""
        from app.settings_store import SettingsStore

        store = SettingsStore(settings_file=tmp_settings_file)

        # Default: base_cap = 0.5
        default_config = store.get_threshold_config()
        m_default = interpretation_mass(validation_pass_rate=1.0, was_remediated=False, config=default_config)

        # Override: base_cap = 0.7
        store.set_thresholds({"interpretation": {"base_cap": 0.7}})
        custom_config = store.get_threshold_config()
        m_custom = interpretation_mass(validation_pass_rate=1.0, was_remediated=False, config=custom_config)

        assert m_custom.m_h > m_default.m_h
        assert custom_config.interpretation.base_cap == 0.7

    def test_reset_restores_original_mass_behavior(self, tmp_settings_file):
        """Reset → mass functions return to SDD default values."""
        from app.settings_store import SettingsStore

        store = SettingsStore(settings_file=tmp_settings_file)

        # Override, then reset
        store.set_thresholds({"seismic_extraction": {"belief_cap": 0.95}})
        store.reset_thresholds()

        config = store.get_threshold_config()
        m = seismic_extraction_mass(
            dynamic_range_db=45, null_trace_ratio=0.0, config=config,
        )

        # Should match SDD default behavior (belief_cap=0.7)
        m_sdd = seismic_extraction_mass(
            dynamic_range_db=45, null_trace_ratio=0.0,
        )
        assert abs(m.m_h - m_sdd.m_h) < 1e-9

    def test_api_roundtrip_via_test_client(self, tmp_settings_file):
        """Full API round-trip: PUT thresholds → GET → verify → use in mass function."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.settings_store import SettingsStore
        from app.api.settings import router

        store = SettingsStore(settings_file=tmp_settings_file)
        with patch("app.api.settings.get_settings_store", return_value=store):
            app = FastAPI()
            app.include_router(router)
            client = TestClient(app)

            # PUT custom thresholds
            resp = client.put("/api/settings/thresholds", json={
                "seismic_extraction": {"belief_cap": 0.85, "dynamic_range_excellent_db": 35},
                "interpretation": {"base_cap": 0.6},
            })
            assert resp.status_code == 200

            # GET and verify
            data = client.get("/api/settings/thresholds").json()
            assert data["thresholds"]["seismic_extraction"]["belief_cap"] == 0.85
            assert data["thresholds"]["seismic_extraction"]["dynamic_range_excellent_db"] == 35
            assert data["thresholds"]["interpretation"]["base_cap"] == 0.6

            # Load config and use in mass function
            config = store.get_threshold_config()
            m = seismic_extraction_mass(dynamic_range_db=38, null_trace_ratio=0.0, config=config)

            # 38dB >= 35 (custom excellent threshold) → should hit excellent tier
            # With default of 40, it wouldn't be excellent
            m_default = seismic_extraction_mass(dynamic_range_db=38, null_trace_ratio=0.0)

            # The custom config classifies 38dB as excellent; default classifies it as "good"
            assert m.m_h > m_default.m_h
