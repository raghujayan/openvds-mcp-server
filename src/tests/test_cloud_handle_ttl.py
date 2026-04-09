"""Tests for cloud VDS handle TTL eviction.

Cloud handles embed the auth token at open time.  If the token expires,
the cached handle becomes stale and SDMS rejects requests.  The TTL
eviction ensures handles are re-opened with a fresh token before that
happens.
"""

import time
from unittest.mock import MagicMock, patch

import pytest

# VDSClient import — openvds may not be installed locally
try:
    from vds_client import VDSClient
except ImportError:
    pytestmark = pytest.mark.skip("openvds not available")


@pytest.fixture
def client():
    with patch.dict("os.environ", {"ACTIVE_VDS_SOURCE": "fatso"}):
        c = VDSClient()
        # Mark survey resolver to treat our test URL as cloud
        c.survey_resolver.is_cloud = lambda url: url.startswith("sd://")
        return c


SURVEY = "sd://opendes/converter/TestVolume"


class TestCloudHandleTTL:

    def test_fresh_handle_returned_from_cache(self, client):
        """A handle opened within TTL should be returned from cache."""
        fake_handle = MagicMock(name="vds_handle")
        client.vds_handles[SURVEY] = fake_handle
        client._handle_opened_at[SURVEY] = time.time()

        result = client._get_vds_handle(SURVEY)
        assert result is fake_handle

    def test_stale_handle_evicted_and_reopened(self, client):
        """A handle older than TTL should be evicted and a new one opened."""
        old_handle = MagicMock(name="old_handle")
        new_handle = MagicMock(name="new_handle")

        client.vds_handles[SURVEY] = old_handle
        # Pretend it was opened long ago
        client._handle_opened_at[SURVEY] = time.time() - (client.CLOUD_HANDLE_TTL_SECONDS + 60)

        with patch.object(client, "_open_vds", return_value=new_handle) as mock_open:
            result = client._get_vds_handle(SURVEY)

        assert result is new_handle
        assert client.vds_handles[SURVEY] is new_handle
        assert client._handle_opened_at[SURVEY] > time.time() - 5
        mock_open.assert_called_once_with(SURVEY)

    def test_stale_handle_closed_before_eviction(self, client):
        """Eviction should close the old handle to free resources."""
        old_handle = MagicMock(name="old_handle")
        client.vds_handles[SURVEY] = old_handle
        client._handle_opened_at[SURVEY] = time.time() - (client.CLOUD_HANDLE_TTL_SECONDS + 60)

        with patch.object(client, "_open_vds", return_value=MagicMock()), \
             patch("vds_client.openvds") as mock_ovds:
            client._get_vds_handle(SURVEY)
            mock_ovds.close.assert_called_once_with(old_handle)

    def test_no_timestamp_treated_as_stale(self, client):
        """A cached handle with no timestamp (legacy) should be evicted."""
        old_handle = MagicMock(name="old_handle")
        client.vds_handles[SURVEY] = old_handle
        # No entry in _handle_opened_at — timestamp defaults to 0

        with patch.object(client, "_open_vds", return_value=MagicMock()) as mock_open:
            client._get_vds_handle(SURVEY)
            mock_open.assert_called_once_with(SURVEY)

    def test_new_handle_records_timestamp(self, client):
        """Opening a fresh cloud handle should record a timestamp."""
        new_handle = MagicMock(name="new_handle")

        with patch.object(client, "_open_vds", return_value=new_handle):
            before = time.time()
            client._get_vds_handle(SURVEY)
            after = time.time()

        assert SURVEY in client._handle_opened_at
        assert before <= client._handle_opened_at[SURVEY] <= after

    def test_local_handle_not_affected_by_ttl(self, client):
        """Local file handles should not be subject to TTL eviction."""
        local_path = "/mnt/fatso/test.vds"
        fake_handle = MagicMock(name="local_handle")
        client.vds_handles[local_path] = fake_handle
        # No _handle_opened_at entry — local handles don't track timestamps
        # is_cloud returns False for local paths
        client.survey_resolver.is_cloud = lambda url: url.startswith("sd://")

        result = client._get_vds_handle(local_path)
        # Should return from cache without TTL check (falls through to Strategy 1)
        assert result is fake_handle

    def test_ttl_value_is_45_minutes(self, client):
        """TTL should be 45 minutes (2700 seconds)."""
        assert client.CLOUD_HANDLE_TTL_SECONDS == 45 * 60
