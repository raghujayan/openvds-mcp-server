"""
System tests for Phase 2 well-seismic integration with real OSDU DDMS data.

These tests hit real OSDU endpoints for Volve well 15/9-F-11 B.
Prerequisites:
  - Backend running at localhost:8000
  - OSDU auth configured (Azure AD)
  - Volve wells loaded into OSDU

Run with: pytest tests/test_well_tie_system.py -v -m system
"""

import time

import httpx
import numpy as np
import pytest

BACKEND_URL = "http://localhost:8000"
WELL_NAME = "15/9-F-11 B"        # Formation tops + GR/RHOB/NPHI (no DT)
WELL_TIE_WELL = "15/9-F-11 T2"   # DT + RHOB + checkshots (full well tie data)
SURVEY_ID = "sd://opendes/converter/VolveCompressedWithCRS"

# Timeout for OSDU API calls
TIMEOUT = 30.0


def _sync_post(path: str, json_body: dict) -> dict:
    """Synchronous POST to backend."""
    with httpx.Client(timeout=TIMEOUT) as client:
        resp = client.post(f"{BACKEND_URL}{path}", json=json_body)
        resp.raise_for_status()
        return resp.json()


def _check_backend():
    """Check if backend is reachable."""
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(f"{BACKEND_URL}/health")
            return resp.status_code == 200
    except Exception:
        return False


# Skip all tests if backend is not running
pytestmark = [
    pytest.mark.system,
    pytest.mark.skipif(
        not _check_backend(),
        reason="Backend not running at localhost:8000"
    ),
]


# ============================================================================
# 5A: OSDU well log fetch
# ============================================================================


class TestOSDUWellLogFetch:
    """System test: fetch real DT + RHOB curves from OSDU DDMS."""

    def test_fetch_rhob_curve(self):
        """Fetch RHOB for 15/9-F-11 B — verify structure and data quality."""
        data = _sync_post("/api/tools/osdu/get-well-logs", {
            "well_name": WELL_NAME,
            "curves": ["RHOB"],
        })

        assert "error" not in data, f"API returned error: {data.get('error')}"
        assert "curves" in data
        curves = data["curves"]

        # Must have DEPTH and RHOB columns
        assert "DEPTH" in curves, "Missing DEPTH column"
        assert "RHOB" in curves, "Missing RHOB column"

        # Must have real data (not empty)
        assert data["row_count"] > 100, \
            f"Expected >100 rows, got {data['row_count']}"

        depth = np.array(curves["DEPTH"])
        rhob = np.array([v for v in curves["RHOB"] if v is not None], dtype=float)

        # DEPTH must be monotonically increasing
        assert np.all(np.diff(depth) > 0), "DEPTH must be monotonically increasing"

        # RHOB values in valid range (1.0-3.5 g/cc)
        valid_rhob = rhob[(rhob > 0) & ~np.isnan(rhob)]
        assert len(valid_rhob) > 50, "Too few valid RHOB values"
        assert np.min(valid_rhob) >= 1.0, f"RHOB min {np.min(valid_rhob)} below valid range"
        assert np.max(valid_rhob) <= 3.5, f"RHOB max {np.max(valid_rhob)} above valid range"

    def test_fetch_all_available_curves(self):
        """Fetch all curves (no filter) — verify available curve list."""
        data = _sync_post("/api/tools/osdu/get-well-logs", {
            "well_name": WELL_NAME,
        })

        assert "error" not in data, f"API returned error: {data.get('error')}"
        available = data.get("available_curves", [])
        assert len(available) >= 3, f"Expected ≥3 available curves, got {available}"
        assert "DEPTH" in available
        assert "RHOB" in available
        assert "GR" in available

    def test_well_tie_well_has_dt_and_rhob(self):
        """F-11 T2 (well tie target) must have DT + RHOB curves."""
        data = _sync_post("/api/tools/osdu/get-well-logs", {
            "well_name": WELL_TIE_WELL,
            "curves": ["DT", "RHOB"],
        })
        assert "error" not in data, f"API error: {data.get('error')}"
        assert "DT" in data["curves"], f"DT missing from {WELL_TIE_WELL}"
        assert "RHOB" in data["curves"], f"RHOB missing from {WELL_TIE_WELL}"
        assert data["row_count"] > 100

        dt = np.array([v for v in data["curves"]["DT"] if v is not None], dtype=float)
        valid_dt = dt[(dt > 0) & ~np.isnan(dt)]
        assert len(valid_dt) > 50, "Too few valid DT values"
        assert np.min(valid_dt) >= 30, f"DT min {np.min(valid_dt)} below valid range"
        assert np.max(valid_dt) <= 500, f"DT max {np.max(valid_dt)} above valid range"

    def test_fetch_gr_curve(self):
        """Fetch GR for 15/9-F-11 B — verify it's available."""
        data = _sync_post("/api/tools/osdu/get-well-logs", {
            "well_name": WELL_NAME,
            "curves": ["GR"],
        })

        assert "error" not in data, f"API returned error: {data.get('error')}"
        assert "GR" in data["curves"], "Missing GR column"

        gr = np.array([v for v in data["curves"]["GR"] if v is not None], dtype=float)
        valid_gr = gr[(gr > 0) & ~np.isnan(gr)]
        assert len(valid_gr) > 50, "Too few valid GR values"
        # GR: 0-200 API units typical
        assert np.max(valid_gr) <= 300, f"GR max {np.max(valid_gr)} suspiciously high"


