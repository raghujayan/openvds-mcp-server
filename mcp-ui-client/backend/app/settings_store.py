"""
Settings Store

JSON-based settings storage for GeoAgent configuration.
Handles persistence and retrieval of settings like DataHub URL,
ScaleOut URL, and data provider configurations.
"""

import json
import logging
import sys
from pathlib import Path
from typing import Dict, Any, Optional
from pydantic import BaseModel

from .models.osdu import OSDUSettings, OSDUProfile

# Add project root for verity imports
_project_root = Path(__file__).parent.parent.parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from verity.core.models import ThresholdConfig

logger = logging.getLogger("settings-store")

# Settings file location (in backend directory)
SETTINGS_FILE = Path(__file__).parent.parent / "geoagent-settings.json"


class DataHubSettings(BaseModel):
    """DataHub configuration settings"""
    url: str = "https://datahub-qa-uat-1-1-31.azure.bluware.com"
    default_provider_id: Optional[str] = None


class ScaleOutSettings(BaseModel):
    """ScaleOut configuration settings"""
    url: str = "https://aws-tanmoy-hackathon.cloud.bluware.com"
    username: str = "scaleout"
    password: str = "thebest"
    data_provider_id: Optional[str] = "bluware-vds-us-east-1"
    data_provider_url: Optional[str] = "https://bluware-vds-us-east-1.s3.us-east-1.amazonaws.com"


class GeoAgentSettings(BaseModel):
    """Complete GeoAgent settings"""
    datahub: DataHubSettings = DataHubSettings()
    scaleout: ScaleOutSettings = ScaleOutSettings()
    osdu: OSDUSettings = OSDUSettings()
    thresholds: Dict[str, Any] = {}
    activity_sync_enabled: bool = False
    # User overrides for per-rule enabled state. Keys are rule_id; missing
    # rule_ids fall back to each rule's default_enabled.
    validation_rules: Dict[str, bool] = {}


