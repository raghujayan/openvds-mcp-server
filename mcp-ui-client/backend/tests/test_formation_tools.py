"""
Tests for formation Claude tools + data-source-mode wiring — Phase 10, Step 5.

Registers resolve_formation_name + get_formation_interval as Claude tools
(`formation_resolve_name`, `formation_get_interval`), wires them into the data-source-mode
gate, and serializes results. The markers directory is resolved from the
GEOAGENT_WELL_MARKERS_DIR environment variable (no hardcoded path).

Wiring is tested with a mocked source (no FATSO dependency); a real-data integration test
runs only when FATSO is mounted.
"""

import pytest
from pathlib import Path

from app.api import formation_tools as ft
from app.api.formation_tools import (
    get_formation_tool_definitions,
    execute_formation_tool,
)
from app.formation_interval import FormationInterval, FormationPick
from app.data_source_mode import is_tool_allowed


class TestToolDefinitions:
    def test_two_formation_tools_defined(self):
        names = [t["name"] for t in get_formation_tool_definitions()]
        assert "formation_resolve_name" in names
        assert "formation_get_interval" in names

    def test_schemas_valid(self):
        for t in get_formation_tool_definitions():
            assert "name" in t and "description" in t and "input_schema" in t
            assert t["input_schema"]["type"] == "object"

    def test_required_inputs(self):
        defs = {t["name"]: t for t in get_formation_tool_definitions()}
        assert "term" in defs["formation_resolve_name"]["input_schema"]["required"]
        assert "formation" in defs["formation_get_interval"]["input_schema"]["required"]


class TestDataSourceModeWiring:
    """Source-of-truth tools are available in every mode (OSDU is lossy; raw files win)."""

    @pytest.mark.parametrize("mode", ["osdu", "local", "mixed"])
    @pytest.mark.parametrize("tool", ["formation_resolve_name", "formation_get_interval"])
    def test_allowed_in_all_modes(self, mode, tool):
        assert is_tool_allowed(tool, mode) is True


class TestDispatchMocked:
    @pytest.mark.asyncio
    async def test_resolve_dispatch(self, monkeypatch, tmp_path):
        monkeypatch.setenv("GEOAGENT_WELL_MARKERS_DIR", str(tmp_path))
        canned = [{"canonical_name": "Hugin Fm. VOLVE",
                   "wellbores": ["15/9-17", "15/9-F-11 B"],
                   "pick_count": 8, "match_type": "substring"}]
        monkeypatch.setattr(ft, "resolve_formation_name", lambda term, root: canned)

        result = await execute_formation_tool("formation_resolve_name", {"term": "Hugin"})
        assert result["candidates"] == canned

    @pytest.mark.asyncio
    async def test_interval_dispatch_serializes(self, monkeypatch, tmp_path):
        monkeypatch.setenv("GEOAGENT_WELL_MARKERS_DIR", str(tmp_path))
        iv = FormationInterval(
            formation_canonical="Hugin Fm. VOLVE",
            wellbore="15/9-17",
            occurrence=1,
            top=FormationPick(md=2715.25, tvdss=-2693.03, tvd=2715.03, twt=2466.33,
                              flags=[], source_line=10),
            base=FormationPick(md=2717.50, tvdss=-2695.28, tvd=2717.28, twt=2467.71,
                               flags=["NR"], source_line=11),
            thickness_md=2.25, thickness_tvdss=-2.25,
            is_inverted=False, base_is_null=False,
            source_file="/x/15_9_17_Marker.txt",
        )
        monkeypatch.setattr(ft, "get_formation_interval", lambda f, w, root: [iv])

        result = await execute_formation_tool(
            "formation_get_interval", {"formation": "Hugin", "wellbore": "15/9-17"})
        assert len(result["intervals"]) == 1
        d = result["intervals"][0]
        assert d["formation_canonical"] == "Hugin Fm. VOLVE"
        assert d["top"]["md"] == pytest.approx(2715.25)
        assert d["base"]["not_reached"] is True
        assert d["is_inverted"] is False

    @pytest.mark.asyncio
    async def test_unconfigured_markers_dir_errors(self, monkeypatch):
        monkeypatch.delenv("GEOAGENT_WELL_MARKERS_DIR", raising=False)
        result = await execute_formation_tool("formation_resolve_name", {"term": "Hugin"})
        assert "error" in result

    @pytest.mark.asyncio
    async def test_unknown_tool_errors(self):
        result = await execute_formation_tool("formation_bogus", {})
        assert "error" in result


# Real-data integration (no mocking) — only when FATSO is mounted.
_MARKERS = Path("/Volumes/FATSO/VDS/Equinor/Volve/Fault_Well_Repo/Wells/Well_Markers")


@pytest.mark.skipif(not _MARKERS.exists(), reason="FATSO not mounted")
class TestRealDataIntegration:
    @pytest.mark.asyncio
    async def test_resolve_hugin(self, monkeypatch):
        monkeypatch.setenv("GEOAGENT_WELL_MARKERS_DIR", str(_MARKERS))
        result = await execute_formation_tool("formation_resolve_name", {"term": "Hugin"})
        assert result["candidates"][0]["canonical_name"] == "Hugin Fm. VOLVE"
        assert result["candidates"][0]["pick_count"] == 8

    @pytest.mark.asyncio
    async def test_interval_hugin_all_wells(self, monkeypatch):
        monkeypatch.setenv("GEOAGENT_WELL_MARKERS_DIR", str(_MARKERS))
        result = await execute_formation_tool("formation_get_interval", {"formation": "Hugin"})
        assert len(result["intervals"]) == 8
        wells = {iv["wellbore"] for iv in result["intervals"]}
        assert wells == {"15/9-17", "15/9-F-11 B"}
