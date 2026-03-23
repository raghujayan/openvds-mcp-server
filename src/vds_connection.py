"""
VDS Connection Resolver

Resolves VDS source identifiers (file paths, sd:// URLs, s3:// URLs)
to the correct openvds.open() parameters.

Supports:
- Local file paths → openvds.open(path)
- sd:// URLs → DMSOpenOptions (OSDU Seismic DMS)
- s3:// URLs → AWSOpenOptions
- azure:// / azureSAS:// URLs → AzureOpenOptions

The same extraction APIs (getLayout, requestVolumeSubset, etc.) work
identically regardless of source — only the open() call differs.
"""

import logging
import re
import time
import urllib.request
import urllib.parse
import json as json_mod
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, Callable
from urllib.parse import urlparse, parse_qs

logger = logging.getLogger("vds-connection")


@dataclass
class VDSSource:
    """Parsed VDS source identifier."""
    source_type: str  # "local", "sdms", "aws", "azure"
    path: str = ""

    # SDMS fields
    tenant: str = ""
    subproject: str = ""
    dataset: str = ""

    # AWS fields
    bucket: str = ""
    key: str = ""
    region: str = ""

    # Azure fields
    account: str = ""
    container: str = ""
    blob: str = ""
    sas_token: str = ""


def parse_vds_source(identifier: str) -> VDSSource:
    """Parse a VDS source identifier into a typed VDSSource.

    Args:
        identifier: File path, sd:// URL, s3:// URL, or azure:// URL

    Returns:
        VDSSource with source_type and parsed fields
    """
    identifier = identifier.strip()

    # sd://tenant/subproject/dataset
    if identifier.startswith("sd://"):
        parts = identifier[5:].split("/", 2)
        return VDSSource(
            source_type="sdms",
            path=identifier,
            tenant=parts[0] if len(parts) > 0 else "",
            subproject=parts[1] if len(parts) > 1 else "",
            dataset=parts[2] if len(parts) > 2 else "",
        )

    # s3://bucket/key
    if identifier.startswith("s3://"):
        parsed = urlparse(identifier)
        return VDSSource(
            source_type="aws",
            path=identifier,
            bucket=parsed.netloc,
            key=parsed.path.lstrip("/"),
            region=parse_qs(parsed.query).get("region", [""])[0],
        )

    # azure:// or azureSAS://
    if identifier.startswith("azure://") or identifier.startswith("azureSAS://"):
        return VDSSource(
            source_type="azure",
            path=identifier,
        )

    # Everything else is local
    return VDSSource(source_type="local", path=identifier)


class SyncTokenProvider:
    """Synchronous token provider using client_credentials grant.

    Caches token and refreshes at 80% of TTL.
    Used inside OpenVDS which runs synchronous I/O.
    """

    def __init__(self, tenant_id: str, client_id: str, client_secret: str):
        self._tenant_id = tenant_id
        self._client_id = client_id
        self._client_secret = client_secret
        self._token: str = ""
        self._expires_at: float = 0.0

    def __call__(self) -> str:
        """Get a valid token, refreshing if needed."""
        if not self._token or time.time() >= self._expires_at:
            self._acquire()
        return self._token

    def _acquire(self) -> None:
        url = f"https://login.microsoftonline.com/{self._tenant_id}/oauth2/token"
        data = urllib.parse.urlencode({
            "grant_type": "client_credentials",
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "resource": self._client_id,
        }).encode()
        req = urllib.request.Request(url, data=data)
        resp = urllib.request.urlopen(req)
        result = json_mod.loads(resp.read())
        self._token = result["access_token"]
        expires_in = int(result.get("expires_in", 3600))  # Azure AD returns string
        self._expires_at = time.time() + (expires_in * 0.8)
        logger.info(f"SyncTokenProvider: acquired fresh token (expires in {expires_in}s)")


