"""
OSDU Authentication — Token Provider for Azure ADME

Provides OAuth2 token acquisition and lifecycle management for OSDU API access.
Supports Azure AD client_credentials grant (service-to-service).

Usage:
    provider = AzureADTokenProvider(
        tenant_id="...", client_id="...", client_secret="..."
    )
    token = await provider.get_token()
"""

import time
import logging
from typing import Optional, Protocol, runtime_checkable

import httpx

from .models.osdu import OSDUAuthConfig, OSDUTokenResponse

logger = logging.getLogger("osdu-auth")


# =============================================================================
# Token Provider Protocol
# =============================================================================

@runtime_checkable
class TokenProvider(Protocol):
    """Protocol defining the contract for OSDU token providers.

    Any token provider must implement:
    - get_token(): Returns a valid access token (may use cache)
    - refresh(): Forces a new token acquisition
    - is_expired(): Checks if the current token has expired
    """

    async def get_token(self) -> str:
        """Get a valid access token. Returns cached token if not expired."""
        ...

    async def refresh(self) -> str:
        """Force acquisition of a new token, bypassing cache."""
        ...

    def is_expired(self) -> bool:
        """Check if the current cached token has expired."""
        ...


# =============================================================================
# Azure AD Token Provider (ADME)
# =============================================================================

class AzureADTokenProvider:
    """Token provider for Azure AD / ADME M23.

    Implements client_credentials OAuth2 grant flow.
    Caches tokens and auto-refreshes at 80% of TTL.
    """

    def __init__(
        self,
        tenant_id: str,
        client_id: str,
        client_secret: str,
        resource: Optional[str] = None,
        token_url: Optional[str] = None,
    ):
        self._config = OSDUAuthConfig(
            tenant_id=tenant_id,
            client_id=client_id,
            client_secret=client_secret,
            resource=resource,
            token_url=token_url,
        )
        self._access_token: Optional[str] = None
        self._expires_at: float = 0.0
        self._refresh_margin: float = 0.8  # refresh at 80% of TTL
        self._http_client = httpx.AsyncClient(verify=False)

    async def get_token(self) -> str:
        """Get a valid access token. Refreshes if expired or near-expiry."""
        if self._access_token is None or self.is_expired():
            token_response = await self._acquire_token()
            self._access_token = token_response.access_token
            self._expires_at = time.time() + (token_response.expires_in * self._refresh_margin)
        return self._access_token

    async def refresh(self) -> str:
        """Force a new token acquisition from Azure AD."""
        token_response = await self._acquire_token()
        self._access_token = token_response.access_token
        self._expires_at = time.time() + (token_response.expires_in * self._refresh_margin)
        return self._access_token

    def is_expired(self) -> bool:
        """Check if the current token has expired or is near expiry."""
        if self._access_token is None:
            return True
        return time.time() >= self._expires_at

    async def _acquire_token(self) -> OSDUTokenResponse:
        """Execute the client_credentials grant against Azure AD."""
        response = await self._http_client.post(
            self._config.effective_token_url,
            data={
                "grant_type": "client_credentials",
                "client_id": self._config.client_id,
                "client_secret": self._config.client_secret,
                "resource": self._config.effective_resource,
            },
        )
        response.raise_for_status()
        return OSDUTokenResponse(**response.json())


# =============================================================================
# Manual Token Provider (for dev/testing)
# =============================================================================

class ManualTokenProvider:
    """Token provider that uses a manually-supplied bearer token.

    Useful for development and testing when a token is obtained
    outside the application (e.g., from Postman or CLI).
    """

    def __init__(self, token: str):
        self._token = token

    async def get_token(self) -> str:
        return self._token

    async def refresh(self) -> str:
        return self._token

    def is_expired(self) -> bool:
        return False


# =============================================================================
# Factory
# =============================================================================

_token_provider: Optional[TokenProvider] = None


def get_token_provider() -> Optional[TokenProvider]:
    """Get the current token provider singleton."""
    return _token_provider


def set_token_provider(provider: TokenProvider) -> None:
    """Set the token provider singleton."""
    global _token_provider
    _token_provider = provider


def reset_token_provider() -> None:
    """Clear the token provider singleton."""
    global _token_provider
    _token_provider = None
