"""
OSDU Settings API Router

REST API endpoints for managing OSDU platform configuration:
- View/update OSDU connection settings
- Test OSDU connectivity
- Manage OSDU authentication tokens
- Check auth status

Follows the same pattern as settings.py (DataHub/ScaleOut settings).
"""

import logging
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field

from fastapi import APIRouter, HTTPException, Request

from ..settings_store import SettingsStore, get_settings_store

logger = logging.getLogger("osdu-settings-api")

router = APIRouter(prefix="/api/settings/osdu", tags=["osdu-settings"])


# =============================================================================
# In-memory token storage (same pattern as DataHub)
# =============================================================================

_osdu_tokens: Dict[str, Any] = {}


def _get_store() -> SettingsStore:
    """Get the settings store. Separated for test patching."""
    return get_settings_store()


def initialize_osdu_from_profile(profile) -> None:
    """Initialize OSDU client from a profile with client_credentials.

    Creates AzureADTokenProvider + OSDUClient + ActivityManager singletons.
    Skips if profile has no credentials.
    """
    from ..osdu_auth import AzureADTokenProvider, set_token_provider
    from ..osdu_client import OSDUClient, set_osdu_client
    from ..osdu_activity import ActivityManager, set_activity_manager

    if not profile.has_credentials:
        logger.info(f"Profile '{profile.name}' has no credentials, skipping auto-init")
        return

    # Create token provider with client_credentials
    provider = AzureADTokenProvider(
        tenant_id=profile.tenant_id,
        client_id=profile.client_id,
        client_secret=profile.client_secret,
    )
    set_token_provider(provider)

    # Create OSDU client
    client = OSDUClient(
        base_url=profile.url,
        data_partition_id=profile.data_partition_id,
        token_provider=provider,
    )
    set_osdu_client(client)

    # Create Activity Manager
    manager = ActivityManager(
        client=client,
        data_partition_id=profile.data_partition_id,
    )
    set_activity_manager(manager)
    logger.info(f"OSDU initialized from profile '{profile.name}': {profile.url}")


def _initialize_osdu_client() -> None:
    """Create and set the OSDUClient singleton using current settings and token provider."""
    from ..osdu_auth import get_token_provider
    from ..osdu_client import OSDUClient, set_osdu_client
    from ..osdu_activity import ActivityManager, set_activity_manager

    store = _get_store()
    settings = store.get_all()
    provider = get_token_provider()

    if not settings.osdu.url:
        logger.warning("OSDU URL not configured, skipping client initialization")
        return

    client = OSDUClient(
        base_url=settings.osdu.url,
        data_partition_id=settings.osdu.data_partition_id,
        token_provider=provider,
    )
    set_osdu_client(client)

    # Also initialize ActivityManager
    manager = ActivityManager(
        client=client,
        data_partition_id=settings.osdu.data_partition_id,
    )
    set_activity_manager(manager)
    logger.info(f"OSDU client initialized: {settings.osdu.url} (partition: {settings.osdu.data_partition_id})")


# =============================================================================
# Settings Endpoints
# =============================================================================

@router.get("")
async def get_osdu_settings() -> Dict[str, Any]:
    """
    GET /api/settings/osdu — return OSDU configuration.

    Returns URL, partition, tenant/client IDs.
    Does NOT expose client_secret.
    """
    store = _get_store()
    settings = store.get_all()
    # Build profiles dict without exposing client_secret
    profiles = {}
    for name, profile in settings.osdu.profiles.items():
        profiles[name] = {
            "name": profile.name,
            "url": profile.url,
            "tenant_id": profile.tenant_id,
            "client_id": profile.client_id,
            "data_partition_id": profile.data_partition_id,
            "has_credentials": profile.has_credentials,
        }
    return {
        "url": settings.osdu.url,
        "tenant_id": settings.osdu.tenant_id,
        "client_id": settings.osdu.client_id,
        "data_partition_id": settings.osdu.data_partition_id,
        "sdms_base_path": settings.osdu.sdms_base_path,
        "active_profile": settings.osdu.active_profile,
        "profiles": profiles,
    }


@router.put("")
async def update_osdu_settings(request: Request) -> Dict[str, Any]:
    """
    PUT /api/settings/osdu — update OSDU configuration.

    Accepts partial updates (only provided fields are changed).
    """
    body = await request.json()
    store = _get_store()
    store.update_all({"osdu": body})
    # Reinitialize client if token provider exists (URL/partition may have changed)
    from ..osdu_auth import get_token_provider
    if get_token_provider():
        _initialize_osdu_client()
    return {"success": True}


# =============================================================================
# Connectivity
# =============================================================================