class VDSConnectionResolver:
    """Resolves VDS source identifiers to openvds.open() parameters.

    The resolver holds credentials for cloud/SDMS access and produces
    the correct parameters for each source type.

    Returns a dict with:
    - method: "url" (simple path) or "options" (OpenOptions object)
    - url: the path/URL (for method="url")
    - options: dict of OpenOptions fields (for method="options")
    - options_class: name of the OpenOptions class to instantiate
    """

    def __init__(
        self,
        # OSDU/SDMS credentials
        osdu_url: str = "",
        osdu_token: str = "",
        osdu_client_id: str = "",
        osdu_client_secret: str = "",
        osdu_tenant_id: str = "",
        # Token provider callback — called each time to get a fresh token
        # Signature: () -> str (returns bearer token)
        token_provider: Optional[Any] = None,
        # AWS credentials
        aws_access_key: str = "",
        aws_secret_key: str = "",
        aws_session_token: str = "",
        aws_region: str = "us-east-1",
        # Azure credentials
        azure_bearer_token: str = "",
    ):
        self._osdu_url = osdu_url.rstrip("/")
        self._osdu_token = osdu_token
        self._osdu_client_id = osdu_client_id
        self._osdu_client_secret = osdu_client_secret
        self._osdu_tenant_id = osdu_tenant_id
        self._token_provider = token_provider
        self._aws_access_key = aws_access_key
        self._aws_secret_key = aws_secret_key
        self._aws_session_token = aws_session_token
        self._aws_region = aws_region
        self._azure_bearer_token = azure_bearer_token

    def _get_osdu_token(self) -> str:
        """Get the current OSDU token — from provider if available, else static."""
        if self._token_provider:
            try:
                return self._token_provider()
            except Exception as e:
                logger.warning(f"Token provider failed, using static token: {e}")
        return self._osdu_token

    def update_token(self, token: str) -> None:
        """Update the static OAuth token (after refresh)."""
        self._osdu_token = token

    def resolve(self, identifier: str) -> Dict[str, Any]:
        """Resolve a VDS source identifier to openvds.open() parameters.

        Args:
            identifier: File path, sd:// URL, s3:// URL, etc.

        Returns:
            Dict with 'method' ("url" or "options"), and either
            'url' (string) or 'options' (dict) + 'options_class' (string).
        """
        source = parse_vds_source(identifier)

        if source.source_type == "local":
            return {"method": "url", "url": source.path}

        if source.source_type == "sdms":
            return self._resolve_sdms(source)

        if source.source_type == "aws":
            return self._resolve_aws(source)

        if source.source_type == "azure":
            return self._resolve_azure(source)

        return {"method": "url", "url": identifier}

    def _resolve_sdms(self, source: VDSSource) -> Dict[str, Any]:
        """Build DMSOpenOptions params for OSDU Seismic DMS."""
        sdms_base = f"{self._osdu_url}/seistore-svc/api/v3"
        auth_token_url = ""
        if self._osdu_tenant_id:
            auth_token_url = (
                f"https://login.microsoftonline.com/{self._osdu_tenant_id}/oauth2/token"
            )

        # Only SdAuthorityUrl, SdApiKey, SdToken — do NOT include ClientId/
        # ClientSecret/AuthTokenUrl as OpenVDS will attempt its own token
        # acquisition which conflicts with our app-level token management
        token = self._get_osdu_token()
        conn = f"SdAuthorityUrl={sdms_base};SdApiKey=geoagent;SdToken={token}"

        return {
            "method": "url_conn",
            "url": source.path,
            "connectionString": conn,
        }

    def _resolve_aws(self, source: VDSSource) -> Dict[str, Any]:
        """Build AWSOpenOptions params for S3."""
        return {
            "method": "options",
            "options_class": "AWSOpenOptions",
            "options": {
                "bucket": source.bucket,
                "key": source.key,
                "region": source.region or self._aws_region,
                "accessKeyId": self._aws_access_key,
                "secretKey": self._aws_secret_key,
                "sessionToken": self._aws_session_token,
            },
        }

    def _resolve_azure(self, source: VDSSource) -> Dict[str, Any]:
        """Build AzureOpenOptions params for Azure Blob."""
        return {
            "method": "options",
            "options_class": "AzureOpenOptions",
            "options": {
                "connectionString": source.path,
                "bearerToken": self._azure_bearer_token,
            },
        }