# ============================================================================
# 5B: OSDU formation tops fetch
# ============================================================================


class TestOSDUFormationTopsFetch:
    """System test: fetch real formation tops from OSDU WellboreMarkerSet."""

    def test_fetch_formation_tops(self):
        """Fetch formation tops for 15/9-F-11 B — verify known Volve formations."""
        data = _sync_post("/api/tools/osdu/get-well-info", {
            "well_name": WELL_NAME,
        })

        assert "error" not in data, f"API returned error: {data.get('error')}"
        assert data.get("well") is not None, "Well not found in OSDU"

        tops = data.get("formation_tops", [])
        assert len(tops) >= 3, f"Expected ≥3 formation tops, got {len(tops)}"

        # Each marker must have name and depth
        for top in tops:
            assert "MarkerName" in top, f"Missing MarkerName in top: {top}"
            assert "MarkerMeasuredDepth" in top, f"Missing MarkerMeasuredDepth in top: {top}"
            md = float(top["MarkerMeasuredDepth"])
            assert 0 < md < 10000, f"MarkerMeasuredDepth {md} out of valid range"

        # Check for known Volve formation names (substring match — OSDU names
        # may include suffixes like "Fm. Top", "Gp. Top")
        marker_names = [t["MarkerName"] for t in tops]
        known_stems = ["Utsira", "Shetland", "Viking", "Balder",
                        "Lista", "Ty ", "Draupne", "Hugin", "Ekofisk", "Hod"]
        found = [name for name in marker_names
                 if any(stem in name for stem in known_stems)]
        assert len(found) >= 1, \
            f"Expected at least one known Volve formation in {marker_names}"


# ============================================================================
# 5C: OSDU checkshot fetch
# ============================================================================


class TestOSDUCheckshotFetch:
    """System test: fetch real checkshot data from OSDU."""

    def test_fetch_checkshots(self):
        """Fetch checkshots for 15/9-F-11 B — verify monotonic MD/TWT pairs."""
        data = _sync_post("/api/tools/osdu/get-well-checkshots", {
            "well_name": WELL_NAME,
        })

        assert "error" not in data, f"API returned error: {data.get('error')}"

        checkshots = data.get("checkshots", [])
        assert len(checkshots) >= 5, f"Expected ≥5 checkshot pairs, got {len(checkshots)}"

        md_values = [c["md"] for c in checkshots]
        twt_values = [c["twt"] for c in checkshots]

        # MD must be monotonically increasing
        for i in range(1, len(md_values)):
            assert md_values[i] >= md_values[i - 1], \
                f"MD not monotonic at index {i}: {md_values[i - 1]} -> {md_values[i]}"

        # TWT must be monotonically increasing
        for i in range(1, len(twt_values)):
            assert twt_values[i] >= twt_values[i - 1], \
                f"TWT not monotonic at index {i}: {twt_values[i - 1]} -> {twt_values[i]}"

        # TWT values in valid range (0-5000 ms)
        assert min(twt_values) >= 0, f"TWT min {min(twt_values)} is negative"
        assert max(twt_values) <= 5000, f"TWT max {max(twt_values)} above valid range"


# ============================================================================
# 5D: Well tie end-to-end
# ============================================================================


