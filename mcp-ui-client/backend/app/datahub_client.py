"""
DataHub Client Service

Async client for interacting with Bluware DataHub API.
Handles authentication and provides methods for listing data providers and VDS datasets.
"""

import httpx
import logging
from typing import Dict, List, Any, Optional
from pydantic import BaseModel

logger = logging.getLogger("datahub-client")

# Default DataHub URL
DEFAULT_DATAHUB_URL = "https://datahub-qa-uat-1-1-31.azure.bluware.com"


class DataProvider(BaseModel):
    """Data provider model from DataHub"""
    id: str
    name: str
    type: str  # aws, azure, osdu, file, petrel
    owner: Optional[str] = None
    url: Optional[str] = None
    bucket: Optional[str] = None
    container: Optional[str] = None
    region: Optional[str] = None
    capabilities: Optional[Dict[str, Any]] = None

    @property
    def display_name(self) -> str:
        """Human-readable name for display"""
        return self.name or self.id


class VDSDataset(BaseModel):
    """VDS dataset model"""
    name: str
    path: str
    url: str
    data_provider_id: str
    size: Optional[int] = None
    modified: Optional[str] = None


class DataHubClient:
    """Async client for DataHub API"""

    def __init__(
        self,
        base_url: str = DEFAULT_DATAHUB_URL,
        token: Optional[str] = None,
        timeout: float = 30.0
    ):
        self.base_url = base_url.rstrip('/')
        self.token = token
        self.timeout = timeout

    async def _get_client(self) -> httpx.AsyncClient:
        """Create a new async HTTP client"""
        headers = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        return httpx.AsyncClient(
            verify=False,
            timeout=self.timeout,
            headers=headers,
            follow_redirects=True
        )

    async def _request(
        self,
        method: str,
        path: str,
        json: Optional[Dict] = None,
        params: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """Make an API request to DataHub"""
        url = f"{self.base_url}{path}"

        async with await self._get_client() as client:
            try:
                response = await client.request(
                    method=method,
                    url=url,
                    json=json,
                    params=params
                )

                # Check for authentication redirect (HTML response)
                content_type = response.headers.get("content-type", "")
                if "text/html" in content_type:
                    raise Exception("DataHub requires authentication. Please configure an access token or use the default S3 bucket.")

                # Check for redirect response
                if response.status_code == 307:
                    detail = response.json().get("detail", "Redirect")
                    raise Exception(f"DataHub redirect: {detail}. Authentication may be required.")

                response.raise_for_status()

                if response.status_code == 204:
                    return {"success": True}

                return response.json()
            except httpx.HTTPStatusError as e:
                logger.error(f"DataHub API error: {e.response.status_code} - {e.response.text}")
                raise Exception(f"DataHub API error: {e.response.status_code}")
            except httpx.RequestError as e:
                logger.error(f"DataHub request error: {e}")
                raise Exception(f"DataHub connection error: {str(e)}")

    # =========================================================================
    # Data Providers API
    # =========================================================================

    async def list_data_providers(self, permissions: Optional[str] = None) -> List[DataProvider]:
        """
        List all data providers accessible to the user.

        Args:
            permissions: Optional permission filter

        Returns:
            List of data providers
        """
        params = {}
        if permissions:
            params["permissions"] = permissions

        result = await self._request("GET", "/data-providers", params=params if params else None)

        providers = []
        for item in result.get("result", []):
            try:
                provider = DataProvider(
                    id=item.get("id", ""),
                    name=item.get("name", ""),
                    type=item.get("type", "unknown"),
                    owner=item.get("owner"),
                    url=item.get("url"),
                    bucket=item.get("bucket"),
                    container=item.get("container"),
                    region=item.get("region"),
                    capabilities=item.get("capabilities")
                )
                providers.append(provider)
            except Exception as e:
                logger.warning(f"Error parsing data provider: {e}")
                continue

        return providers

    async def get_data_provider(self, dp_id: str) -> Optional[DataProvider]:
        """
        Get a specific data provider by ID (filters from list).

        Args:
            dp_id: Data provider ID

        Returns:
            DataProvider or None if not found
        """
        providers = await self.list_data_providers()
        for provider in providers:
            if provider.id == dp_id:
                return provider
        return None

    async def get_data_provider_by_id(self, dp_id: str) -> Dict[str, Any]:
        """
        Get a specific data provider by ID using direct API call.

        More efficient than filtering the full list.

        Args:
            dp_id: Data provider ID

        Returns:
            Data provider details dict
        """
        return await self._request("GET", f"/data-provider/{dp_id}")

    # =========================================================================
    # Data List API
    # =========================================================================

    async def list_data_items(
        self,
        dp_id: Optional[str] = None,
        path: str = "",
        data_type: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        List data items from a data provider.

        Args:
            dp_id: Data provider ID (optional)
            path: Path within the data provider
            data_type: Filter by data type (e.g., 'vds', 'vdsremote')

        Returns:
            Dictionary with 'result' list and 'dp_info' data provider info
        """
        params = {}
        if dp_id:
            params["dp_id"] = dp_id
        if path:
            params["path"] = path
        if data_type:
            params["dataType"] = data_type

        return await self._request("GET", "/request-data-list", params=params)

    async def list_vds_datasets(
        self,
        dp_id: str,
        path: str = ""
    ) -> List[VDSDataset]:
        """
        List VDS datasets in a data provider.

        VDS datasets are identified by having a VolumeDataLayout.json file.

        Args:
            dp_id: Data provider ID
            path: Path prefix to filter

        Returns:
            List of VDS datasets
        """
        # Get data list from the provider
        result = await self.list_data_items(dp_id=dp_id, path=path)

        items = result.get("result", [])
        dp_info = result.get("dp_info", {})

        # Get base URL for constructing full VDS URLs
        base_url = await self.get_data_provider_url(dp_id)

        vds_datasets = []

        # Look for items that are VDS folders (contain VolumeDataLayout.json at first level)
        # Or items that end with .vds
        for item in items:
            item_name = item.get("name", "")
            item_path = item.get("path", item_name)
            item_type = item.get("type", "")

            # Check if this is a VDS dataset
            is_vds = False

            # Method 1: Check if name ends with .vds
            if item_name.lower().endswith(".vds"):
                is_vds = True

            # Method 2: Check if it's a folder with VolumeDataLayout.json
            # (would need to check contents, but for now we rely on naming)

            # Method 3: Check data type field if available
            if item_type in ["vds", "vdsremote", "volume"]:
                is_vds = True

            if is_vds:
                full_url = f"{base_url}/{item_path.lstrip('/')}" if base_url else item_path
                vds_datasets.append(VDSDataset(
                    name=item_name,
                    path=item_path,
                    url=full_url,
                    data_provider_id=dp_id,
                    size=item.get("size"),
                    modified=item.get("modified")
                ))

        return vds_datasets

    # =========================================================================
    # Request Data API
    # =========================================================================

    async def request_data(
        self,
        name: str = "",
        path: str = "",
        dataset_id: str = "",
        format: str = "vds",
        data_type: str = "volume",
        force_new: bool = False,
        parameters: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Request data access, which may trigger data conversion for some providers.

        Args:
            name: Name of the data requested
            path: Path to the data
            dataset_id: Dataset ID (alternative to name+path)
            format: Data format (e.g., 'vds')
            data_type: Data type (e.g., 'volume')
            force_new: Force new data request/conversion
            parameters: Additional parameters

        Returns:
            Data access information dict
        """
        payload: Dict[str, Any] = {
            "name": name,
            "path": path,
            "dataset_id": dataset_id,
            "format": format,
            "type": data_type,
            "force_new": force_new,
        }
        if parameters:
            payload["parameters"] = parameters

        return await self._request("POST", "/request-data", json=payload)

    async def get_dataset_info(self, dataset_id: str) -> Dict[str, Any]:
        """
        Get dataset info including data URL and data provider info.

        Args:
            dataset_id: DataHub dataset ID

        Returns:
            Dict with dataset_id, url, and dp (data provider) info
        """
        return await self._request("GET", "/dataset-info", params={"dataset_id": dataset_id})

    # =========================================================================
    # Credentials API
    # =========================================================================

    async def get_credentials(self, dp_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Get credentials for accessing a data provider.

        Args:
            dp_id: Data provider ID (optional, returns credentials for default provider if not specified)

        Returns:
            Credentials dictionary with access keys, tokens, etc.
        """
        payload = {}
        if dp_id:
            payload["dp_id"] = dp_id

        return await self._request("POST", "/dp-creds", json=payload if payload else None)

    # =========================================================================
    # Helper Methods
    # =========================================================================

    async def get_data_provider_url(self, dp_id: str) -> str:
        """
        Get the base URL for a data provider.

        Args:
            dp_id: Data provider ID

        Returns:
            Base URL for the data provider
        """
        provider = await self.get_data_provider(dp_id)
        if not provider:
            return ""

        # Construct URL based on provider type
        if provider.type == "aws":
            if provider.url:
                return provider.url
            if provider.bucket:
                region = provider.region or "us-east-1"
                return f"https://{provider.bucket}.s3.{region}.amazonaws.com"
        elif provider.type == "azure":
            if provider.url:
                return provider.url
            # Azure blob storage URL format
            if provider.container:
                # Need storage account name from URL or other source
                return provider.url or ""
        elif provider.type == "file":
            return provider.url or ""

        return provider.url or ""

    async def get_vds_url(self, dp_id: str, vds_path: str) -> str:
        """
        Get the full URL for a VDS dataset.

        Args:
            dp_id: Data provider ID
            vds_path: Path to the VDS within the provider

        Returns:
            Full URL to the VDS dataset
        """
        base_url = await self.get_data_provider_url(dp_id)
        if not base_url:
            return vds_path

        return f"{base_url}/{vds_path.lstrip('/')}"

    async def test_connection(self) -> Dict[str, Any]:
        """
        Test connection to DataHub.

        Returns:
            Dictionary with connection status and provider count
        """
        try:
            providers = await self.list_data_providers()
            return {
                "connected": True,
                "url": self.base_url,
                "provider_count": len(providers)
            }
        except Exception as e:
            error_msg = str(e)
            # Re-raise to let caller handle with better context
            raise Exception(error_msg)


# Singleton instance
_datahub_client: Optional[DataHubClient] = None


def get_datahub_client(base_url: Optional[str] = None, token: Optional[str] = None) -> DataHubClient:
    """Get or create the DataHub client singleton"""
    global _datahub_client

    # If specific URL is provided, create new client
    if base_url:
        return DataHubClient(base_url=base_url, token=token)

    # Otherwise return singleton
    if _datahub_client is None:
        _datahub_client = DataHubClient()
    return _datahub_client


def reset_datahub_client():
    """Reset the singleton client (use after settings change)"""
    global _datahub_client
    _datahub_client = None
