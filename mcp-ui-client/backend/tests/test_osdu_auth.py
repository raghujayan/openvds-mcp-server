"""
Tests for OSDU Authentication — RED PHASE

All tests target the TokenProvider contract and AzureADTokenProvider.
These tests should FAIL until the implementation is complete.
"""

import time
import pytest
import httpx
import respx
from unittest.mock import patch

from app.osdu_auth import (
    TokenProvider,
    AzureADTokenProvider,
    ManualTokenProvider,
    get_token_provider,
    set_token_provider,
    reset_token_provider,
)
from app.models.osdu import OSDUAuthConfig

from tests.conftest import (
    OSDU_TENANT_ID,
    OSDU_CLIENT_ID,
    OSDU_TOKEN_URL,
    FAKE_ACCESS_TOKEN,
)


# =============================================================================
# Protocol Conformance
# =============================================================================

class TestTokenProviderProtocol:
    def test_azure_ad_is_token_provider(self):
        """AzureADTokenProvider must satisfy the TokenProvider protocol."""
        provider = AzureADTokenProvider(
            tenant_id="t", client_id="c", client_secret="s"
        )
        assert isinstance(provider, TokenProvider)

    def test_manual_is_token_provider(self):
        """ManualTokenProvider must satisfy the TokenProvider protocol."""
        provider = ManualTokenProvider(token="test-token")
        assert isinstance(provider, TokenProvider)


# =============================================================================
# AzureADTokenProvider — Token Acquisition
# =============================================================================

class TestAzureADTokenAcquisition:
    @respx.mock
    @pytest.mark.asyncio
    async def test_get_token_acquires_from_azure_ad(self, fake_token_response):
        """First call to get_token should POST to Azure AD token endpoint."""
        respx.post(OSDU_TOKEN_URL).mock(
            return_value=httpx.Response(200, json=fake_token_response)
        )

        provider = AzureADTokenProvider(
            tenant_id=OSDU_TENANT_ID,
            client_id=OSDU_CLIENT_ID,
            client_secret="test-secret",
        )
        token = await provider.get_token()

        assert token == FAKE_ACCESS_TOKEN
        assert respx.calls.call_count == 1

    @respx.mock
    @pytest.mark.asyncio
    async def test_get_token_sends_correct_form_data(self, fake_token_response):
        """Token request must include grant_type, client_id, client_secret, resource."""
        route = respx.post(OSDU_TOKEN_URL).mock(
            return_value=httpx.Response(200, json=fake_token_response)
        )

        provider = AzureADTokenProvider(
            tenant_id=OSDU_TENANT_ID,
            client_id=OSDU_CLIENT_ID,
            client_secret="my-secret",
        )
        await provider.get_token()

        request = route.calls[0].request
        body = request.content.decode()
        assert "grant_type=client_credentials" in body
        assert f"client_id={OSDU_CLIENT_ID}" in body
        assert "client_secret=my-secret" in body
        assert f"resource={OSDU_CLIENT_ID}" in body

    @respx.mock
    @pytest.mark.asyncio
    async def test_get_token_uses_custom_resource(self, fake_token_response):
        """When resource is explicitly set, use it instead of client_id."""
        route = respx.post(OSDU_TOKEN_URL).mock(
            return_value=httpx.Response(200, json=fake_token_response)
        )

        provider = AzureADTokenProvider(
            tenant_id=OSDU_TENANT_ID,
            client_id=OSDU_CLIENT_ID,
            client_secret="s",
            resource="custom-resource-id",
        )
        await provider.get_token()

        body = route.calls[0].request.content.decode()
        assert "resource=custom-resource-id" in body


# =============================================================================
# AzureADTokenProvider — Caching
# =============================================================================

class TestAzureADTokenCaching:
    @respx.mock
    @pytest.mark.asyncio
    async def test_second_call_returns_cached_token(self, fake_token_response):
        """Subsequent calls within TTL should return cached token, no new HTTP request."""
        respx.post(OSDU_TOKEN_URL).mock(
            return_value=httpx.Response(200, json=fake_token_response)
        )

        provider = AzureADTokenProvider(
            tenant_id=OSDU_TENANT_ID,
            client_id=OSDU_CLIENT_ID,
            client_secret="s",
        )

        token1 = await provider.get_token()
        token2 = await provider.get_token()

        assert token1 == token2
        assert respx.calls.call_count == 1  # only one HTTP call

    @respx.mock
    @pytest.mark.asyncio
    async def test_refresh_bypasses_cache(self, fake_token_response):
        """refresh() should always make a new HTTP request."""
        respx.post(OSDU_TOKEN_URL).mock(
            return_value=httpx.Response(200, json=fake_token_response)
        )

        provider = AzureADTokenProvider(
            tenant_id=OSDU_TENANT_ID,
            client_id=OSDU_CLIENT_ID,
            client_secret="s",
        )

        await provider.get_token()  # initial acquisition
        await provider.refresh()  # forced refresh

        assert respx.calls.call_count == 2


