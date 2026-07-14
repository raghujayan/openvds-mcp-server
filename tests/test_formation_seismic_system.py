"""
System tests for the formation-interval → seismic pipeline — Phase 10, Steps 6 & 7 (RULE #2).

Exercises the real MCP compute tools against the primary Volve survey via the MCP proxy
(POST /api/tools/mcp/call): MCP tool call → compute agent → real VDS data → result.

Prerequisites (cannot run in a bare checkout — needs the live stack):
  - Backend running at localhost:8000 and MCP server up (./start-all.sh)
  - OpenVDS + the VolveCompressedWithCRS survey reachable; OSDU auth configured
Run with: pytest tests/test_formation_seismic_system.py -v -m system
"""

import httpx
import pytest

BACKEND_URL = "http://localhost:8000"
SURVEY_ID = "sd://opendes/converter/VolveCompressedWithCRS"
WELL_TIE_WELL = "15/9-F-11 T2"  # has DT + RHOB + checkshots
TIMEOUT = 60.0


def _call_mcp(tool: str, arguments: dict) -> dict:
    with httpx.Client(timeout=TIMEOUT) as client:
        resp = client.post(f"{BACKEND_URL}/api/tools/mcp/call",
                           json={"tool": tool, "arguments": arguments})
        resp.raise_for_status()
        return resp.json()


def _check_backend() -> bool:
    try:
        with httpx.Client(timeout=5.0) as client:
            return client.get(f"{BACKEND_URL}/health").status_code == 200
    except Exception:
        return False


pytestmark = [
    pytest.mark.system,
    pytest.mark.skipif(not _check_backend(), reason="Backend not running at localhost:8000"),
]


class TestFormationIntervalCrop:
    """Step 6: extract_formation_interval_volume on the real VDS."""

    def _survey_sample_range(self):
        # NOTE: get_survey_info (ES-backed) returns sample_range but null sample_unit/axis
        # for sd:// surveys. The crop tool reads the unit/domain from the VDS layout itself,
        # so we only use the sample_range here and assert the domain on the tool's result.
        info = _call_mcp("get_survey_info", {"survey_id": SURVEY_ID})
        assert "error" not in info, f"get_survey_info failed: {info.get('error')}"
        lo, hi = info["sample_range"]
        return float(lo), float(hi)

    def test_crop_by_twt_window(self):
        lo, hi = self._survey_sample_range()
        # A window in the middle third of the survey's TWT range.
        span = hi - lo
        twt_min = lo + span * 0.4
        twt_max = lo + span * 0.6
        result = _call_mcp("extract_formation_interval_volume", {
            "survey_id": SURVEY_ID,
            "twt_bounds": [twt_min, twt_max],
        })
        assert "error" not in result, f"crop failed: {result.get('error')}"
        assert result["extraction_type"] == "formation_interval_volume"
        zw = result["z_window"]
        assert zw["domain"] == "time"
        assert zw["z_min"] >= lo - 1e-6 and zw["z_max"] <= hi + 1e-6
        assert result["dimensions"]["samples"] > 0
        assert "volume_statistics" in result

    def test_depth_bounds_on_time_volume_refused(self):
        """Data-integrity guard: feeding TVDSS (depth) into a time-domain VDS must error,
        not silently produce a wrong crop."""
        result = _call_mcp("extract_formation_interval_volume", {
            "survey_id": SURVEY_ID,
            "tvdss_bounds": [-2693.03, -2695.28],  # depth metres
        })
        assert "error" in result
        assert "TWT" in result["error"] or "time-domain" in result["error"]


class TestWellTieTwtWindow:
    """Step 7: compute_well_tie scoped to a TWT window on real data."""

    def test_windowed_tie_is_subset_of_full(self):
        full = _call_mcp("compute_well_tie", {
            "survey_id": SURVEY_ID, "well_name": WELL_TIE_WELL,
        })
        assert "error" not in full, f"well tie failed: {full.get('error')}"
        flo, fhi = full["twt_range"]
        assert fhi > flo

        # Scope to the middle third of the full overlap window.
        span = fhi - flo
        w_min = flo + span * 0.33
        w_max = flo + span * 0.66
        windowed = _call_mcp("compute_well_tie", {
            "survey_id": SURVEY_ID, "well_name": WELL_TIE_WELL,
            "twt_window": [w_min, w_max],
        })
        assert "error" not in windowed
        wlo, whi = windowed["twt_range"]
        assert wlo >= w_min - 5.0      # within the requested window (small dt tolerance)
        assert whi <= w_max + 5.0
        assert (whi - wlo) < (fhi - flo)  # genuinely narrower than the full tie
