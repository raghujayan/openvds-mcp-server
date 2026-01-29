"""
Settings API Router

REST API endpoints for managing GeoAgent settings including
DataHub configuration, ScaleOut configuration, and data provider selection.
"""

import logging
from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse, HTMLResponse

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
            }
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
# DataHub SSO Authentication
# =============================================================================

# Store tokens in memory (in production, use secure session storage)
_datahub_tokens: Dict[str, str] = {}


@router.get("/datahub/login")
async def datahub_login():
    """
    Initiate DataHub SSO login.

    Redirects to DataHub's OAuth login page, which will redirect to Microsoft SSO.
    After authentication, user is redirected back to /api/settings/datahub/callback.
    """
    store = get_settings_store()
    datahub_url = store.get_datahub_url()

    # Callback URL - where DataHub will redirect after SSO
    callback_url = "http://localhost:8000/api/settings/datahub/callback"

    # Redirect to DataHub login
    login_url = f"{datahub_url}/auth/login?callback_url={callback_url}"

    return RedirectResponse(url=login_url)


@router.get("/datahub/callback")
async def datahub_callback(
    request: Request,
    code: Optional[str] = None,
    token: Optional[str] = None,
    access_token: Optional[str] = None,
    id_token: Optional[str] = None,
    error: Optional[str] = None
):
    """
    Handle DataHub SSO callback.

    DataHub redirects here after successful authentication with a token or code.
    """

    # Log all query params for debugging
    all_params = dict(request.query_params)
    logger.info(f"DataHub callback received params: {all_params}")

    if error:
        return HTMLResponse(content=f"""
        <html>
        <head><title>Authentication Failed</title></head>
        <body style="font-family: sans-serif; padding: 40px; background: #2c323a; color: #fff;">
            <h2>Authentication Failed</h2>
            <p style="color: #ef4444;">{error}</p>
            <p>You can close this window.</p>
            <script>
                if (window.opener) {{
                    window.opener.postMessage({{ type: 'datahub-auth-error', error: '{error}' }}, '*');
                    setTimeout(() => window.close(), 2000);
                }}
            </script>
        </body>
        </html>
        """, status_code=400)

    # Try various token formats DataHub might send
    auth_token = access_token or token or code or id_token

    # Also check for token in fragment (won't be in query params, but log for debugging)
    if not auth_token:
        # Check if there's any token-like parameter
        for key, value in all_params.items():
            if 'token' in key.lower() or key == 'code':
                auth_token = value
                break

    if auth_token:
        _datahub_tokens['current'] = auth_token
        logger.info(f"DataHub authentication successful, token length: {len(auth_token)}")

        return HTMLResponse(content="""
        <html>
        <head><title>Authentication Successful</title></head>
        <body style="font-family: sans-serif; padding: 40px; background: #2c323a; color: #fff;">
            <h2 style="color: #22c55e;">Authentication Successful!</h2>
            <p>You are now logged in to DataHub.</p>
            <p>This window will close automatically...</p>
            <script>
                if (window.opener) {
                    window.opener.postMessage({ type: 'datahub-auth-success' }, '*');
                    setTimeout(() => window.close(), 1500);
                }
            </script>
        </body>
        </html>
        """)

    # No token received - show what we got and provide manual option
    params_str = ", ".join(f"{k}={v[:20]}..." if len(str(v)) > 20 else f"{k}={v}" for k, v in all_params.items()) if all_params else "none"
    logger.warning(f"DataHub callback received no token. Params: {params_str}")

    return HTMLResponse(content=f"""
    <html>
    <head><title>Authentication</title></head>
    <body style="font-family: sans-serif; padding: 40px; background: #2c323a; color: #fff;">
        <h2>Authentication Callback</h2>
        <p style="color: #f59e0b;">No authentication token received from DataHub.</p>
        <p style="color: #9ca3af; font-size: 13px;">Received parameters: {params_str}</p>
        <p style="margin-top: 20px;">DataHub may use cookie-based authentication. Try accessing DataHub directly:</p>
        <a href="https://datahub-qa-uat-1-1-31.azure.bluware.com" target="_blank"
           style="color: #3b82f6; text-decoration: underline;">
            Open DataHub
        </a>
        <p style="margin-top: 20px; color: #9ca3af;">After logging in to DataHub, close this window and try again.</p>
        <button onclick="window.close()" style="margin-top: 20px; padding: 10px 20px; background: #4b5563; border: none; border-radius: 6px; color: #fff; cursor: pointer;">
            Close Window
        </button>
    </body>
    </html>
    """)


@router.get("/datahub/auth-status")
async def datahub_auth_status() -> Dict[str, Any]:
    """Check if user is authenticated with DataHub."""
    is_authenticated = 'current' in _datahub_tokens and bool(_datahub_tokens['current'])
    return {
        "authenticated": is_authenticated
    }


@router.post("/datahub/logout")
async def datahub_logout() -> Dict[str, Any]:
    """Clear DataHub authentication."""
    if 'current' in _datahub_tokens:
        del _datahub_tokens['current']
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
                error_msg = "DataHub requires authentication. Click 'Login with SSO' to authenticate."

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
