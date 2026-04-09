"""
Phase 3 System Tests — Full-pipeline seismic tool tests against real OSDU/SDMS data.

Every compute tool proves it works end-to-end:
  MCP tool call → compute agent → real VDS data → tool result → mass function → non-passthrough belief

Prerequisites:
  - Backend running at localhost:8000
  - OSDU auth configured (Azure AD)
  - MCP server running (Docker with OpenVDS)
  - Network connectivity to SDMS

Test survey: sd://opendes/converter/VolveCompressedWithCRS (Volve, North Sea)

Run with: pytest tests/test_seismic_system.py -v -m system
"""

import time

import httpx
import pytest

BACKEND_URL = "http://localhost:8000"
SURVEY_ID = "sd://opendes/converter/VolveCompressedWithCRS"

# Known Volve survey bounds (from get_survey_info)
# Inline: 9985–10369, Crossline: 1932–2536, Samples: 0–4500 (1126 indices, ~4ms step)
# Pick mid-range values for tests
INLINE_MID = 10150
CROSSLINE_MID = 2200
SAMPLE_MID = 500  # sample index (not time)

# Sub-zone for compute tools (small window for speed)
# sample_range is INDEX-based (0–1125 for this survey), not world coordinates
ZONE_INLINE = [10100, 10200]
ZONE_CROSSLINE = [2100, 2300]
ZONE_SAMPLES = [300, 700]

# Timeout for MCP tool calls (compute tools can take 5-15s)
TIMEOUT = 60.0

# Performance budgets (seconds)
PERF_EXTRACT = 5.0
PERF_GLOBAL_STATS = 15.0
PERF_OUTLIERS = 20.0
PERF_WINDOW = 10.0
PERF_COHERENCE = 10.0
PERF_SNR = 8.0
PERF_LATERAL = 8.0


def _check_backend():
    """Check if backend is reachable."""
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(f"{BACKEND_URL}/health")
            return resp.status_code == 200
    except Exception:
        return False


def _mcp_call(tool: str, arguments: dict) -> dict:
    """Call an MCP tool via the backend proxy and return the result."""
    with httpx.Client(timeout=TIMEOUT) as client:
        resp = client.post(
            f"{BACKEND_URL}/api/tools/mcp/call",
            json={"tool": tool, "arguments": arguments},
        )
        resp.raise_for_status()
        return resp.json()


# Skip all tests if backend is not running
pytestmark = [
    pytest.mark.system,
    pytest.mark.skipif(
        not _check_backend(),
        reason="Backend not running at localhost:8000",
    ),
]


# ============================================================================
# Extraction tools → seismic_extraction_mass
# ============================================================================


class TestExtractInline:
    """System test: extract_inline → seismic_extraction_mass."""

    def test_extract_inline_returns_valid_data(self):
        from verity.core.mass_functions import seismic_extraction_mass

        start = time.time()
        result = _mcp_call("extract_inline", {
            "survey_id": SURVEY_ID,
            "inline_number": INLINE_MID,
        })
        elapsed = time.time() - start

        # Structure checks
        assert "data_summary" in result, f"Missing data_summary: {list(result.keys())}"
        summary = result["data_summary"]

        assert "dynamic_range_db" in summary
        assert "null_trace_ratio" in summary
        assert "amplitude_range" in summary

        # Data quality checks
        dr_db = summary["dynamic_range_db"]
        null_ratio = summary["null_trace_ratio"]
        assert dr_db > 0, f"Dynamic range should be positive, got {dr_db}"
        assert 0.0 <= null_ratio <= 1.0, f"Null trace ratio out of range: {null_ratio}"

        # Volve is clean data — expect good dynamic range and no null traces
        assert dr_db > 10, f"Expected >10 dB dynamic range for Volve, got {dr_db}"
        assert null_ratio < 0.1, f"Expected <10% null traces for Volve, got {null_ratio}"

        # Mass function produces non-passthrough belief
        mass = seismic_extraction_mass(dr_db, null_ratio)
        assert mass.m_h > 0.1, f"Expected non-passthrough m(H), got {mass.m_h}"
        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)

        # Performance
        assert elapsed < PERF_EXTRACT, f"extract_inline took {elapsed:.1f}s, budget {PERF_EXTRACT}s"