class SettingsStore:
    """
    JSON-based settings store.

    Settings are persisted to geoagent-settings.json in the backend directory.
    """

    def __init__(self, settings_file: Path = SETTINGS_FILE):
        self.settings_file = settings_file
        self._settings: Optional[GeoAgentSettings] = None

    def _load(self) -> GeoAgentSettings:
        """Load settings from file"""
        if self._settings is not None:
            return self._settings

        if self.settings_file.exists():
            try:
                with open(self.settings_file, 'r') as f:
                    data = json.load(f)
                self._settings = GeoAgentSettings(**data)
                logger.info(f"Loaded settings from {self.settings_file}")
            except Exception as e:
                logger.warning(f"Error loading settings: {e}, using defaults")
                self._settings = GeoAgentSettings()
        else:
            logger.info(f"Settings file not found, using defaults")
            self._settings = GeoAgentSettings()
            # Save defaults on first load
            self._save()

        return self._settings

    def _save(self):
        """Save settings to file"""
        if self._settings is None:
            return

        try:
            with open(self.settings_file, 'w') as f:
                json.dump(self._settings.model_dump(), f, indent=2)
            logger.info(f"Saved settings to {self.settings_file}")
        except Exception as e:
            logger.error(f"Error saving settings: {e}")

    # =========================================================================
    # Settings Getters
    # =========================================================================

    def get_all(self) -> GeoAgentSettings:
        """Get all settings"""
        return self._load()

    def get_datahub_url(self) -> str:
        """Get DataHub URL"""
        return self._load().datahub.url

    def get_datahub_default_provider(self) -> Optional[str]:
        """Get default DataHub data provider ID"""
        return self._load().datahub.default_provider_id

    def get_scaleout_url(self) -> str:
        """Get ScaleOut URL"""
        return self._load().scaleout.url

    def get_scaleout_auth(self) -> tuple:
        """Get ScaleOut authentication credentials"""
        settings = self._load()
        return (settings.scaleout.username, settings.scaleout.password)

    def get_scaleout_data_provider_id(self) -> Optional[str]:
        """Get ScaleOut data provider ID"""
        return self._load().scaleout.data_provider_id

    def get_scaleout_data_provider_url(self) -> Optional[str]:
        """Get ScaleOut data provider URL (base URL for VDS data)"""
        return self._load().scaleout.data_provider_url

    def get_osdu_url(self) -> str:
        """Get OSDU platform URL."""
        return self._load().osdu.url

    def get_osdu_partition(self) -> str:
        """Get OSDU data partition ID."""
        return self._load().osdu.data_partition_id

    def get_osdu_auth_config(self) -> Dict[str, Any]:
        """Get OSDU authentication configuration (tenant/client, no secret exposed)."""
        osdu = self._load().osdu
        return {
            "tenant_id": osdu.tenant_id,
            "client_id": osdu.client_id,
        }

    # =========================================================================
    # Settings Setters
    # =========================================================================

    def set_datahub_url(self, url: str):
        """Set DataHub URL"""
        settings = self._load()
        settings.datahub.url = url
        self._save()

    def set_datahub_default_provider(self, provider_id: Optional[str]):
        """Set default DataHub data provider ID"""
        settings = self._load()
        settings.datahub.default_provider_id = provider_id
        self._save()

    def set_scaleout_url(self, url: str):
        """Set ScaleOut URL"""
        settings = self._load()
        settings.scaleout.url = url
        self._save()

    def set_scaleout_auth(self, username: str, password: str):
        """Set ScaleOut authentication credentials"""
        settings = self._load()
        settings.scaleout.username = username
        settings.scaleout.password = password
        self._save()

    def set_scaleout_data_provider(self, provider_id: str, provider_url: str):
        """Set ScaleOut data provider"""
        settings = self._load()
        settings.scaleout.data_provider_id = provider_id
        settings.scaleout.data_provider_url = provider_url
        self._save()

    def get_osdu_active_profile(self) -> Optional[OSDUProfile]:
        """Get the active OSDU profile."""
        return self._load().osdu.get_active_profile()

    def set_osdu_active_profile(self, profile_name: str):
        """Switch the active OSDU profile."""
        settings = self._load()
        if profile_name not in settings.osdu.profiles:
            raise ValueError(f"Profile '{profile_name}' not found")
        settings.osdu.active_profile = profile_name
        self._save()

    def add_osdu_profile(self, profile: OSDUProfile):
        """Add or update an OSDU profile."""
        settings = self._load()
        settings.osdu.profiles[profile.name] = profile
        self._save()

    def set_osdu_url(self, url: str):
        """Set OSDU platform URL."""
        settings = self._load()
        settings.osdu.url = url
        self._save()

    def update_all(self, settings_dict: Dict[str, Any]):
        """Update all settings from a dictionary"""
        settings = self._load()

        # Update datahub settings
        if "datahub" in settings_dict:
            dh = settings_dict["datahub"]
            if "url" in dh:
                settings.datahub.url = dh["url"]
            if "default_provider_id" in dh:
                settings.datahub.default_provider_id = dh["default_provider_id"]

        # Update scaleout settings
        if "scaleout" in settings_dict:
            so = settings_dict["scaleout"]
            if "url" in so:
                settings.scaleout.url = so["url"]
            if "username" in so:
                settings.scaleout.username = so["username"]
            if "password" in so:
                settings.scaleout.password = so["password"]
            if "data_provider_id" in so:
                settings.scaleout.data_provider_id = so["data_provider_id"]
            if "data_provider_url" in so:
                settings.scaleout.data_provider_url = so["data_provider_url"]

        # Update OSDU settings
        if "osdu" in settings_dict:
            osdu = settings_dict["osdu"]
            if "url" in osdu:
                settings.osdu.url = osdu["url"]
            if "tenant_id" in osdu:
                settings.osdu.tenant_id = osdu["tenant_id"]
            if "client_id" in osdu:
                settings.osdu.client_id = osdu["client_id"]
            if "client_secret" in osdu:
                settings.osdu.client_secret = osdu["client_secret"]
            if "data_partition_id" in osdu:
                settings.osdu.data_partition_id = osdu["data_partition_id"]
            if "sdms_base_path" in osdu:
                settings.osdu.sdms_base_path = osdu["sdms_base_path"]

        self._save()

    # =========================================================================
    # Threshold Settings
    # =========================================================================

    def get_thresholds(self) -> Dict[str, Any]:
        """Get current threshold config as dict. Returns SDD defaults for any unset values."""
        settings = self._load()
        raw = settings.model_dump()
        stored = raw.get("thresholds", {})
        # Merge stored overrides onto SDD defaults
        config = ThresholdConfig.from_dict(stored) if stored else ThresholdConfig()
        return config.to_dict()

    def get_threshold_config(self) -> ThresholdConfig:
        """Get current thresholds as a ThresholdConfig dataclass (for ValidationPipeline)."""
        settings = self._load()
        raw = settings.model_dump()
        stored = raw.get("thresholds", {})
        return ThresholdConfig.from_dict(stored) if stored else ThresholdConfig()

    def set_thresholds(self, updates: Dict[str, Any]):
        """Partial-update thresholds. Merges updates onto current config and persists."""
        settings = self._load()
        raw = settings.model_dump()
        current = raw.get("thresholds", {})

        # Deep-merge each category
        for category, values in updates.items():
            if category not in current:
                current[category] = {}
            if isinstance(values, dict):
                current[category].update(values)
            else:
                current[category] = values

        settings.thresholds = current  # type: ignore[attr-defined]
        self._save()

    def reset_thresholds(self):
        """Reset all thresholds to SDD defaults by removing overrides."""
        settings = self._load()
        settings.thresholds = {}  # type: ignore[attr-defined]
        self._save()

    @staticmethod
    def get_default_thresholds() -> Dict[str, Any]:
        """Return SDD default thresholds (for UI comparison)."""
        return ThresholdConfig().to_dict()

    # =========================================================================
    # Activity Sync Settings
    # =========================================================================

    def get_activity_sync_enabled(self) -> bool:
        """Check if OSDU activity sync is enabled."""
        return self._load().activity_sync_enabled

    def set_activity_sync_enabled(self, enabled: bool):
        """Enable or disable OSDU activity sync."""
        settings = self._load()
        settings.activity_sync_enabled = enabled
        self._save()

    # =========================================================================
    # Validation Rule Overrides
    # =========================================================================

    def get_rule_overrides(self) -> Dict[str, bool]:
        """Return the user's rule_id → enabled override map."""
        return dict(self._load().validation_rules)

    def set_rule_overrides(self, overrides: Dict[str, bool]):
        """Partial-update validation rule overrides. Missing rule_ids retain
        whatever override was previously stored. Pass an empty dict to reset.
        """
        settings = self._load()
        current = dict(settings.validation_rules)
        current.update(overrides)
        settings.validation_rules = current
        self._save()

    def reset_rule_overrides(self):
        """Clear all user rule overrides; rules return to their defaults."""
        settings = self._load()
        settings.validation_rules = {}
        self._save()

    def reload(self):
        """Force reload settings from file"""
        self._settings = None
        self._load()


# Singleton instance
_settings_store: Optional[SettingsStore] = None


def get_settings_store() -> SettingsStore:
    """Get the settings store singleton"""
    global _settings_store
    if _settings_store is None:
        _settings_store = SettingsStore()
    return _settings_store
