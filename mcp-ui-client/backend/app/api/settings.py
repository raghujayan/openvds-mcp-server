"""
Settings API Router

REST API endpoints for managing GeoAgent settings including
DataHub configuration, ScaleOut configuration, and data provider selection.
"""

import logging
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field

from fastapi import APIRouter, HTTPException, Request

from ..settings_store import get_settings_store
from ..datahub_client import get_datahub_client, reset_datahub_client

logger = logging.getLogger("settings-api")

router = APIRouter(prefix="/api/settings", tags=["settings"])

# =============================================================================
# Request/Response Models
# =============================================================================

class DataHubSettingsModel(BaseModel):
    url: str = Field(..., description="DataHub URL")
    default_provider_id: Optional[str] = Field(None, description="Default data provider ID")


class ScaleOutSettingsModel(BaseModel):
    url: str = Field(..., description="ScaleOut URL")
    username: Optional[str] = Field(None, description="ScaleOut username")
    password: Optional[str] = Field(None, description="ScaleOut password")
    data_provider_id: Optional[str] = Field(None, description="Data provider ID for VDS storage")
    data_provider_url: Optional[str] = Field(None, description="Data provider URL for VDS storage")


class UpdateSettingsRequest(BaseModel):
    datahub: Optional[DataHubSettingsModel] = None
    scaleout: Optional[ScaleOutSettingsModel] = None


class DataProviderInfo(BaseModel):
    id: str
    name: str
    type: str
    url: Optional[str] = None
    bucket: Optional[str] = None
    region: Optional[str] = None


class TestConnectionRequest(BaseModel):
    url: str = Field(..., description="DataHub URL to test")


# =============================================================================
# Settings Endpoints
# =============================================================================