@router.post("/test")
async def test_osdu_connection() -> Dict[str, Any]:
    """
    POST /api/settings/osdu/test — test connectivity to OSDU platform.

    Attempts a lightweight Search query to verify the connection.
    """
    from ..osdu_client import get_osdu_client
    client = get_osdu_client()
    if not client:
        return {"connected": False, "message": "OSDU client not configured"}
    return await client.test_connection()


# =============================================================================
# Authentication
# =============================================================================

@router.get("/auth-status")
async def get_osdu_auth_status() -> Dict[str, Any]:
    """
    GET /api/settings/osdu/auth-status — check current auth state.

    Returns whether a token is available and the auth method.
    """
    from ..osdu_auth import get_token_provider
    provider = get_token_provider()
    if provider is None:
        return {"authenticated": False, "method": None}
    return {
        "authenticated": not provider.is_expired(),
        "method": type(provider).__name__,
    }


@router.post("/token")
async def set_osdu_token(request: Request) -> Dict[str, Any]:
    """
    POST /api/settings/osdu/token — set a manual Bearer token.

    Used when the user pastes a token from browser DevTools or
    obtains one through external means (az cli, etc.).
    """
    from ..osdu_auth import ManualTokenProvider, set_token_provider
    body = await request.json()
    token = body.get("token", "")
    if not token:
        raise HTTPException(status_code=400, detail="Token is required")
    provider = ManualTokenProvider(token=token)
    set_token_provider(provider)
    _osdu_tokens["manual"] = token
    # Initialize/reinitialize the OSDU client with the new token
    _initialize_osdu_client()
    return {"success": True}


# =============================================================================
# Cache Management
# =============================================================================

@router.post("/clear-cache")
async def clear_osdu_cache() -> Dict[str, Any]:
    """
    POST /api/settings/osdu/clear-cache — purge all cached OSDU data.

    Forces fresh fetches on next API calls.
    """
    from ..osdu_client import get_osdu_client
    client = get_osdu_client()
    if client:
        client.clear_cache()
    return {"success": True, "message": "OSDU cache cleared"}


@router.get("/cache-stats")
async def get_osdu_cache_stats() -> Dict[str, Any]:
    """
    GET /api/settings/osdu/cache-stats — return cache hit/miss statistics.
    """
    from ..osdu_client import get_osdu_client
    client = get_osdu_client()
    if not client:
        return {"hits": 0, "misses": 0, "size": 0, "message": "Client not configured"}
    return client.cache_stats()


# =============================================================================
# Hard Reset
# =============================================================================

@router.post("/hard-reset")
async def osdu_hard_reset() -> Dict[str, Any]:
    """
    POST /api/settings/osdu/hard-reset — force token refresh, clear all caches,
    and reconfigure the MCP server with fresh credentials.

    Use this when SDMS calls fail due to stale tokens or cached VDS handles.
    """
    from ..osdu_auth import get_token_provider
    from ..osdu_client import get_osdu_client
    from ..mcp_client import get_mcp_client

    provider = get_token_provider()
    if not provider:
        return {"success": False, "message": "No OSDU token provider configured"}

    # 1. Force a fresh token from Azure AD
    try:
        new_token = await provider.refresh()
    except Exception as e:
        return {"success": False, "message": f"Token refresh failed: {e}"}

    # 2. Reinitialize the OSDU REST client with the fresh provider
    _initialize_osdu_client()

    # 3. Clear the OSDU search cache
    client = get_osdu_client()
    if client:
        client.clear_cache()

    # 4. Reconfigure the MCP server with fresh token + credentials
    #    This also causes the MCP SyncTokenProvider to be recreated,
    #    and the VDS handle cache TTL will evict stale handles on next access.
    store = _get_store()
    profile = store.get_osdu_active_profile()
    if profile and profile.has_credentials:
        try:
            mcp = await get_mcp_client()
            if mcp and mcp.is_connected:
                await mcp.call_tool("configure_cloud_access", {
                    "osdu_url": profile.url,
                    "osdu_token": new_token,
                    "osdu_client_id": profile.client_id,
                    "osdu_client_secret": profile.client_secret,
                    "osdu_tenant_id": profile.tenant_id,
                })
                logger.info("Hard reset: MCP server reconfigured with fresh token")
        except Exception as e:
            logger.warning(f"Hard reset: MCP reconfiguration failed: {e}")
            return {"success": True, "message": f"Token refreshed, but MCP reconfiguration failed: {e}"}

    logger.info("Hard reset: token refreshed, caches cleared, MCP reconfigured")
    return {"success": True, "message": "Token refreshed, caches cleared, MCP server reconfigured"}