# =============================================================================
# AzureADTokenProvider — Expiry
# =============================================================================

class TestAzureADTokenExpiry:
    def test_is_expired_true_when_no_token(self):
        """Before any token acquisition, is_expired should return True."""
        provider = AzureADTokenProvider(
            tenant_id="t", client_id="c", client_secret="s"
        )
        assert provider.is_expired() is True

    @respx.mock
    @pytest.mark.asyncio
    async def test_is_expired_false_after_acquisition(self, fake_token_response):
        """After successful token acquisition, is_expired should return False."""
        respx.post(OSDU_TOKEN_URL).mock(
            return_value=httpx.Response(200, json=fake_token_response)
        )

        provider = AzureADTokenProvider(
            tenant_id=OSDU_TENANT_ID,
            client_id=OSDU_CLIENT_ID,
            client_secret="s",
        )
        await provider.get_token()

        assert provider.is_expired() is False

    @respx.mock
    @pytest.mark.asyncio
    async def test_auto_refresh_on_near_expiry(self, fake_token_response):
        """get_token should auto-refresh when token is past 80% of TTL."""
        # Token with 100 second TTL
        short_ttl_response = {**fake_token_response, "expires_in": 100}
        respx.post(OSDU_TOKEN_URL).mock(
            return_value=httpx.Response(200, json=short_ttl_response)
        )

        provider = AzureADTokenProvider(
            tenant_id=OSDU_TENANT_ID,
            client_id=OSDU_CLIENT_ID,
            client_secret="s",
        )

        await provider.get_token()  # initial: 1 call

        # Simulate time passing past 80% of TTL (80 seconds)
        provider._expires_at = time.time() - 1  # force expiry

        await provider.get_token()  # should trigger refresh: 2 calls

        assert respx.calls.call_count == 2


# =============================================================================
# AzureADTokenProvider — Error Handling
# =============================================================================

class TestAzureADTokenErrors:
    @respx.mock
    @pytest.mark.asyncio
    async def test_auth_failure_raises(self):
        """401 from Azure AD should raise an exception."""
        respx.post(OSDU_TOKEN_URL).mock(
            return_value=httpx.Response(401, json={
                "error": "invalid_client",
                "error_description": "Invalid client secret",
            })
        )

        provider = AzureADTokenProvider(
            tenant_id=OSDU_TENANT_ID,
            client_id=OSDU_CLIENT_ID,
            client_secret="wrong-secret",
        )

        with pytest.raises(Exception):
            await provider.get_token()

    @respx.mock
    @pytest.mark.asyncio
    async def test_network_error_raises(self):
        """Network connectivity failure should raise."""
        respx.post(OSDU_TOKEN_URL).mock(side_effect=httpx.ConnectError("Connection refused"))

        provider = AzureADTokenProvider(
            tenant_id=OSDU_TENANT_ID,
            client_id=OSDU_CLIENT_ID,
            client_secret="s",
        )

        with pytest.raises(Exception):
            await provider.get_token()

    @respx.mock
    @pytest.mark.asyncio
    async def test_malformed_response_raises(self):
        """Non-JSON or missing access_token in response should raise."""
        respx.post(OSDU_TOKEN_URL).mock(
            return_value=httpx.Response(200, text="not json")
        )

        provider = AzureADTokenProvider(
            tenant_id=OSDU_TENANT_ID,
            client_id=OSDU_CLIENT_ID,
            client_secret="s",
        )

        with pytest.raises(Exception):
            await provider.get_token()


# =============================================================================
# ManualTokenProvider
# =============================================================================

class TestManualTokenProvider:
    @pytest.mark.asyncio
    async def test_returns_provided_token(self):
        """get_token should return the manually provided token."""
        provider = ManualTokenProvider(token="my-manual-token")
        token = await provider.get_token()
        assert token == "my-manual-token"

    @pytest.mark.asyncio
    async def test_refresh_returns_same_token(self):
        """refresh() on manual provider returns the same token (no rotation)."""
        provider = ManualTokenProvider(token="static-token")
        token = await provider.refresh()
        assert token == "static-token"

    def test_never_expired(self):
        """Manual tokens are never considered expired (user manages lifecycle)."""
        provider = ManualTokenProvider(token="t")
        assert provider.is_expired() is False


# =============================================================================
# Singleton Factory
# =============================================================================

class TestTokenProviderFactory:
    def setup_method(self):
        reset_token_provider()

    def teardown_method(self):
        reset_token_provider()

    def test_initially_none(self):
        assert get_token_provider() is None

    def test_set_and_get(self):
        provider = ManualTokenProvider(token="test")
        set_token_provider(provider)
        assert get_token_provider() is provider

    def test_reset_clears(self):
        set_token_provider(ManualTokenProvider(token="test"))
        reset_token_provider()
        assert get_token_provider() is None
