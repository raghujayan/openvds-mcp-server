"""
System tests for Phase B horizon auto-track against real Volve data.

Prerequisites:
  - Backend running at localhost:8000 (OSDU markers + checkshots)
  - For the VDS-section portion: OpenVDS importable and the survey mounted (skips cleanly
    otherwise — marked @system).

Run with: pytest tests/test_horizon_system.py -v -m system

Spec: docs/PHASE_HORIZON_AUTOTRACK_SDD.md
"""

import httpx
import numpy as np
import pytest

BACKEND_URL = "http://localhost:8000"
SEED_WELL = "15/9-F-11 B"   # has formation markers
SURVEY_ID = "sd://opendes/converter/VolveCompressedWithCRS"
TIMEOUT = 30.0


def _sync_post(path: str, json_body: dict) -> dict:
    with httpx.Client(timeout=TIMEOUT) as client:
        resp = client.post(f"{BACKEND_URL}{path}", json=json_body)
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


def _real_seed_twt():
    """Derive a real seed TWT from the first marker of SEED_WELL via real checkshots."""
    from src.seismic_viz import convert_md_to_twt

    info = _sync_post("/api/tools/osdu/get-well-info", {"well_name": SEED_WELL})
    assert "error" not in info, f"well-info error: {info.get('error')}"
    tops = [t for t in info.get("formation_tops", []) if t.get("MarkerMeasuredDepth") is not None]
    assert tops, f"No usable markers for {SEED_WELL}"

    cs = _sync_post("/api/tools/osdu/get-well-checkshots", {"well_name": SEED_WELL})
    assert "error" not in cs and cs.get("checkshots"), "checkshots required"
    checkshots = sorted(cs["checkshots"], key=lambda c: c["md"])

    # Pick the deepest marker that converts (more likely within checkshot range).
    for top in sorted(tops, key=lambda t: float(t["MarkerMeasuredDepth"]), reverse=True):
        twt = convert_md_to_twt(float(top["MarkerMeasuredDepth"]), checkshots)
        if twt is not None:
            return top.get("MarkerName"), float(top["MarkerMeasuredDepth"]), float(twt)
    pytest.skip("No marker MD fell within checkshot range")


class TestHorizonSeedFromRealData:
    def test_seed_twt_from_real_marker_and_checkshots(self):
        name, md, twt = _real_seed_twt()
        assert twt > 0, f"Seed TWT must be positive, got {twt} for {name} @ MD {md}"
        # Volve targets are ~2-3 s TWT; sanity-bound the conversion.
        assert 500.0 < twt < 6000.0, f"Seed TWT {twt} ms out of expected range"


class TestHorizonTrackOnRealSection:
    """Track on the real inline section through the well. Skips if VDS unavailable."""

    def test_track_and_render_real_section(self):
        pytest.importorskip("openvds", reason="OpenVDS not available in this environment")
        from src.compute_agents.horizon_track_agent import HorizonTrackAgent
        from src.seismic_viz import get_visualizer
        from verity.core.mass_functions import horizon_consistency_mass
        from src.vds_client import VDSClient

        name, md, seed_twt = _real_seed_twt()

        client = VDSClient()
        handle = client._get_vds_handle(SURVEY_ID)
        if not handle:
            pytest.skip(f"VDS {SURVEY_ID} not mounted in this environment")

        # Use the survey's middle inline as a representative real section.
        import asyncio
        meta = asyncio.get_event_loop().run_until_complete(
            client.get_survey_metadata(SURVEY_ID, include_stats=False)
        )
        il_min, il_max = meta["inline_range"]
        inline = (il_min + il_max) // 2
        # return_array bypasses the JSON payload cap — full Volve inlines exceed it.
        section_result = asyncio.get_event_loop().run_until_complete(
            client.extract_inline(SURVEY_ID, inline, return_array=True)
        )
        if section_result.get("data_array") is None:
            pytest.skip("section array unavailable (demo mode or extraction error)")

        section = np.asarray(section_result["data_array"], dtype=float)
        xl_min, xl_max = section_result["crossline_range"]
        s_start, s_end = section_result["sample_range"]
        n_traces, n_samples = section.shape
        interval = (s_end - s_start) / (n_samples - 1)

        agent = HorizonTrackAgent(vds_client=None)
        track = agent.track_horizon_2d(
            section=section, sample_start_ms=float(s_start), sample_interval_ms=float(interval),
            seed_trace_idx=n_traces // 2, seed_twt_ms=float(seed_twt), search_radius_ms=16.0,
        )

        # On real seismic, seeding at a real TWT should snap to a reflector and track.
        assert track["coverage"] > 0.0, "Expected to track a reflector on real seismic"
        residual = abs(seed_twt - track["seed_twt_ms"])
        mass = horizon_consistency_mass(residual_ms=residual, coverage=track["coverage"])
        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)

        png = get_visualizer().create_horizon_section_image(
            data=section, crossline_range=(xl_min, xl_max), sample_range=(s_start, s_end),
            horizon_twt=track["horizon_twt"], well_crossline=(xl_min + xl_max) // 2,
            seed_twt_ms=track["seed_twt_ms"], residual_ms=residual, coverage=track["coverage"],
            polarity=track["polarity"], formation_name=name or "marker", well_name=SEED_WELL,
        )
        assert png[:8] == b"\x89PNG\r\n\x1a\n", "Horizon section must render a valid PNG"
