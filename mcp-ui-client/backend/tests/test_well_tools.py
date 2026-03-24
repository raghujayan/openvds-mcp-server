"""
Tests for Well Claude Tools — RED PHASE

Tests dedicated well tools accessible via Claude in the chat pipeline.
Uses real OSDU data (wells uploaded by the Volve loader).
"""

import pytest
import httpx

API = "http://localhost:8000"


@pytest.mark.e2e
class TestWellToolsE2E:
    """E2E tests against real OSDU — run with pytest -m e2e"""

    @pytest.mark.asyncio
    async def test_list_wells(self):
        """osdu_list_wells should return Volve wells."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{API}/api/tools/osdu/list-wells", json={})
            assert r.status_code == 200
            data = r.json()
            assert "wells" in data
            assert len(data["wells"]) > 0

    @pytest.mark.asyncio
    async def test_list_wells_by_field(self):
        """Should filter wells by field name."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{API}/api/tools/osdu/list-wells", json={"field_name": "VOLVE"})
            assert r.status_code == 200
            data = r.json()
            assert len(data["wells"]) > 0

    @pytest.mark.asyncio
    async def test_get_well_info(self):
        """osdu_get_well_info should return well details + formation tops."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{API}/api/tools/osdu/get-well-info", json={
                "well_name": "15/9-F-11 B"
            })
            assert r.status_code == 200
            data = r.json()
            assert "well" in data
            assert "formation_tops" in data
            # F-11 B has 33 formation tops including Utsira
            tops = data["formation_tops"]
            assert len(tops) > 0
            top_names = [t.get("MarkerName", "") for t in tops]
            assert any("Utsira" in n for n in top_names)

    @pytest.mark.asyncio
    async def test_get_well_logs(self):
        """osdu_get_well_logs should return curve data from Well DDMS."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{API}/api/tools/osdu/get-well-logs", json={
                "well_name": "15/9-F-11 B",
                "curves": ["GR", "RHOB"],
                "depth_range": [2800, 2900],
            })
            assert r.status_code == 200
            data = r.json()
            assert "curves" in data
            assert len(data["curves"]) > 0

    @pytest.mark.asyncio
    async def test_find_wells_near_survey(self):
        """osdu_find_wells_near_survey should find wells within survey bbox."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{API}/api/tools/osdu/find-wells-near-survey", json={
                "survey_id": "sd://opendes/converter/gullfaks.vds"
            })
            assert r.status_code == 200
            data = r.json()
            assert "wells" in data


class TestWellToolDefinitions:
    """Unit tests for tool registration."""

    def test_well_tools_in_definitions(self):
        """Well tools must be in get_osdu_tool_definitions()."""
        from app.api.osdu_tools import get_osdu_tool_definitions
        tools = get_osdu_tool_definitions()
        tool_names = [t["name"] for t in tools]
        assert "osdu_list_wells" in tool_names
        assert "osdu_get_well_info" in tool_names
        assert "osdu_get_well_logs" in tool_names
        assert "osdu_find_wells_near_survey" in tool_names

    def test_well_tool_schemas_valid(self):
        """Each well tool must have name, description, input_schema."""
        from app.api.osdu_tools import get_osdu_tool_definitions
        tools = get_osdu_tool_definitions()
        well_tools = [t for t in tools if "well" in t["name"].lower()]
        assert len(well_tools) >= 4
        for tool in well_tools:
            assert "name" in tool
            assert "description" in tool
            assert "input_schema" in tool