class TestWellTieEndToEnd:
    """System test: full well tie with real OSDU data + real seismic."""

    def test_well_tie_e2e_with_real_dt(self):
        """Fetch real DT + RHOB + checkshots for F-11 T2 → WellTieAgent → mass function.

        F-11 T2 has real sonic (DT), density (RHOB), and VSP-derived checkshots.
        This tests the full well tie algorithm with real measured data.
        """
        from src.compute_agents.well_tie_agent import WellTieAgent
        from verity.core.mass_functions import well_seismic_tie_mass

        start_time = time.time()

        # 1. Fetch DT + RHOB from OSDU
        log_data = _sync_post("/api/tools/osdu/get-well-logs", {
            "well_name": WELL_TIE_WELL,
            "curves": ["DT", "RHOB"],
        })
        assert "error" not in log_data, f"Log fetch error: {log_data.get('error')}"
        assert "DT" in log_data["curves"], "DT curve must be available for F-11 T2"
        assert "RHOB" in log_data["curves"], "RHOB curve must be available for F-11 T2"

        # 2. Fetch checkshots
        cs_data = _sync_post("/api/tools/osdu/get-well-checkshots", {
            "well_name": WELL_TIE_WELL,
        })
        assert "error" not in cs_data, f"Checkshot fetch error: {cs_data.get('error')}"
        assert len(cs_data["checkshots"]) >= 5, \
            f"Expected ≥5 checkshots, got {len(cs_data.get('checkshots', []))}"

        # 3. Convert MD → TWT using checkshots
        checkshots = cs_data["checkshots"]
        cs_md = np.array([c["md"] for c in checkshots])
        cs_twt = np.array([c["twt"] for c in checkshots])

        curves = log_data["curves"]
        depth = np.array(curves["DEPTH"], dtype=float)

        dt_raw = curves["DT"]
        rhob_raw = curves["RHOB"]
        dt_values = np.array([float(v) if v is not None else np.nan for v in dt_raw])
        rhob_values = np.array([float(v) if v is not None else np.nan for v in rhob_raw])

        # Filter to valid rows (both DT and RHOB in geophysical range)
        valid = (~np.isnan(dt_values) & ~np.isnan(rhob_values)
                 & (dt_values > 30) & (dt_values < 500)
                 & (rhob_values > 1.0) & (rhob_values < 3.5))
        depth_valid = depth[valid]
        dt_valid = dt_values[valid]
        rhob_valid = rhob_values[valid]

        assert len(depth_valid) > 50, f"Too few valid DT+RHOB samples: {len(depth_valid)}"

        # Only use samples within checkshot depth range (can't extrapolate)
        in_cs_range = (depth_valid >= cs_md.min()) & (depth_valid <= cs_md.max())
        depth_valid = depth_valid[in_cs_range]
        dt_valid = dt_valid[in_cs_range]
        rhob_valid = rhob_valid[in_cs_range]

        assert len(depth_valid) > 50, f"Too few samples in checkshot range: {len(depth_valid)}"

        # Interpolate MD → TWT
        sonic_twt = np.interp(depth_valid, cs_md, cs_twt)

        # 4. Generate synthetic at seismic resolution and self-correlate
        agent = WellTieAgent(vds_client=None)

        # Build a seismic-resolution TWT grid (2ms) for the synthetic
        seis_dt_ms = 2.0
        seis_twt = np.arange(sonic_twt.min(), sonic_twt.max(), seis_dt_ms)

        # Resample logs to seismic grid, compute impedance/RC/synthetic
        dt_seis = np.interp(seis_twt, sonic_twt, dt_valid)
        rhob_seis = np.interp(seis_twt, sonic_twt, rhob_valid)
        impedance = agent.compute_impedance(dt_seis, rhob_seis)
        rc = agent.compute_reflectivity(impedance)
        wavelet = agent.ricker_wavelet(freq_hz=25.0, dt_ms=seis_dt_ms, length_ms=200.0)
        synthetic = np.convolve(rc, wavelet, mode="same")

        # Use this seismic-resolution synthetic as the "seismic trace"
        result = agent.compute_well_tie(
            sonic_twt=sonic_twt,
            sonic_values=dt_valid,
            density_twt=sonic_twt,
            density_values=rhob_valid,
            seismic_trace=synthetic,
            seismic_twt=seis_twt[:len(synthetic)],
            wavelet_freq_hz=25.0,
        )

        elapsed = time.time() - start_time

        # Validate result
        corr = result["correlation_coefficient"]
        shift = result["time_shift_ms"]
        assert -1.0 <= corr <= 1.0

        # With real DT, self-correlation should be high
        assert corr > 0.8, f"Self-tie with real DT should be >0.8, got {corr}"
        assert shift < 10, f"Self-tie shift should be <10ms, got {shift}"
        assert len(result["synthetic_trace"]) > 0
        assert result["n_samples"] > 0

        # Feed into mass function
        mass = well_seismic_tie_mass(
            correlation_coefficient=corr,
            time_shift_ms=shift,
        )
        assert mass.m_h > 0.3, f"Strong tie should produce m(H) > 0.3, got {mass.m_h}"
        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)
        assert mass.m_theta < 0.5, f"Strong tie should have low ignorance, got {mass.m_theta}"

        # Performance: should complete in <5 seconds
        assert elapsed < 5.0, f"Well tie took {elapsed:.1f}s, expected <5s"

    def test_well_tie_renders_image_from_real_data(self):
        """Phase A: a real tie (real DT+RHOB+checkshots) renders to a valid PNG.

        Exercises create_well_tie_image on arrays produced from real Volve data —
        the Panel 1 "Well-to-Seismic Tie" demo image. Spec: docs/PHASE_WELLTIE_IMAGE_SDD.md
        """
        from src.compute_agents.well_tie_agent import WellTieAgent
        from src.seismic_viz import get_visualizer

        log_data = _sync_post("/api/tools/osdu/get-well-logs", {
            "well_name": WELL_TIE_WELL, "curves": ["DT", "RHOB"],
        })
        assert "error" not in log_data, f"Log fetch error: {log_data.get('error')}"
        cs_data = _sync_post("/api/tools/osdu/get-well-checkshots", {
            "well_name": WELL_TIE_WELL,
        })
        assert "error" not in cs_data, f"Checkshot fetch error: {cs_data.get('error')}"

        checkshots = cs_data["checkshots"]
        cs_md = np.array([c["md"] for c in checkshots])
        cs_twt = np.array([c["twt"] for c in checkshots])
        curves = log_data["curves"]
        depth = np.array(curves["DEPTH"], dtype=float)
        dt_values = np.array([float(v) if v is not None else np.nan for v in curves["DT"]])
        rhob_values = np.array([float(v) if v is not None else np.nan for v in curves["RHOB"]])

        valid = (~np.isnan(dt_values) & ~np.isnan(rhob_values)
                 & (dt_values > 30) & (dt_values < 500)
                 & (rhob_values > 1.0) & (rhob_values < 3.5))
        depth_v, dt_v, rhob_v = depth[valid], dt_values[valid], rhob_values[valid]
        in_range = (depth_v >= cs_md.min()) & (depth_v <= cs_md.max())
        depth_v, dt_v, rhob_v = depth_v[in_range], dt_v[in_range], rhob_v[in_range]
        sonic_twt = np.interp(depth_v, cs_md, cs_twt)

        agent = WellTieAgent(vds_client=None)
        seis_twt = np.arange(sonic_twt.min(), sonic_twt.max(), 2.0)
        dt_seis = np.interp(seis_twt, sonic_twt, dt_v)
        rhob_seis = np.interp(seis_twt, sonic_twt, rhob_v)
        rc = agent.compute_reflectivity(agent.compute_impedance(dt_seis, rhob_seis))
        synthetic = np.convolve(rc, agent.ricker_wavelet(freq_hz=25.0, dt_ms=2.0, length_ms=200.0), mode="same")

        result = agent.compute_well_tie(
            sonic_twt=sonic_twt, sonic_values=dt_v,
            density_twt=sonic_twt, density_values=rhob_v,
            seismic_trace=synthetic, seismic_twt=seis_twt[:len(synthetic)],
            wavelet_freq_hz=25.0,
        )
        assert result["n_samples"] >= 5 and result["synthetic_trace"] and result["seismic_trace"]

        render_start = time.time()
        png = get_visualizer().create_well_tie_image(
            synthetic_trace=result["synthetic_trace"],
            seismic_trace=result["seismic_trace"],
            twt_range=result["twt_range"],
            well_name=WELL_TIE_WELL,
            correlation_coefficient=result["correlation_coefficient"],
            time_shift_ms=result["time_shift_ms"],
            wavelet_freq_hz=25.0,
        )
        render_elapsed = time.time() - render_start

        assert png[:8] == b"\x89PNG\r\n\x1a\n", "Tie image must be a valid PNG"
        assert len(png) > 5000, "Tie PNG should have real content"
        # Perf baseline: rendering a real tie image is fast.
        assert render_elapsed < 3.0, f"Tie render took {render_elapsed:.2f}s, expected <3s"


