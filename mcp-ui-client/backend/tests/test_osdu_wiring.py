"""
Tests for OSDU Integration Wiring — RED PHASE

Verifies that OSDU modules are properly wired into the application:
1. Routers registered in main.py
2. Tool definitions included in chat pipeline
3. Tool dispatch handles osdu_* tool names
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock


# =============================================================================
# Router Registration
# =============================================================================

class TestOSDURouterRegistration:
    def test_osdu_tools_router_registered(self):
        """OSDU tools router must be included in the FastAPI app."""
        from app.main import app
        route_paths = [r.path for r in app.routes]
        # Check that at least one osdu tools endpoint exists
        assert any("/api/tools/osdu" in p for p in route_paths), \
            f"OSDU tools router not registered. Routes: {[p for p in route_paths if 'osdu' in p.lower()]}"

    def test_osdu_settings_router_registered(self):
        """OSDU settings router must be included in the FastAPI app."""
        from app.main import app
        route_paths = [r.path for r in app.routes]
        assert any("/api/settings/osdu" in p for p in route_paths), \
            f"OSDU settings router not registered. Routes: {[p for p in route_paths if 'osdu' in p.lower()]}"

    def test_osdu_tools_endpoints_accessible(self):
        """Key OSDU tool endpoints should be routable."""
        from app.main import app
        route_paths = [r.path for r in app.routes]
        expected = [
            "/api/tools/osdu/search-surveys",
            "/api/tools/osdu/search-records",
            "/api/tools/osdu/get-record",
            "/api/tools/osdu/list-subprojects",
            "/api/tools/osdu/list-datasets",
            "/api/tools/osdu/log-activity",
            "/api/tools/osdu/get-lineage",
        ]
        for endpoint in expected:
            assert endpoint in route_paths, f"Missing endpoint: {endpoint}"

    def test_osdu_settings_endpoints_accessible(self):
        """Key OSDU settings endpoints should be routable."""
        from app.main import app
        route_paths = [r.path for r in app.routes]
        expected = [
            "/api/settings/osdu",
            "/api/settings/osdu/test",
            "/api/settings/osdu/auth-status",
            "/api/settings/osdu/token",
        ]
        for endpoint in expected:
            assert endpoint in route_paths, f"Missing endpoint: {endpoint}"


# =============================================================================
# Chat Tool Integration
# =============================================================================

class TestOSDUChatToolIntegration:
    def test_osdu_tool_definitions_imported_in_chat(self):
        """chat.py must import get_osdu_tool_definitions."""
        import app.api.chat as chat_mod
        assert hasattr(chat_mod, 'get_osdu_tool_definitions') or \
            'get_osdu_tool_definitions' in dir(chat_mod), \
            "get_osdu_tool_definitions not imported in chat.py"

    @pytest.mark.asyncio
    async def test_get_mcp_tools_includes_osdu(self):
        """get_mcp_tools() must include OSDU tool definitions."""
        # Mock MCP client to avoid real connection
        mock_mcp = AsyncMock()
        mock_mcp.list_tools = AsyncMock(return_value=[])

        with patch('app.api.chat.get_mcp_client', return_value=mock_mcp):
            from app.api.chat import get_mcp_tools
            tools = await get_mcp_tools()

        tool_names = [t["name"] for t in tools]
        assert any(n.startswith("osdu_") for n in tool_names), \
            f"No osdu_* tools in get_mcp_tools(). Got: {tool_names}"

    @pytest.mark.asyncio
    async def test_get_mcp_tools_has_all_osdu_tools(self):
        """All 7 OSDU tools must appear in get_mcp_tools()."""
        mock_mcp = AsyncMock()
        mock_mcp.list_tools = AsyncMock(return_value=[])

        with patch('app.api.chat.get_mcp_client', return_value=mock_mcp):
            from app.api.chat import get_mcp_tools
            tools = await get_mcp_tools()

        osdu_tools = [t["name"] for t in tools if t["name"].startswith("osdu_")]
        expected = [
            "osdu_search_surveys",
            "osdu_search_records",
            "osdu_get_record",
            "osdu_list_subprojects",
            "osdu_list_datasets",
            "osdu_log_activity",
            "osdu_get_lineage",
        ]
        for name in expected:
            assert name in osdu_tools, f"Missing OSDU tool: {name}. Got: {osdu_tools}"

    def test_execute_osdu_tool_function_exists(self):
        """chat.py must have an execute_osdu_tool function."""
        import app.api.chat as chat_mod
        assert hasattr(chat_mod, 'execute_osdu_tool'), \
            "execute_osdu_tool function not found in chat.py"

    def test_chat_system_prompt_mentions_osdu(self):
        """System prompt should mention OSDU capabilities."""
        import app.api.chat as chat_mod
        import inspect
        source = inspect.getsource(chat_mod.chat_message)
        assert "OSDU" in source or "osdu" in source, \
            "System prompt in chat_message does not mention OSDU"