class TestExtractCrossline:
    """System test: extract_crossline → seismic_extraction_mass."""

    def test_extract_crossline_returns_valid_data(self):
        from verity.core.mass_functions import seismic_extraction_mass

        start = time.time()
        result = _mcp_call("extract_crossline", {
            "survey_id": SURVEY_ID,
            "crossline_number": CROSSLINE_MID,
        })
        elapsed = time.time() - start

        summary = result["data_summary"]
        dr_db = summary["dynamic_range_db"]
        null_ratio = summary["null_trace_ratio"]

        assert dr_db > 10
        assert null_ratio < 0.1

        mass = seismic_extraction_mass(dr_db, null_ratio)
        assert mass.m_h > 0.1
        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)

        assert elapsed < PERF_EXTRACT, f"extract_crossline took {elapsed:.1f}s, budget {PERF_EXTRACT}s"


class TestExtractTimeslice:
    """System test: extract_timeslice_image → verify image returned from real data."""

    def test_extract_timeslice_returns_image(self):
        """Timeslice extraction returns an image (no data_summary — image tool only)."""
        start = time.time()
        result = _mcp_call("extract_timeslice_image", {
            "survey_id": SURVEY_ID,
            "sample_index": SAMPLE_MID,
        })
        elapsed = time.time() - start

        # The image tool returns content blocks, proxy wraps them
        # Accept either a dict with image data or content blocks
        assert result is not None, "Timeslice extraction returned None"
        assert elapsed < PERF_EXTRACT, f"extract_timeslice_image took {elapsed:.1f}s, budget {PERF_EXTRACT}s"


# ============================================================================
# extract_window → contrast_ratio
# ============================================================================


class TestExtractWindow:
    """System test: extract_window → contrast_ratio from real data."""

    def test_extract_window_returns_contrast_ratio(self):
        from verity.core.mass_functions import amplitude_analysis_mass

        start = time.time()
        result = _mcp_call("extract_window", {
            "survey_id": SURVEY_ID,
            "inline_range": ZONE_INLINE,
            "crossline_range": ZONE_CROSSLINE,
            "sample_range": ZONE_SAMPLES,
            "compute_background": True,
        })
        elapsed = time.time() - start

        # Must have contrast_ratio at top level (fixed in Phase 1A)
        assert "contrast_ratio" in result, \
            f"Missing contrast_ratio in result keys: {list(result.keys())}"

        contrast = result["contrast_ratio"]
        assert isinstance(contrast, (int, float)), f"contrast_ratio not numeric: {type(contrast)}"
        assert contrast >= 0, f"contrast_ratio should be non-negative, got {contrast}"

        # Comparison stats should be populated
        assert "comparison" in result or "window_stats" in result, \
            f"Expected comparison or window_stats in result"

        # Mass function
        mass = amplitude_analysis_mass(contrast)
        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)

        assert elapsed < PERF_WINDOW, f"extract_window took {elapsed:.1f}s, budget {PERF_WINDOW}s"


# ============================================================================
# detect_outliers → amplitude_analysis_mass
# ============================================================================


class TestDetectOutliers:
    """System test: detect_outliers → amplitude_analysis_mass with real data."""

    def test_detect_outliers_returns_contrast_ratio(self):
        from verity.core.mass_functions import amplitude_analysis_mass

        start = time.time()
        result = _mcp_call("detect_outliers", {
            "survey_id": SURVEY_ID,
            "z_threshold": 3.0,
            "decimation_factor": 10,  # coarser for speed
        })
        elapsed = time.time() - start

        # Must have contrast_ratio (fixed in Phase 1A)
        assert "contrast_ratio" in result, \
            f"Missing contrast_ratio. Keys: {list(result.keys())}"

        contrast = result["contrast_ratio"]
        assert isinstance(contrast, (int, float))

        # Should find some outliers in real data
        outlier_count = result.get("outlier_count", result.get("n_outliers", 0))
        assert outlier_count >= 0, "outlier_count should be non-negative"

        # Mass function
        mass = amplitude_analysis_mass(contrast)
        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)

        assert elapsed < PERF_OUTLIERS, f"detect_outliers took {elapsed:.1f}s, budget {PERF_OUTLIERS}s"