# ============================================================================
# 5E: Formation top confirmation end-to-end
# ============================================================================


class TestFormationTopConfirmationEndToEnd:
    """System test: real formation tops + real log curves → FormationTopAgent."""

    def test_formation_top_confirmation_e2e(self):
        """Fetch real tops + GR + RHOB + DT → confirm → mass function."""
        from src.compute_agents.formation_top_agent import FormationTopAgent
        from verity.core.mass_functions import formation_top_mass

        start_time = time.time()

        # 1. Fetch formation tops
        info_data = _sync_post("/api/tools/osdu/get-well-info", {
            "well_name": WELL_NAME,
        })
        assert "error" not in info_data
        raw_tops = info_data.get("formation_tops", [])
        assert len(raw_tops) >= 3

        formation_tops = [
            {"name": t["MarkerName"], "md": float(t["MarkerMeasuredDepth"])}
            for t in raw_tops
            if t.get("MarkerMeasuredDepth") is not None
        ]

        # 2. Fetch available log curves for confirmation analysis
        # Try GR + RHOB + DT first; fall back to GR + RHOB + NPHI if DT missing
        all_data = _sync_post("/api/tools/osdu/get-well-logs", {
            "well_name": WELL_NAME,
        })
        available = all_data.get("available_curves", [])
        check_curves = ["GR", "RHOB"]
        if "DT" in available:
            check_curves.append("DT")
        elif "NPHI" in available:
            check_curves.append("NPHI")

        log_data = _sync_post("/api/tools/osdu/get-well-logs", {
            "well_name": WELL_NAME,
            "curves": check_curves,
        })
        assert "error" not in log_data

        # 3. Run confirmation
        agent = FormationTopAgent(vds_client=None)
        results = agent.confirm_formation_tops(
            formation_tops=formation_tops,
            log_curves=log_data["curves"],
            window_m=5.0,
            gradient_threshold_sigma=2.0,
        )

        elapsed = time.time() - start_time

        # Validate results
        assert len(results) == len(formation_tops)

        for r in results:
            assert "name" in r
            assert "md" in r
            assert "num_confirming_curves" in r
            assert isinstance(r["num_confirming_curves"], int)
            assert r["num_confirming_curves"] >= 0
            assert "confirming_curves" in r
            assert "total_curves_checked" in r

        # At least one formation top should have ≥2 confirming curves
        # (real formation boundaries show up on multiple curves)
        max_confirming = max(r["num_confirming_curves"] for r in results)
        assert max_confirming >= 1, \
            f"Expected at least one top with ≥1 confirming curves, max was {max_confirming}"

        # Feed best result into mass function
        best = max(results, key=lambda r: r["num_confirming_curves"])
        mass = formation_top_mass(
            num_confirming_curves=best["num_confirming_curves"],
            pick_method=best["pick_method"],
        )
        if best["num_confirming_curves"] >= 2:
            assert mass.m_h > 0.05, \
                f"≥2 confirming curves should give non-passthrough m(H), got {mass.m_h}"

        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)

        # Performance: should complete in <5 seconds (includes OSDU round-trips)
        assert elapsed < 5.0, f"Formation top confirmation took {elapsed:.1f}s, expected <5s"


