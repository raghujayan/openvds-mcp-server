"""
ScaleOut Client Service

Async client for interacting with ScaleOut Launcher API.
Handles authentication and provides methods for all ScaleOut operations.
"""

import httpx
import logging
from typing import Dict, List, Any, Optional

logger = logging.getLogger("scaleout-client")

# Default ScaleOut configuration (fallback if settings not available)
DEFAULT_SCALEOUT_BASE_URL = "https://aws-tanmoy-hackathon.cloud.bluware.com"
DEFAULT_SCALEOUT_AUTH = ("scaleout", "thebest")


def _get_scaleout_config():
    """Get ScaleOut configuration from settings store"""
    try:
        from .settings_store import get_settings_store
        store = get_settings_store()
        return {
            "base_url": store.get_scaleout_url(),
            "auth": store.get_scaleout_auth()
        }
    except Exception as e:
        logger.warning(f"Could not load settings, using defaults: {e}")
        return {
            "base_url": DEFAULT_SCALEOUT_BASE_URL,
            "auth": DEFAULT_SCALEOUT_AUTH
        }


# For backwards compatibility
SCALEOUT_BASE_URL = DEFAULT_SCALEOUT_BASE_URL
SCALEOUT_AUTH = DEFAULT_SCALEOUT_AUTH