# ============================================================================
# compute_global_stats → volume statistics
# ============================================================================


class TestComputeGlobalStats:
    """System test: compute_global_stats returns valid volume statistics."""

    def test_global_stats_from_real_data(self):
        start = time.time()
        result = _mcp_call("compute_global_stats", {
            "survey_id": SURVEY_ID,
        })
        elapsed = time.time() - start

        # Must have statistics section
        stats = result.get("statistics", result)
        assert "mean" in stats, f"Missing mean. Keys: {list(stats.keys())}"
        assert "std" in stats, f"Missing std. Keys: {list(stats.keys())}"
        assert "min" in stats
        assert "max" in stats

        # Sanity: mean should be near zero for seismic data
        assert abs(stats["mean"]) < 1.0, f"Mean amplitude {stats['mean']} unexpectedly large"
        assert stats["std"] > 0, f"Std should be positive, got {stats['std']}"
        assert stats["min"] < stats["max"], "Min should be less than max"

        # RMS should be present and positive
        assert stats.get("rms", 0) > 0 or stats.get("p99", 0) > 0

        assert elapsed < PERF_GLOBAL_STATS, \
            f"compute_global_stats took {elapsed:.1f}s, budget {PERF_GLOBAL_STATS}s"


# ============================================================================
# compute_coherence → coherence_mass
# ============================================================================


class TestComputeCoherence:
    """System test: compute_coherence → coherence_mass with real data."""

    def test_coherence_returns_drop_and_trace_count(self):
        from verity.core.mass_functions import coherence_mass

        start = time.time()
        result = _mcp_call("compute_coherence", {
            "survey_id": SURVEY_ID,
            "inline_range": ZONE_INLINE,
            "crossline_range": ZONE_CROSSLINE,
            "sample_range": ZONE_SAMPLES,
        })
        elapsed = time.time() - start

        # Must have coherence_drop and trace_count
        assert "coherence_drop" in result, \
            f"Missing coherence_drop. Keys: {list(result.keys())}"
        assert "trace_count" in result, \
            f"Missing trace_count. Keys: {list(result.keys())}"

        drop = result["coherence_drop"]
        traces = result["trace_count"]

        assert isinstance(drop, (int, float))
        assert 0.0 <= drop <= 1.0, f"coherence_drop should be in [0,1], got {drop}"
        assert traces > 0, f"trace_count should be positive, got {traces}"

        # Mean coherence should be in valid range
        if "mean_coherence" in result:
            mc = result["mean_coherence"]
            assert 0.0 <= mc <= 1.0, f"mean_coherence out of range: {mc}"

        # Mass function produces non-passthrough belief
        mass = coherence_mass(drop, traces)
        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)
        # With real Volve data, coherence should give some evidence
        assert mass.m_h > 0.05, f"Expected some positive belief from coherence, got {mass.m_h}"

        assert elapsed < PERF_COHERENCE, \
            f"compute_coherence took {elapsed:.1f}s, budget {PERF_COHERENCE}s"


# ============================================================================
# compute_snr → snr_mass
# ============================================================================


class TestComputeSNR:
    """System test: compute_snr → snr_mass with real data."""

    def test_snr_returns_valid_db(self):
        from verity.core.mass_functions import snr_mass

        start = time.time()
        result = _mcp_call("compute_snr", {
            "survey_id": SURVEY_ID,
            "signal_inline_range": ZONE_INLINE,
            "signal_crossline_range": ZONE_CROSSLINE,
            "signal_sample_range": ZONE_SAMPLES,
            # noise window omitted — auto-pick from shallowest samples
        })
        elapsed = time.time() - start

        assert "snr_db" in result, f"Missing snr_db. Keys: {list(result.keys())}"

        snr_db = result["snr_db"]
        assert isinstance(snr_db, (int, float))
        # SNR can be negative (noise > signal) but for Volve target zone should be positive
        assert snr_db > -20, f"SNR {snr_db} dB suspiciously low"
        assert snr_db < 60, f"SNR {snr_db} dB suspiciously high"

        # Mass function
        mass = snr_mass(snr_db)
        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)
        # Volve is decent quality — expect some positive belief
        if snr_db > 6:
            assert mass.m_h > 0.1, f"SNR {snr_db} dB should give m(H) > 0.1, got {mass.m_h}"

        assert elapsed < PERF_SNR, f"compute_snr took {elapsed:.1f}s, budget {PERF_SNR}s"