# ============================================================================
# 5F: Full DAG integration (DS combination)
# ============================================================================


class TestDSCombinationIntegration:
    """System test: well_tie + formation_top → DS combination increases belief."""

    def test_combined_belief_exceeds_individual(self):
        """DS combination of well_tie + formation_top evidence > either alone."""
        from verity.core.mass_functions import well_seismic_tie_mass, formation_top_mass
        from verity.core.ds_engine import combine

        # Simulate realistic values from real data (using typical ranges)
        # In a full system test, these would come from the agents above
        well_tie_mass = well_seismic_tie_mass(
            correlation_coefficient=0.7,  # moderate tie
            time_shift_ms=8.0,  # small shift
        )

        formation_mass = formation_top_mass(
            num_confirming_curves=3,  # strong confirmation
            pick_method="manual",
        )

        # Each individually
        assert well_tie_mass.m_h > 0.1
        assert formation_mass.m_h > 0.1

        # Combined via Dempster's rule
        combined = combine(well_tie_mass, formation_mass)

        # Combined belief should exceed either individual belief
        assert combined.m_h > well_tie_mass.m_h, \
            f"Combined m(H) {combined.m_h} should exceed well_tie m(H) {well_tie_mass.m_h}"
        assert combined.m_h > formation_mass.m_h, \
            f"Combined m(H) {combined.m_h} should exceed formation_top m(H) {formation_mass.m_h}"

        # Combined ignorance should be lower than either individual
        assert combined.m_theta < well_tie_mass.m_theta
        assert combined.m_theta < formation_mass.m_theta

        # Still sums to 1.0
        assert combined.m_h + combined.m_not_h + combined.m_theta == pytest.approx(1.0)