@router.get("")
async def get_settings() -> Dict[str, Any]:
    """
    Get all GeoAgent settings.

    Returns current configuration for DataHub, ScaleOut, and data providers.
    """
    try:
        store = get_settings_store()
        settings = store.get_all()

        # Build OSDU profiles without exposing secrets
        osdu_profiles = {}
        for name, profile in settings.osdu.profiles.items():
            osdu_profiles[name] = {
                "name": profile.name,
                "url": profile.url,
                "tenant_id": profile.tenant_id,
                "client_id": profile.client_id,
                "data_partition_id": profile.data_partition_id,
                "has_credentials": profile.has_credentials,
            }

        return {
            "datahub": {
                "url": settings.datahub.url,
                "default_provider_id": settings.datahub.default_provider_id
            },
            "scaleout": {
                "url": settings.scaleout.url,
                "username": settings.scaleout.username,
                # Don't expose password in full, just indicate if set
                "password_set": bool(settings.scaleout.password),
                "data_provider_id": settings.scaleout.data_provider_id,
                "data_provider_url": settings.scaleout.data_provider_url
            },
            "osdu": {
                "url": settings.osdu.url,
                "tenant_id": settings.osdu.tenant_id,
                "client_id": settings.osdu.client_id,
                "data_partition_id": settings.osdu.data_partition_id,
                "sdms_base_path": settings.osdu.sdms_base_path,
                "active_profile": settings.osdu.active_profile,
                "profiles": osdu_profiles,
            },
            "thresholds": store.get_thresholds(),
        }
    except Exception as e:
        logger.error(f"Error getting settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("")
async def update_settings(request: UpdateSettingsRequest) -> Dict[str, Any]:
    """
    Update GeoAgent settings.

    Updates DataHub and/or ScaleOut configuration.
    """
    try:
        store = get_settings_store()

        # Build update dictionary
        update_dict = {}

        if request.datahub:
            update_dict["datahub"] = {
                "url": request.datahub.url,
                "default_provider_id": request.datahub.default_provider_id
            }
            # Reset DataHub client so it picks up new URL
            reset_datahub_client()

        if request.scaleout:
            scaleout_update = {"url": request.scaleout.url}
            if request.scaleout.username:
                scaleout_update["username"] = request.scaleout.username
            if request.scaleout.password:
                scaleout_update["password"] = request.scaleout.password
            if request.scaleout.data_provider_id:
                scaleout_update["data_provider_id"] = request.scaleout.data_provider_id
            if request.scaleout.data_provider_url:
                scaleout_update["data_provider_url"] = request.scaleout.data_provider_url
            update_dict["scaleout"] = scaleout_update

        store.update_all(update_dict)

        logger.info(f"Settings updated: {list(update_dict.keys())}")

        return {
            "success": True,
            "message": "Settings updated successfully",
            "updated": list(update_dict.keys())
        }
    except Exception as e:
        logger.error(f"Error updating settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# DataHub Endpoints
# =============================================================================

# =============================================================================
# Threshold Endpoints
# =============================================================================

@router.get("/thresholds")
async def get_thresholds() -> Dict[str, Any]:
    """
    Get current VERITY thresholds alongside SDD defaults.

    Returns both the active thresholds and the SDD defaults so the UI
    can show which values have been customized.
    """
    try:
        store = get_settings_store()
        return {
            "thresholds": store.get_thresholds(),
            "defaults": store.get_default_thresholds(),
        }
    except Exception as e:
        logger.error(f"Error getting thresholds: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/thresholds")
async def update_thresholds(request: Request) -> Dict[str, Any]:
    """
    Partial-update VERITY thresholds.

    Accepts a dict of category → {field: value} overrides. Only the provided
    fields are changed; everything else retains its current value.
    """
    try:
        body = await request.json()
        store = get_settings_store()
        store.set_thresholds(body)
        logger.info(f"Thresholds updated: {list(body.keys())}")
        return {"success": True, "updated": list(body.keys())}
    except Exception as e:
        logger.error(f"Error updating thresholds: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/thresholds/reset")
async def reset_thresholds() -> Dict[str, Any]:
    """Reset all VERITY thresholds to SDD defaults."""
    try:
        store = get_settings_store()
        store.reset_thresholds()
        logger.info("Thresholds reset to SDD defaults")
        return {"success": True, "message": "Thresholds reset to SDD defaults"}
    except Exception as e:
        logger.error(f"Error resetting thresholds: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/validation-rules")
async def get_validation_rules() -> Dict[str, Any]:
    """
    List every known validation rule with its effective enabled state.

    Returns [{rule_id, name, category, tier, source, source_url,
             default_enabled, enabled}].
    `enabled` is the effective state (user override or default).
    """
    try:
        from verity.core.rule_engine import _MVP_RULES
        store = get_settings_store()
        overrides = store.get_rule_overrides()
        rules_out = []
        for rule, _ in _MVP_RULES:
            rid = rule.rule_id
            rules_out.append({
                "rule_id": rid,
                "name": rule.name or rid,
                "category": rule.category,
                "tier": rule.enforcement_tier,
                "trigger_condition": rule.trigger_condition,
                "source": rule.source,
                "source_url": rule.source_url,
                "default_enabled": rule.default_enabled,
                "enabled": overrides.get(rid, rule.default_enabled),
            })
        return {"rules": rules_out}
    except Exception as e:
        logger.error(f"Error getting validation rules: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/validation-rules")
async def update_validation_rules(request: Request) -> Dict[str, Any]:
    """
    Partial-update validation rule enabled state.

    Accepts {rule_id: bool}. Omitted rule_ids keep their current override.
    Takes effect on the next validation run — no restart needed.
    """
    try:
        body = await request.json()
        # Coerce: only accept known rule_ids and bool values
        from verity.core.rule_engine import _MVP_RULES
        known = {rule.rule_id for rule, _ in _MVP_RULES}
        cleaned: Dict[str, bool] = {}
        for rid, val in body.items():
            if rid in known and isinstance(val, bool):
                cleaned[rid] = val
        store = get_settings_store()
        store.set_rule_overrides(cleaned)
        logger.info(f"Validation rule overrides updated: {cleaned}")
        return {"success": True, "updated": list(cleaned.keys())}
    except Exception as e:
        logger.error(f"Error updating validation rules: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/validation-rules/reset")
async def reset_validation_rules() -> Dict[str, Any]:
    """Clear all rule overrides; every rule returns to its default_enabled."""
    try:
        store = get_settings_store()
        store.reset_rule_overrides()
        logger.info("Validation rule overrides cleared")
        return {"success": True, "message": "All rules reverted to defaults"}
    except Exception as e:
        logger.error(f"Error resetting validation rules: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/datahub/providers")
async def list_datahub_providers() -> Dict[str, Any]:
    """
    List data providers from DataHub.

    Returns all data providers accessible through the configured DataHub instance.
    """
    try:
        store = get_settings_store()
        datahub_url = store.get_datahub_url()

        # Get token if authenticated
        token = get_datahub_token()

        client = get_datahub_client(base_url=datahub_url, token=token)
        providers = await client.list_data_providers()

        return {
            "datahub_url": datahub_url,
            "count": len(providers),
            "providers": [
                {
                    "id": p.id,
                    "name": p.name,
                    "type": p.type,
                    "url": p.url,
                    "bucket": p.bucket,
                    "region": p.region
                }
                for p in providers
            ]
        }
    except Exception as e:
        logger.error(f"Error listing DataHub providers: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# DataHub Authentication (Manual Token)
# =============================================================================

# In-memory token storage
_datahub_tokens: Dict[str, Any] = {}


@router.get("/datahub/login-url")
async def get_datahub_login_url() -> Dict[str, Any]:
    """
    Get the DataHub login URL for manual browser login.

    The user should open this URL, complete SSO, then extract the
    auth token from browser DevTools to paste into the token field.
    """
    store = get_settings_store()
    datahub_url = store.get_datahub_url()
    return {
        "url": datahub_url,
        "instructions": [
            "1. Click 'Open DataHub' to log in via Microsoft SSO",
            "2. After login, open DevTools (F12) > Network tab",
            "3. Refresh the DataHub page",
            "4. Click any API request (e.g. data-providers)",
            "5. Find the 'Authorization' header in the request headers",
            "6. Copy the token value (after 'Bearer ')",
            "7. Paste it in the token field below",
        ],
    }


@router.post("/datahub/cli-token")
async def datahub_cli_token(request: Request) -> Dict[str, Any]:
    """
    Set DataHub token from manual entry.

    Accepts a Bearer token string and stores it for DataHub API calls.
    """
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    token = body.get("token", "").strip()

    if not token:
        return {
            "success": False,
            "error": "No token provided.",
            "hint": "Use 'Login with Microsoft' or paste a Bearer token.",
        }

    # Store the token
    _datahub_tokens['current'] = token
    _datahub_tokens['auth_method'] = 'manual'
    reset_datahub_client()

    logger.info(f"Token set via manual entry, length: {len(token)}")
    return {
        "success": True,
        "auth_method": "manual",
        "message": "Token set successfully",
    }


@router.get("/datahub/auth-status")
async def datahub_auth_status() -> Dict[str, Any]:
    """Check if user is authenticated with DataHub."""
    token = _datahub_tokens.get('current')
    is_authenticated = bool(token)

    result: Dict[str, Any] = {"authenticated": is_authenticated}

    if is_authenticated:
        auth_method = _datahub_tokens.get('auth_method', 'unknown')
        result["auth_method"] = auth_method

    return result


@router.post("/datahub/logout")
async def datahub_logout() -> Dict[str, Any]:
    """Clear DataHub authentication."""
    _datahub_tokens.clear()
    reset_datahub_client()
    return {"success": True, "message": "Logged out from DataHub"}


def get_datahub_token() -> Optional[str]:
    """Get the current DataHub auth token."""
    return _datahub_tokens.get('current')


@router.post("/datahub/test")
async def test_datahub_connection(request: TestConnectionRequest) -> Dict[str, Any]:
    """
    Test connection to a DataHub instance.

    Args:
        url: DataHub URL to test

    Returns:
        Connection status and provider count
    """
    try:
        # Get token if authenticated
        token = get_datahub_token()

        client = get_datahub_client(base_url=request.url, token=token)
        result = await client.test_connection()

        return result
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error testing DataHub connection: {error_msg}")

        # Provide more helpful error messages
        if "authentication" in error_msg.lower() or "redirect" in error_msg.lower():
            # Check if user is authenticated
            if get_datahub_token():
                error_msg = "Authentication token may have expired. Please login again."
            else:
                error_msg = "DataHub requires authentication. Open DataHub to login via SSO, then paste the Bearer token."

        return {
            "connected": False,
            "url": request.url,
            "error": error_msg
        }


@router.get("/datahub/vds/{provider_id}")
async def list_vds_datasets(provider_id: str, path: str = "") -> Dict[str, Any]:
    """
    List VDS datasets from a DataHub data provider.

    Args:
        provider_id: Data provider ID
        path: Optional path prefix to filter

    Returns:
        List of VDS datasets
    """
    try:
        store = get_settings_store()
        datahub_url = store.get_datahub_url()

        client = get_datahub_client(base_url=datahub_url)
        datasets = await client.list_vds_datasets(dp_id=provider_id, path=path)

        return {
            "provider_id": provider_id,
            "path": path,
            "count": len(datasets),
            "datasets": [
                {
                    "name": d.name,
                    "path": d.path,
                    "url": d.url,
                    "size": d.size,
                    "modified": d.modified
                }
                for d in datasets
            ]
        }
    except Exception as e:
        logger.error(f"Error listing VDS datasets: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Quick Access Helpers
# =============================================================================

@router.get("/scaleout/vds-base-url")
async def get_scaleout_vds_base_url() -> Dict[str, Any]:
    """
    Get the current VDS base URL for ScaleOut workflows.

    This is used by the ScaleOut tools to construct VDS URLs.
    """
    try:
        store = get_settings_store()
        return {
            "data_provider_id": store.get_scaleout_data_provider_id(),
            "data_provider_url": store.get_scaleout_data_provider_url()
        }
    except Exception as e:
        logger.error(f"Error getting ScaleOut VDS base URL: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/scaleout/vds-base-url")
async def set_scaleout_vds_base_url(
    provider_id: str,
    provider_url: str
) -> Dict[str, Any]:
    """
    Set the VDS base URL for ScaleOut workflows.

    Args:
        provider_id: Data provider ID
        provider_url: Data provider URL (base URL for VDS storage)
    """
    try:
        store = get_settings_store()
        store.set_scaleout_data_provider(provider_id, provider_url)

        return {
            "success": True,
            "data_provider_id": provider_id,
            "data_provider_url": provider_url
        }
    except Exception as e:
        logger.error(f"Error setting ScaleOut VDS base URL: {e}")
        raise HTTPException(status_code=500, detail=str(e))
