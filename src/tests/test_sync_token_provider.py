"""
Tests for SyncTokenProvider — RED PHASE

Regression test for the token refresh bug: Azure AD returns expires_in
as a string, not an int. SyncTokenProvider must handle both.
"""

import time
import pytest
from unittest.mock import patch, MagicMock
import json

from vds_connection import SyncTokenProvider


class TestSyncTokenProvider:
    def test_handles_string_expires_in(self):
        """Azure AD returns expires_in as string '3599'. Must not crash."""
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({
            "access_token": "test-token-123",
            "expires_in": "3599",  # STRING, not int
            "token_type": "Bearer",
        }).encode()

        with patch("vds_connection.urllib.request.urlopen", return_value=mock_response):
            provider = SyncTokenProvider(
                tenant_id="test-tenant",
                client_id="test-client",
                client_secret="test-secret",
            )
            token = provider()
            assert token == "test-token-123"
            assert provider._expires_at > time.time()

    def test_handles_int_expires_in(self):
        """Also works when expires_in is a proper int."""
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({
            "access_token": "test-token-456",
            "expires_in": 3599,  # int
            "token_type": "Bearer",
        }).encode()

        with patch("vds_connection.urllib.request.urlopen", return_value=mock_response):
            provider = SyncTokenProvider(
                tenant_id="test-tenant",
                client_id="test-client",
                client_secret="test-secret",
            )
            token = provider()
            assert token == "test-token-456"

    def test_caches_token_within_ttl(self):
        """Second call within TTL returns cached token, no new HTTP request."""
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({
            "access_token": "cached-token",
            "expires_in": "3599",
        }).encode()

        with patch("vds_connection.urllib.request.urlopen", return_value=mock_response) as mock_urlopen:
            provider = SyncTokenProvider("t", "c", "s")
            t1 = provider()
            t2 = provider()
            assert t1 == t2 == "cached-token"
            assert mock_urlopen.call_count == 1  # only one HTTP call

    def test_refreshes_after_expiry(self):
        """After TTL expires, acquires a new token."""
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({
            "access_token": "fresh-token",
            "expires_in": "3599",
        }).encode()

        with patch("vds_connection.urllib.request.urlopen", return_value=mock_response) as mock_urlopen:
            provider = SyncTokenProvider("t", "c", "s")
            provider()  # first call
            provider._expires_at = time.time() - 1  # force expiry
            provider()  # should refresh
            assert mock_urlopen.call_count == 2