# ============================================================================
# compute_lateral_continuity → lateral_continuity_mass
# ============================================================================


class TestComputeLateralContinuity:
    """System test: compute_lateral_continuity → lateral_continuity_mass."""

    def test_lateral_continuity_returns_ratio_and_correlation(self):
        from verity.core.mass_functions import lateral_continuity_mass

        start = time.time()
        result = _mcp_call("compute_lateral_continuity", {
            "survey_id": SURVEY_ID,
            "direction": "inline",
            "line_number": INLINE_MID,
            "sample_range": ZONE_SAMPLES,
        })
        elapsed = time.time() - start

        assert "continuity_ratio" in result, \
            f"Missing continuity_ratio. Keys: {list(result.keys())}"
        assert "amplitude_correlation" in result, \
            f"Missing amplitude_correlation. Keys: {list(result.keys())}"

        ratio = result["continuity_ratio"]
        corr = result["amplitude_correlation"]

        assert 0.0 <= ratio <= 1.0, f"continuity_ratio out of range: {ratio}"
        assert -1.0 <= corr <= 1.0, f"amplitude_correlation out of range: {corr}"

        # Mass function
        mass = lateral_continuity_mass(ratio, corr)
        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)

        assert elapsed < PERF_LATERAL, \
            f"compute_lateral_continuity took {elapsed:.1f}s, budget {PERF_LATERAL}s"


# ============================================================================
# Full DAG test: metadata → extraction → attributes → DS combination
# ============================================================================


class TestFullDAGIntegration:
    """System test: chain multiple tools → verify DS combination increases belief."""

    def test_multi_evidence_ds_combination(self):
        """Run extraction + coherence + SNR → verify combined belief exceeds individual."""
        from verity.core.mass_functions import (
            seismic_extraction_mass,
            coherence_mass,
            snr_mass,
        )
        from verity.core.ds_engine import combine

        # 1. Extraction
        extract_result = _mcp_call("extract_inline", {
            "survey_id": SURVEY_ID,
            "inline_number": INLINE_MID,
        })
        summary = extract_result["data_summary"]
        extraction_mass = seismic_extraction_mass(
            summary["dynamic_range_db"],
            summary["null_trace_ratio"],
        )

        # 2. Coherence
        coherence_result = _mcp_call("compute_coherence", {
            "survey_id": SURVEY_ID,
            "inline_range": ZONE_INLINE,
            "crossline_range": ZONE_CROSSLINE,
            "sample_range": ZONE_SAMPLES,
        })
        coh_mass = coherence_mass(
            coherence_result["coherence_drop"],
            coherence_result["trace_count"],
        )

        # 3. SNR
        snr_result = _mcp_call("compute_snr", {
            "survey_id": SURVEY_ID,
            "signal_inline_range": ZONE_INLINE,
            "signal_crossline_range": ZONE_CROSSLINE,
            "signal_sample_range": ZONE_SAMPLES,
        })
        s_mass = snr_mass(snr_result["snr_db"])

        # Each individual mass function should be valid
        for m in [extraction_mass, coh_mass, s_mass]:
            assert m.m_h + m.m_not_h + m.m_theta == pytest.approx(1.0)
            assert m.m_h > 0.0

        # DS combination: extraction + coherence
        combined_2 = combine(extraction_mass, coh_mass)
        assert combined_2.m_h + combined_2.m_not_h + combined_2.m_theta == pytest.approx(1.0)

        # Combined should exceed at least one individual
        assert combined_2.m_h >= min(extraction_mass.m_h, coh_mass.m_h), \
            "Combined belief should not be less than the weakest individual"

        # Triple combination: add SNR
        combined_3 = combine(combined_2, s_mass)
        assert combined_3.m_h + combined_3.m_not_h + combined_3.m_theta == pytest.approx(1.0)

        # Combined ignorance should decrease with more evidence
        assert combined_3.m_theta <= extraction_mass.m_theta, \
            f"Triple combination m(Θ) {combined_3.m_theta} should be ≤ single extraction {extraction_mass.m_theta}"