class ScaleOutClient:
    """Async client for ScaleOut Launcher API"""

    def __init__(
        self,
        base_url: Optional[str] = None,
        auth: Optional[tuple] = None,
        timeout: float = 60.0
    ):
        # Load from settings if not explicitly provided
        config = _get_scaleout_config()
        self.base_url = base_url or config["base_url"]
        self.auth = auth or config["auth"]
        self.timeout = timeout

    async def _get_client(self) -> httpx.AsyncClient:
        """Create a new async HTTP client"""
        return httpx.AsyncClient(
            verify=False,
            timeout=self.timeout,
            auth=self.auth,
            follow_redirects=True
        )

    async def _request(
        self,
        method: str,
        path: str,
        json: Optional[Dict] = None,
        params: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """Make an API request to ScaleOut"""
        url = f"{self.base_url}{path}"

        async with await self._get_client() as client:
            try:
                response = await client.request(
                    method=method,
                    url=url,
                    json=json,
                    params=params
                )
                response.raise_for_status()

                if response.status_code == 204:
                    return {"success": True}

                return response.json()
            except httpx.HTTPStatusError as e:
                logger.error(f"ScaleOut API error: {e.response.status_code} - {e.response.text}")
                raise
            except httpx.RequestError as e:
                logger.error(f"ScaleOut request error: {e}")
                raise

    # =========================================================================
    # Plugins API
    # =========================================================================

    async def list_plugins(self) -> List[Dict[str, Any]]:
        """
        List all available processing plugins.

        Returns:
            List of plugin definitions with internal names, descriptions, etc.
        """
        result = await self._request("GET", "/api/v1/plugins")
        return result if isinstance(result, list) else result.get("plugins", [])

    async def get_plugin_details(self, internal_name: str) -> Dict[str, Any]:
        """
        Get detailed information about a specific plugin.

        Args:
            internal_name: Plugin internal name (e.g., "VDSFilterPlugin:AGC")

        Returns:
            Plugin definition including properties, inputs, outputs
        """
        return await self._request("GET", f"/api/v1/plugins/{internal_name}")

    # =========================================================================
    # Workflows API
    # =========================================================================

    async def list_workflows(self, show_internal: bool = False) -> List[Dict[str, Any]]:
        """
        List all workflows.

        Args:
            show_internal: Include internal/system workflows

        Returns:
            List of workflow summaries
        """
        params = {"showInternal": str(show_internal).lower()}
        result = await self._request("GET", "/api/v1/workflows", params=params)
        return result if isinstance(result, list) else result.get("workflows", [])

    async def get_workflow(self, workflow_id: str) -> Dict[str, Any]:
        """
        Get complete workflow state including all plugins and connections.

        Args:
            workflow_id: Workflow identifier

        Returns:
            Full workflow definition
        """
        return await self._request("GET", f"/api/v1/workflows/{workflow_id}")

    async def create_workflow(
        self,
        name: str,
        fork_from: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Create a new workflow.

        Args:
            name: Name for the new workflow
            fork_from: Optional workflow ID to fork from

        Returns:
            Created workflow with ID
        """
        payload = {"name": name}
        if fork_from:
            payload["forkFrom"] = fork_from

        return await self._request("POST", "/api/v1/workflows", json=payload)

    async def update_workflow(
        self,
        workflow_id: str,
        name: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Update workflow properties.

        Args:
            workflow_id: Workflow identifier
            name: New name for the workflow

        Returns:
            Updated workflow
        """
        payload = {}
        if name:
            payload["name"] = name

        return await self._request("PATCH", f"/api/v1/workflows/{workflow_id}", json=payload)

    async def delete_workflow(self, workflow_id: str) -> Dict[str, Any]:
        """
        Delete a workflow.

        Args:
            workflow_id: Workflow identifier

        Returns:
            Success status
        """
        return await self._request("DELETE", f"/api/v1/workflows/{workflow_id}")

    # =========================================================================
    # Plugin Instances API
    # =========================================================================

    async def add_plugin_to_workflow(
        self,
        workflow_id: str,
        plugin_name: str,
        position: Optional[Dict[str, float]] = None,
        properties: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Add a plugin instance to a workflow.

        Args:
            workflow_id: Workflow identifier
            plugin_name: Internal plugin name (e.g., "VDSFilterPlugin:AGC")
            position: Optional UI position {x, y}
            properties: Optional initial property values

        Returns:
            Created plugin instance with ScopedID (normalized from response)
        """
        payload = {"name": plugin_name}  # API expects "name" field for plugin internal name
        if position:
            payload["position"] = position
        if properties:
            payload["properties"] = properties

        response = await self._request(
            "POST",
            f"/api/v1/workflows/{workflow_id}/plugins",
            json=payload
        )

        # Normalize response - API returns {node: {..., scopedID: "..."}, workflowRevision: N}
        # Extract node data and add scopedID at top level for convenience
        if "node" in response:
            node = response["node"]
            result = {**node}
            result["scopedID"] = node.get("scopedID")
            result["workflowRevision"] = response.get("workflowRevision")
            return result

        return response

    async def get_plugin_instance(
        self,
        workflow_id: str,
        scoped_id: str
    ) -> Dict[str, Any]:
        """
        Get information about a plugin instance.

        Args:
            workflow_id: Workflow identifier
            scoped_id: Plugin instance ScopedID (hex string)

        Returns:
            Plugin instance information
        """
        return await self._request(
            "GET",
            f"/api/v1/workflows/{workflow_id}/plugins/{scoped_id}"
        )

    async def update_plugin_instance(
        self,
        workflow_id: str,
        scoped_id: str,
        properties: Optional[Dict[str, Any]] = None,
        position: Optional[Dict[str, float]] = None
    ) -> Dict[str, Any]:
        """
        Update a plugin instance.

        Args:
            workflow_id: Workflow identifier
            scoped_id: Plugin instance ScopedID
            properties: Updated property values
            position: Updated UI position

        Returns:
            Updated plugin instance
        """
        payload = {}
        if properties:
            payload["properties"] = properties
        if position:
            payload["position"] = position

        return await self._request(
            "PATCH",
            f"/api/v1/workflows/{workflow_id}/plugins/{scoped_id}",
            json=payload
        )

    async def delete_plugin_instance(
        self,
        workflow_id: str,
        scoped_id: str
    ) -> Dict[str, Any]:
        """
        Remove a plugin instance from a workflow.

        Args:
            workflow_id: Workflow identifier
            scoped_id: Plugin instance ScopedID

        Returns:
            Success status
        """
        return await self._request(
            "DELETE",
            f"/api/v1/workflows/{workflow_id}/plugins/{scoped_id}"
        )

    async def get_plugin_signed_url(
        self,
        workflow_id: str,
        scoped_id: str,
        timeout: int = 3600
    ) -> Dict[str, Any]:
        """
        Get a signed URL for accessing plugin output.

        Args:
            workflow_id: Workflow identifier
            scoped_id: Plugin instance ScopedID
            timeout: URL expiration time in seconds

        Returns:
            Signed URL for the plugin output
        """
        return await self._request(
            "GET",
            f"/api/v1/workflows/{workflow_id}/plugins/{scoped_id}/url",
            params={"timeout": timeout}
        )

    async def get_compute_signed_params(
        self,
        scoped_id: str,
        timeout: str = "1h"
    ) -> Dict[str, str]:
        """
        Get signed token parameters for accessing compute data endpoints.

        The ScaleOut compute endpoints (vdsdata, shapedata) require signed URL
        tokens obtained from the signer API. Without these, nginx returns 403.

        Args:
            scoped_id: Plugin instance ScopedID
            timeout: Expiration duration string (e.g., "1h", "30m", "1d")

        Returns:
            Dict with 'e' (expiration) and 'st' (signature token) keys
        """
        result = await self._request(
            "POST",
            "/api/v1/signer",
            json={"id": scoped_id, "timeout": timeout}
        )
        return {"e": result["e"], "st": result["st"]}

    # =========================================================================
    # Connections API
    # =========================================================================

    async def connect_plugins(
        self,
        workflow_id: str,
        source_scoped_id: str,
        target_scoped_id: str,
        input_name: str,
        output_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Connect one plugin's output to another plugin's input.

        Args:
            workflow_id: Workflow identifier
            source_scoped_id: Source plugin ScopedID
            target_scoped_id: Target plugin ScopedID (destination)
            input_name: Name of the input descriptor on target plugin
            output_name: Optional name of output on source plugin (default: main output)

        Returns:
            Updated workflow state
        """
        # API expects destinationScopedID and destinationInputDescriptorID
        payload = {
            "sourceScopedID": source_scoped_id,
            "destinationScopedID": target_scoped_id,
            "destinationInputDescriptorID": input_name
        }
        if output_name:
            payload["sourceOutputDescriptorID"] = output_name

        return await self._request(
            "POST",
            f"/api/v1/workflows/{workflow_id}/connections",
            json=payload
        )

    async def disconnect_plugins(
        self,
        workflow_id: str,
        target_scoped_id: str,
        input_name: str
    ) -> Dict[str, Any]:
        """
        Disconnect a plugin input.

        Args:
            workflow_id: Workflow identifier
            target_scoped_id: Target plugin ScopedID
            input_name: Name of the input to disconnect

        Returns:
            Updated workflow state
        """
        payload = {
            "targetScopedID": target_scoped_id,
            "inputName": input_name
        }

        return await self._request(
            "DELETE",
            f"/api/v1/workflows/{workflow_id}/connections",
            json=payload
        )

    # =========================================================================
    # VDS Data API
    # =========================================================================

    async def get_vds_information(
        self,
        workflow_id: str,
        scoped_id: str
    ) -> Dict[str, Any]:
        """
        Get VDS metadata for a plugin output.

        Args:
            workflow_id: Workflow identifier
            scoped_id: Plugin instance ScopedID

        Returns:
            VDS information (dimensions, axis info, etc.)
        """
        signed = await self.get_compute_signed_params(scoped_id)
        return await self._request(
            "GET",
            f"/api/v1/compute/vdsdata/{workflow_id}/{scoped_id}/VDSInformation",
            params=signed
        )

    async def get_volume_data_layout(
        self,
        workflow_id: str,
        scoped_id: str
    ) -> Dict[str, Any]:
        """
        Get volume data layout for a plugin output.

        Args:
            workflow_id: Workflow identifier
            scoped_id: Plugin instance ScopedID

        Returns:
            Volume data layout information
        """
        signed = await self.get_compute_signed_params(scoped_id)
        return await self._request(
            "GET",
            f"/api/v1/compute/vdsdata/{workflow_id}/{scoped_id}/VolumeDataLayout",
            params=signed
        )

    # =========================================================================
    # Helper Methods
    # =========================================================================

    async def add_remote_vds(
        self,
        workflow_id: str,
        vds_url: str,
        position: Optional[Dict[str, float]] = None
    ) -> Dict[str, Any]:
        """
        Add a Remote VDS plugin to connect to external VDS data.

        Args:
            workflow_id: Workflow identifier
            vds_url: URL/path to the remote VDS (e.g., "_qa/BO_Parihaka3D_t10.00.vds" or full URL)
            position: Optional UI position

        Returns:
            Created plugin instance
        """
        return await self.add_plugin_to_workflow(
            workflow_id=workflow_id,
            plugin_name="HueVDSRemote",  # Correct internal name for Remote VDS
            position=position,
            properties={"ConnectionString": vds_url}
        )

    async def create_processing_chain(
        self,
        workflow_id: str,
        source_scoped_id: str,
        plugins: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Create a chain of connected processing plugins.

        Args:
            workflow_id: Workflow identifier
            source_scoped_id: ScopedID of the data source plugin
            plugins: List of plugin configs [{"name": "...", "properties": {...}}]

        Returns:
            List of created plugin instances
        """
        results = []
        prev_scoped_id = source_scoped_id

        for i, plugin_config in enumerate(plugins):
            # Add the plugin
            plugin = await self.add_plugin_to_workflow(
                workflow_id=workflow_id,
                plugin_name=plugin_config["name"],
                position=plugin_config.get("position", {"x": 200 + i * 250, "y": 200}),
                properties=plugin_config.get("properties")
            )
            results.append(plugin)

            # Get the new plugin's ScopedID
            new_scoped_id = plugin.get("scopedID") or plugin.get("ScopedID")
            if not new_scoped_id:
                logger.warning(f"Could not get ScopedID from plugin response: {plugin}")
                continue

            # Connect to previous plugin
            # Try common input names - ScaleOut plugins use various naming conventions
            input_name = plugin_config.get("input_name", "InputVDS0")
            try:
                await self.connect_plugins(
                    workflow_id=workflow_id,
                    source_scoped_id=prev_scoped_id,
                    target_scoped_id=new_scoped_id,
                    input_name=input_name
                )
            except Exception as conn_error:
                # Try alternative input names if the first one fails
                alt_names = ["VDS", "Input", "InputVDS", "Seismic"]
                connected = False
                for alt_name in alt_names:
                    if alt_name == input_name:
                        continue
                    try:
                        await self.connect_plugins(
                            workflow_id=workflow_id,
                            source_scoped_id=prev_scoped_id,
                            target_scoped_id=new_scoped_id,
                            input_name=alt_name
                        )
                        connected = True
                        logger.info(f"Connected using alternative input name: {alt_name}")
                        break
                    except Exception:
                        continue
                if not connected:
                    logger.warning(f"Could not connect plugin {plugin_config['name']}: {conn_error}")

            prev_scoped_id = new_scoped_id

        return results


# Singleton instance
_scaleout_client: Optional[ScaleOutClient] = None


def get_scaleout_client(force_refresh: bool = False) -> ScaleOutClient:
    """Get or create the ScaleOut client singleton

    Args:
        force_refresh: If True, create a new client with fresh settings
    """
    global _scaleout_client
    if _scaleout_client is None or force_refresh:
        _scaleout_client = ScaleOutClient()
    return _scaleout_client


def reset_scaleout_client():
    """Reset the singleton client (use after settings change)"""
    global _scaleout_client
    _scaleout_client = None