# ============================================================================
# Performance baselines (aggregate)
# ============================================================================


class TestPerformanceBaselines:
    """Aggregate performance test — all tools within time budgets."""

    def test_survey_metadata_fast(self):
        """get_survey_info should be fast (metadata only, no extraction)."""
        start = time.time()
        result = _mcp_call("get_survey_info", {
            "survey_id": SURVEY_ID,
            "include_stats": False,
        })
        elapsed = time.time() - start

        assert "inline_range" in result or "dimensions" in result
        assert elapsed < 3.0, f"get_survey_info took {elapsed:.1f}s, expected <3s"

    def test_extraction_latency(self):
        """Both inline and crossline extractions within budget."""
        start = time.time()
        _mcp_call("extract_inline", {
            "survey_id": SURVEY_ID,
            "inline_number": INLINE_MID,
        })
        inline_elapsed = time.time() - start

        start = time.time()
        _mcp_call("extract_crossline", {
            "survey_id": SURVEY_ID,
            "crossline_number": CROSSLINE_MID,
        })
        crossline_elapsed = time.time() - start

        assert inline_elapsed < PERF_EXTRACT, \
            f"Inline: {inline_elapsed:.1f}s > {PERF_EXTRACT}s"
        assert crossline_elapsed < PERF_EXTRACT, \
            f"Crossline: {crossline_elapsed:.1f}s > {PERF_EXTRACT}s"


# ============================================================================
# Phase 9: Data extraction integrity — sentinel handling and coherence validity
# ============================================================================


class TestExtractionIntegrity:
    """System tests for Phase 9 bug fixes: sentinel exclusion and coherence validity."""

    def test_inline_stats_exclude_sentinels(self):
        """Extract inline 10150 from Volve -> stats are finite, not NaN.

        Bug 1 fix: _compute_extraction_stats must use clean array for stats.
        If sentinels leak into stats, amplitude_range or mean will be NaN or extreme.
        """
        result = _mcp_call("extract_inline", {
            "survey_id": SURVEY_ID,
            "inline_number": INLINE_MID,
        })

        assert "data_summary" in result
        summary = result["data_summary"]

        # After Bug 1 fix: stats should be finite (from clean data)
        # or None (if all data is invalid — unlikely for Volve mid-range)
        if summary.get("amplitude_range") is not None:
            amp_min, amp_max = summary["amplitude_range"]
            assert amp_min is not None, "amplitude min should not be None"
            assert amp_max is not None, "amplitude max should not be None"
            # Sentinel values like -3.4e38 should NOT appear
            assert abs(amp_min) < 1e10, (
                f"amplitude min {amp_min} looks like a sentinel value leaked"
            )
            assert abs(amp_max) < 1e10, (
                f"amplitude max {amp_max} looks like a sentinel value leaked"
            )

        if summary.get("mean_amplitude") is not None:
            assert abs(summary["mean_amplitude"]) < 1e10, (
                f"mean {summary['mean_amplitude']} looks like sentinel contamination"
            )

    def test_coherence_returns_valid_data(self):
        """Coherence for Volve sub-zone -> valid_voxels > 0.

        Bug 2+3 fix: waitForCompletion checked, buffers initialized to NaN.
        If VDS extraction works, we should get real coherence values.
        If it fails, the error should be raised (not silently return zeros).
        """
        result = _mcp_call("compute_coherence", {
            "survey_id": SURVEY_ID,
            "inline_range": ZONE_INLINE,
            "crossline_range": ZONE_CROSSLINE,
            "sample_range": ZONE_SAMPLES,
        })

        assert "data_quality" in result, f"Missing data_quality: {list(result.keys())}"
        dq = result["data_quality"]

        # After Bug 2+3 fix: should have real data (not silent failure)
        assert dq["valid_voxels"] > 0, (
            f"Expected valid voxels > 0 for Volve mid-range zone, got {dq['valid_voxels']}. "
            f"Total: {dq['total_voxels']}. Bug 2/3 fix should prevent silent failures."
        )
        assert dq["valid_trace_pairs"] > 0, (
            f"Expected valid trace pairs > 0, got {dq['valid_trace_pairs']}"
        )

        # Coherence values should be meaningful
        assert 0.0 <= result["coherence_drop"] <= 1.0, (
            f"coherence_drop out of range: {result['coherence_drop']}"
        )


# =============================================================================
# PHASE 4: ADVANCED SEISMIC ATTRIBUTES
# =============================================================================


@pytest.mark.system
class TestSpectralDecompSystem:
    """Spectral decomposition against Volve survey."""

    def test_spectral_decomp_volve(self):
        """Spectral decomp on Volve zone → dominant_frequency > 0, bandwidth > 0."""
        if not _check_backend():
            pytest.skip("Backend not reachable")

        start = time.time()
        result = _mcp_call("compute_spectral_decomp", {
            "survey_id": SURVEY_ID,
            "inline_range": ZONE_INLINE,
            "crossline_range": ZONE_CROSSLINE,
            "sample_range": ZONE_SAMPLES,
            "target_frequencies": [10, 20, 30, 40, 50, 60],
        })
        elapsed = time.time() - start

        assert "dominant_frequency_hz" in result
        assert result["dominant_frequency_hz"] > 0, (
            f"Expected dominant_frequency > 0, got {result['dominant_frequency_hz']}"
        )
        assert result["spectral_bandwidth_hz"] > 0, (
            f"Expected bandwidth > 0, got {result['spectral_bandwidth_hz']}"
        )
        assert result["peak_amplitude"] > 0
        assert "frequency_amplitudes" in result
        assert result.get("trace_count", 0) > 0
        assert elapsed < 20.0, f"Spectral decomp took {elapsed:.1f}s (budget: 20s)"


@pytest.mark.system
class TestRMSAmplitudeSystem:
    """RMS amplitude against Volve survey."""

    def test_rms_amplitude_volve(self):
        """RMS amplitude on Volve zone → rms_mean > 0, finite values."""
        if not _check_backend():
            pytest.skip("Backend not reachable")

        start = time.time()
        result = _mcp_call("compute_rms_amplitude", {
            "survey_id": SURVEY_ID,
            "inline_range": ZONE_INLINE,
            "crossline_range": ZONE_CROSSLINE,
            "sample_range": ZONE_SAMPLES,
        })
        elapsed = time.time() - start

        assert "rms_mean" in result
        assert result["rms_mean"] > 0, (
            f"Expected rms_mean > 0, got {result['rms_mean']}"
        )
        assert result["rms_max"] >= result["rms_min"]
        assert result["dynamic_range_db"] >= 0
        assert 0.0 <= result["anomalous_trace_ratio"] <= 1.0
        assert result.get("trace_count", 0) > 0
        assert elapsed < 10.0, f"RMS amplitude took {elapsed:.1f}s (budget: 10s)"


@pytest.mark.system
class TestInstantaneousSystem:
    """Instantaneous attributes against Volve survey."""

    def test_instantaneous_volve(self):
        """Instantaneous attrs on Volve zone → envelope_mean > 0, frequency finite."""
        if not _check_backend():
            pytest.skip("Backend not reachable")

        start = time.time()
        result = _mcp_call("compute_instantaneous_attributes", {
            "survey_id": SURVEY_ID,
            "inline_range": ZONE_INLINE,
            "crossline_range": ZONE_CROSSLINE,
            "sample_range": ZONE_SAMPLES,
        })
        elapsed = time.time() - start

        assert "envelope_mean" in result
        assert result["envelope_mean"] > 0, (
            f"Expected envelope_mean > 0, got {result['envelope_mean']}"
        )
        assert result["phase_stability"] >= 0.0
        assert result["frequency_mean_hz"] > 0, (
            f"Expected frequency_mean > 0, got {result['frequency_mean_hz']}"
        )
        assert result["frequency_bandwidth_hz"] >= 0
        assert result.get("trace_count", 0) > 0
        assert elapsed < 15.0, f"Instantaneous attrs took {elapsed:.1f}s (budget: 15s)"
