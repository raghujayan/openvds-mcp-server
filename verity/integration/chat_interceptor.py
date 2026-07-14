"""VERITY ChatInterceptor.

Intercepts each tool call during the chat loop, creates an ActivityInstance,
computes the mass function from real tool results, and builds the session DAG.

Reference: SDD Section 11.1
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, UTC
from typing import Any, Dict, List, Optional

from verity.core.activity import ActivityDAG
from verity.core.models import (
    ActivityInstance, DataRef, MassFunction, ThresholdConfig,
    ValidationResult, RuleOutcome,
)
from verity.core.mass_functions import (
    seismic_extraction_mass, amplitude_analysis_mass, snr_mass,
    coherence_mass, lateral_continuity_mass,
    spectral_decomp_mass, rms_amplitude_mass, instantaneous_attributes_mass,
    log_curve_quality_mass, well_seismic_tie_mass, formation_top_mass,
    horizon_consistency_mass,
)
from verity.core.templates import get_template
from verity.persistence.store import PersistenceStore
from verity.persistence.sync import SyncAdapter

# Passthrough mass: total ignorance (no evidence from this tool)
_PASSTHROUGH_MASS = MassFunction(m_h=0.0, m_not_h=0.0, m_theta=1.0)

# Empty validation result (no rules evaluated at tool-call time)
_EMPTY_VALIDATION = ValidationResult(
    rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False,
)

# ---------------------------------------------------------------------------
# Tool-name → template-id mapping (SDD Section 11.1.1)
# ---------------------------------------------------------------------------

_TOOL_TEMPLATE_MAP: Dict[str, str] = {
    # Seismic extraction (MCP server tools)
    "get_inline": "seismic_extraction",
    "get_crossline": "seismic_extraction",
    "get_timeslice": "seismic_extraction",
    "extract_inline": "seismic_extraction",
    "extract_crossline": "seismic_extraction",
    "extract_inline_image": "seismic_extraction",
    "extract_crossline_image": "seismic_extraction",
    "extract_timeslice_image": "seismic_extraction",
    "extract_volume_subset": "seismic_extraction",
    "extract_window": "amplitude_analysis",
    "extract_trace_at_well": "seismic_extraction",
    # Agent-based extraction
    "agent_start_extraction": "metadata_query",  # starts async job, no seismic data
    "agent_get_results": "seismic_extraction",   # returns images + statistics
    # Metadata
    "get_survey_metadata": "metadata_query",
    "get_survey_info": "metadata_query",
    "search_surveys": "metadata_query",
    "get_survey_stats": "metadata_query",
    "get_facets": "metadata_query",
    "get_cache_stats": "metadata_query",
    "survey_discovery": "metadata_query",
    # OSDU metadata/search
    "osdu_search_surveys": "metadata_query",
    "osdu_search_records": "metadata_query",
    "osdu_get_record": "metadata_query",
    "osdu_list_subprojects": "metadata_query",
    "osdu_list_datasets": "metadata_query",
    # Seismic attributes / validation
    "compute_amplitude_stats": "amplitude_analysis",
    "get_statistics": "amplitude_analysis",
    "compute_global_stats": "amplitude_analysis",
    "validate_extracted_statistics": "amplitude_analysis",
    "check_statistical_consistency": "amplitude_analysis",
    "compute_lateral_continuity": "spatial_analysis",
    "compute_coherence": "coherence_check",
    "compute_snr": "snr_computation",
    "compute_spectral_decomp": "spectral_decomposition",
    "compute_rms_amplitude": "rms_amplitude",
    "compute_instantaneous_attributes": "instantaneous_attributes",
    "detect_outliers": "amplitude_analysis",
    # Spatial
    "verify_spatial_coordinates": "metadata_query",
    "validate_vds_metadata": "metadata_query",
    # Well data
    "get_well_log": "log_extraction",
    "extract_log": "log_extraction",
    "get_formation_tops": "formation_pick",
    "compute_well_tie": "well_seismic_tie",
    "track_horizon": "horizon_validation",
    "confirm_formation_tops": "formation_pick",
    "osdu_list_wells": "metadata_query",
    "osdu_get_well_info": "metadata_query",       # returns well metadata (name, location, tops), not log curves
    "osdu_get_well_logs": "log_extraction",
    "osdu_get_well_checkshots": "metadata_query",  # checkshot table is metadata, not a log curve
    # Agent control (no evidence — passthrough)
    "agent_get_status": "metadata_query",
    "agent_pause": "metadata_query",
    "agent_resume": "metadata_query",
}

# ---------------------------------------------------------------------------
# Tool intent classification: discovery (display) vs analysis (interpretation)
# Used by validation gating to skip VERITY for pure display responses.
# Default for unknown tools: "analysis" (conservative — validate when uncertain).
# ---------------------------------------------------------------------------

_TOOL_INTENT: Dict[str, str] = {
    # Discovery — image display, metadata lookup, search results.
    # These show data without producing quantitative subsurface measurements.
    "get_inline": "discovery",
    "get_crossline": "discovery",
    "get_timeslice": "discovery",
    "extract_inline": "discovery",
    "extract_crossline": "discovery",
    "extract_inline_image": "discovery",
    "extract_crossline_image": "discovery",
    "extract_timeslice_image": "discovery",
    "extract_volume_subset": "discovery",
    "agent_start_extraction": "discovery",
    "agent_get_status": "discovery",
    "agent_pause": "discovery",
    "agent_resume": "discovery",
    "get_survey_metadata": "discovery",
    "get_survey_info": "discovery",
    "search_surveys": "discovery",
    "get_survey_stats": "discovery",
    "get_facets": "discovery",
    "get_cache_stats": "discovery",
    "survey_discovery": "discovery",
    "osdu_search_surveys": "discovery",
    "osdu_search_records": "discovery",
    "osdu_get_record": "discovery",
    "osdu_list_subprojects": "discovery",
    "osdu_list_datasets": "discovery",
    "verify_spatial_coordinates": "discovery",
    "validate_vds_metadata": "discovery",
    "osdu_list_wells": "discovery",
    "osdu_get_well_info": "discovery",
    "osdu_get_well_checkshots": "discovery",
    # Data retrieval — returns raw subsurface data (logs, tops, traces).
    # The data itself is not a claim. It becomes evidence only when Claude
    # uses it in an interpretive response, which is caught by response
    # validation (should_validate checks interpretive language).
    "extract_trace_at_well": "discovery",
    "agent_get_results": "discovery",
    "get_well_log": "discovery",
    "extract_log": "discovery",
    "get_formation_tops": "discovery",
    "osdu_get_well_logs": "discovery",
    # Analysis — compute tools that derive new measurements.
    # These produce quantitative results that directly support claims.
    "extract_window": "analysis",
    "compute_amplitude_stats": "analysis",
    "get_statistics": "analysis",
    "compute_global_stats": "analysis",
    "validate_extracted_statistics": "analysis",
    "check_statistical_consistency": "analysis",
    "compute_lateral_continuity": "analysis",
    "compute_coherence": "analysis",
    "compute_snr": "analysis",
    "compute_spectral_decomp": "analysis",
    "compute_rms_amplitude": "analysis",
    "compute_instantaneous_attributes": "analysis",
    "detect_outliers": "analysis",
    "compute_well_tie": "analysis",
    "track_horizon": "analysis",
    "confirm_formation_tops": "analysis",
}


def get_tool_intent(tool_name: str) -> str:
    """Return 'discovery' or 'analysis' for a tool.

    Unknown tools default to 'analysis' (conservative — triggers validation).
    """
    return _TOOL_INTENT.get(tool_name, "analysis")


# Well-related tools (for tracking well_data_refs in context)
_WELL_TOOLS = {
    "get_well_log", "extract_log", "get_formation_tops", "compute_well_tie",
    "confirm_formation_tops", "extract_trace_at_well", "osdu_get_well_info",
    "osdu_get_well_logs", "osdu_get_well_checkshots", "osdu_list_wells",
}


# ---------------------------------------------------------------------------
# Provenance: description, actor, data references
# ---------------------------------------------------------------------------

def _build_description(tool_name: str, tool_input: dict, tool_result: Any) -> str:
    """Generate a specific human-readable description of what this activity did."""
    survey = tool_input.get("survey_id", "")
    well = tool_input.get("well_name", "")

    if tool_name == "extract_window":
        il = tool_input.get("inline_range", [])
        xl = tool_input.get("crossline_range", [])
        sr = tool_input.get("sample_range", [])
        parts = []
        if il:
            parts.append(f"IL {il[0]}-{il[1]}")
        if xl:
            parts.append(f"XL {xl[0]}-{xl[1]}")
        if sr:
            parts.append(f"samples {sr[0]}-{sr[1]}")
        window = ", ".join(parts)
        return f"Extracted amplitude window ({window}) from {survey}" if survey else f"Extracted amplitude window ({window})"

    if tool_name == "compute_snr":
        sig_il = tool_input.get("signal_inline_range", [])
        noise_sr = tool_input.get("noise_sample_range", [])
        sig_desc = f"IL {sig_il[0]}-{sig_il[1]}" if sig_il else "signal window"
        noise_desc = f"samples {noise_sr[0]}-{noise_sr[1]}" if noise_sr else "auto-picked noise"
        return f"Computed SNR: {sig_desc} vs {noise_desc} on {survey}" if survey else f"Computed SNR: {sig_desc} vs {noise_desc}"

    if tool_name == "extract_trace_at_well":
        return f"Extracted seismic trace at well {well} from {survey}" if survey and well else f"Extracted seismic trace at well location"

    if tool_name in ("osdu_get_well_info",):
        return f"Retrieved well metadata and formation tops for {well}" if well else "Retrieved well metadata"

    if tool_name in ("osdu_get_well_logs",):
        curves = tool_input.get("curves", [])
        curve_str = ", ".join(curves) if curves else "all curves"
        return f"Retrieved well log curves ({curve_str}) for {well}" if well else f"Retrieved well log curves ({curve_str})"

    if tool_name in ("osdu_search_surveys",):
        name_filter = tool_input.get("name_filter", "")
        return f'Searched OSDU for surveys matching "{name_filter}"' if name_filter else "Searched OSDU for seismic surveys"

    if tool_name == "compute_coherence":
        return f"Computed trace coherence on {survey}" if survey else "Computed trace coherence"

    if tool_name == "compute_well_tie":
        return f"Performed well-seismic tie for {well} on {survey}" if well and survey else "Performed well-seismic tie"

    if tool_name in ("get_inline", "extract_inline", "extract_inline_image"):
        il_num = tool_input.get("inline_number", tool_input.get("inline", ""))
        return f"Extracted inline {il_num} from {survey}" if survey else f"Extracted inline {il_num}"

    if tool_name in ("get_crossline", "extract_crossline", "extract_crossline_image"):
        xl_num = tool_input.get("crossline_number", tool_input.get("crossline", ""))
        return f"Extracted crossline {xl_num} from {survey}" if survey else f"Extracted crossline {xl_num}"

    # Generic fallback
    return f"{tool_name}({', '.join(f'{k}={v}' for k, v in list(tool_input.items())[:3])})"


def _resolve_actor(tool_name: str, template_id: str) -> str:
    """Determine the actor for this activity."""
    if template_id in ("interpretation", "remediation"):
        return "Claude (AI Interpretation)"
    if template_id in ("validation", "confidence_score"):
        return "VERITY Rule Engine"
    if template_id == "metadata_query":
        return f"MCP:{tool_name}"
    return f"MCP:{tool_name}"


def _build_input_refs(tool_name: str, tool_input: dict) -> List[DataRef]:
    """Build structured input DataRefs from tool input arguments."""
    refs: List[DataRef] = []
    survey = tool_input.get("survey_id")
    well = tool_input.get("well_name")

    if survey:
        refs.append(DataRef(ref_type="survey", uri=str(survey), parameters={}))
    if well:
        refs.append(DataRef(ref_type="well_log", uri=str(well), parameters={}))

    # Curve-specific refs
    curves = tool_input.get("curves", [])
    if curves:
        refs[-1] = DataRef(ref_type="well_log", uri=str(well or ""), parameters={"curves": curves}) if refs else DataRef(ref_type="well_log", uri="", parameters={"curves": curves})

    return refs


def _build_output_refs(tool_name: str, template_id: str, stats: dict) -> List[DataRef]:
    """Build structured output DataRefs from extracted stats."""
    refs: List[DataRef] = []

    if template_id == "snr_computation" and "snr_db" in stats:
        refs.append(DataRef(ref_type="statistics", uri="computed:snr",
                           parameters={"snr_db": stats["snr_db"]}))
    elif template_id == "amplitude_analysis" and "contrast_ratio" in stats:
        refs.append(DataRef(ref_type="statistics", uri="computed:amplitude_contrast",
                           parameters={"contrast_ratio": stats["contrast_ratio"]}))
    elif template_id == "seismic_extraction":
        p = {}
        if "dynamic_range_db" in stats:
            p["dynamic_range_db"] = stats["dynamic_range_db"]
        if "null_trace_ratio" in stats:
            p["null_trace_ratio"] = stats["null_trace_ratio"]
        if p:
            refs.append(DataRef(ref_type="statistics", uri="computed:extraction_quality", parameters=p))
    elif template_id == "log_extraction":
        p = {}
        for k in ("null_ratio", "value_range", "sampling_interval"):
            if k in stats:
                p[k] = stats[k]
        if p:
            refs.append(DataRef(ref_type="statistics", uri="computed:log_quality", parameters=p))
    elif template_id == "well_seismic_tie":
        p = {}
        for k in ("correlation_coefficient", "time_shift_ms"):
            if k in stats:
                p[k] = stats[k]
        if p:
            refs.append(DataRef(ref_type="statistics", uri="computed:well_tie", parameters=p))

    return refs


# ---------------------------------------------------------------------------
# Stats extraction from tool results (SDD Section 11.1.2)
# ---------------------------------------------------------------------------

def _normalize_tool_result(tool_result: Any) -> dict:
    """Normalize tool result to a dict, handling MCP content block lists.

    MCP tools often return a list of content blocks (TextContent, ImageContent).
    We extract JSON from text blocks and merge them into a single dict.
    """
    if isinstance(tool_result, dict):
        return tool_result

    if isinstance(tool_result, list):
        merged: dict = {}
        for item in tool_result:
            if isinstance(item, dict) and item.get("type") == "text":
                text = item.get("text", "")
                try:
                    import json
                    parsed = json.loads(text)
                    if isinstance(parsed, dict):
                        merged.update(parsed)
                except (json.JSONDecodeError, ValueError):
                    pass
            elif hasattr(item, "text"):
                # MCP TextContent object
                try:
                    import json
                    parsed = json.loads(item.text)
                    if isinstance(parsed, dict):
                        merged.update(parsed)
                except (json.JSONDecodeError, ValueError, AttributeError):
                    pass
        if merged:
            return merged

    return {}


def _extract_stats(tool_result: Any) -> dict:
    """Extract mass-function-relevant stats from a tool result dict."""
    tool_result = _normalize_tool_result(tool_result)
    if not tool_result:
        return {}

    stats: dict = {}

    # Check nested locations for seismic stats
    for source in [
        tool_result.get("statistics", {}),
        tool_result.get("window_stats", {}),
        tool_result.get("data_summary", {}),
        tool_result.get("_seismic_cop_validation", {}),
        tool_result,
    ]:
        if not isinstance(source, dict):
            continue
        for key in (
            "dynamic_range_db", "null_trace_ratio", "snr_db",
            "coherence_drop", "trace_count",
            "continuity_ratio", "amplitude_correlation",
            "anomaly_mean", "background_mean", "background_std",
            "null_ratio", "value_range", "sampling_interval",
            "correlation_coefficient", "time_shift_ms",
            "residual_ms", "coverage",
            "num_confirming_curves", "pick_method",
            "contrast_ratio",
            # Phase 4: Advanced seismic attributes
            "spectral_bandwidth_hz", "dominant_frequency_hz",
            "rms_dynamic_range_db", "anomalous_trace_ratio",
            "phase_stability", "frequency_bandwidth_hz",
            # Additional keys from MCP tool results (for diagnostics)
            "amplitude_range", "mean_amplitude", "std_amplitude",
            "null_traces",
        ):
            if key in source and key not in stats:
                stats[key] = source[key]

    # dynamic_range_db and null_trace_ratio are computed by the MCP extraction
    # tools from the actual buffer data. The interceptor reads them directly —
    # it does NOT estimate or derive them from other stats.

    # Compute contrast_ratio if components are present
    if "contrast_ratio" not in stats:
        am = stats.get("anomaly_mean")
        bm = stats.get("background_mean")
        bs = stats.get("background_std")
        if am is not None and bm is not None and bs is not None and bs != 0:
            stats["contrast_ratio"] = abs(am - bm) / bs

    return stats


def _compute_mass_diagnostics(template_id: str, stats: dict, config: ThresholdConfig) -> dict:
    """Build human-readable diagnostics for mass function computation."""
    diag: dict = {"template": template_id, "inputs": {}, "steps": [], "result": "passthrough (no data)"}

    if template_id == "seismic_extraction":
        dr = stats.get("dynamic_range_db")
        nr = stats.get("null_trace_ratio")
        if dr is not None and nr is not None:
            cfg = config.seismic_extraction
            dr, nr = float(dr), float(nr)
            diag["inputs"] = {"dynamic_range_db": round(dr, 1), "null_trace_ratio": round(nr, 4)}
            data_quality = 1.0 - nr
            if dr >= cfg.dynamic_range_excellent_db:
                sq, label = 0.9, f"excellent (>= {cfg.dynamic_range_excellent_db} dB)"
            elif dr >= cfg.dynamic_range_good_db:
                sq, label = 0.7, f"good (>= {cfg.dynamic_range_good_db} dB)"
            elif dr >= cfg.dynamic_range_fair_db:
                sq, label = 0.5, f"fair (>= {cfg.dynamic_range_fair_db} dB)"
            else:
                sq, label = 0.3, f"poor (< {cfg.dynamic_range_fair_db} dB)"
            diag["steps"] = [
                f"data_quality = 1.0 - {nr:.4f} = {data_quality:.4f}",
                f"signal_quality = {sq} ({label})",
                f"Support = {data_quality:.4f} x {sq} x {cfg.belief_cap} = {data_quality * sq * cfg.belief_cap:.4f}",
            ]
            diag["result"] = f"Support={data_quality * sq * cfg.belief_cap:.3f}"
            if "amplitude_range" in stats:
                diag["inputs"]["amplitude_range"] = stats["amplitude_range"]

    elif template_id == "amplitude_analysis":
        cr = stats.get("contrast_ratio")
        if cr is not None:
            cfg = config.amplitude_analysis
            cr = float(cr)
            diag["inputs"] = {"contrast_ratio": round(cr, 3)}
            if cr >= cfg.sigma_strong:
                diag["result"] = f"strong anomaly (>= {cfg.sigma_strong}sigma) -> Support=0.60"
            elif cr >= cfg.sigma_notable:
                diag["result"] = f"notable anomaly (>= {cfg.sigma_notable}sigma) -> Support=0.45"
            elif cr >= cfg.sigma_marginal:
                diag["result"] = f"marginal anomaly (>= {cfg.sigma_marginal}sigma) -> Support=0.30"
            else:
                diag["result"] = f"weak anomaly (< {cfg.sigma_marginal}sigma) -> Support=0.15"

    elif template_id == "snr_computation":
        snr = stats.get("snr_db")
        if snr is not None:
            cfg = config.snr
            snr = float(snr)
            diag["inputs"] = {"snr_db": round(snr, 1)}
            if snr >= cfg.excellent_db:
                diag["result"] = f"excellent SNR (>= {cfg.excellent_db} dB) -> Support=0.70"
            elif snr >= cfg.good_db:
                diag["result"] = f"good SNR (>= {cfg.good_db} dB) -> Support=0.55"
            elif snr >= cfg.marginal_db:
                diag["result"] = f"marginal SNR (>= {cfg.marginal_db} dB) -> Support=0.35"
            else:
                diag["result"] = f"poor SNR (< {cfg.marginal_db} dB) -> Support=0.15"

    elif template_id == "coherence_check":
        cd = stats.get("coherence_drop")
        tc = stats.get("trace_count")
        if cd is not None and tc is not None:
            diag["inputs"] = {"coherence_drop": round(float(cd), 3), "trace_count": int(tc)}
            diag["result"] = f"coherence_drop={float(cd):.3f}, traces={int(tc)}"

    elif template_id == "spectral_decomposition":
        bw = stats.get("spectral_bandwidth_hz")
        df = stats.get("dominant_frequency_hz")
        if bw is not None and df is not None:
            cfg = config.spectral_decomp
            bw, df = float(bw), float(df)
            diag["inputs"] = {"spectral_bandwidth_hz": round(bw, 1), "dominant_frequency_hz": round(df, 1)}
            if bw >= cfg.bandwidth_excellent_hz:
                diag["result"] = f"excellent bandwidth (>= {cfg.bandwidth_excellent_hz} Hz) -> Support=0.60"
            elif bw >= cfg.bandwidth_good_hz:
                diag["result"] = f"good bandwidth (>= {cfg.bandwidth_good_hz} Hz) -> Support=0.45"
            elif bw >= cfg.bandwidth_fair_hz:
                diag["result"] = f"fair bandwidth (>= {cfg.bandwidth_fair_hz} Hz) -> Support=0.30"
            else:
                diag["result"] = f"poor bandwidth (< {cfg.bandwidth_fair_hz} Hz) -> Support=0.15"

    elif template_id == "rms_amplitude":
        dr = stats.get("rms_dynamic_range_db")
        ar = stats.get("anomalous_trace_ratio")
        if dr is not None and ar is not None:
            cfg = config.rms_amplitude
            diag["inputs"] = {"rms_dynamic_range_db": round(float(dr), 1), "anomalous_trace_ratio": round(float(ar), 4)}
            if float(dr) >= cfg.dynamic_range_strong_db:
                diag["result"] = f"strong dynamic range (>= {cfg.dynamic_range_strong_db} dB)"
            elif float(dr) >= cfg.dynamic_range_moderate_db:
                diag["result"] = f"moderate dynamic range (>= {cfg.dynamic_range_moderate_db} dB)"
            else:
                diag["result"] = f"weak dynamic range (< {cfg.dynamic_range_moderate_db} dB)"

    elif template_id == "instantaneous_attributes":
        ps = stats.get("phase_stability")
        fbw = stats.get("frequency_bandwidth_hz")
        if ps is not None and fbw is not None:
            cfg = config.instantaneous
            diag["inputs"] = {"phase_stability": round(float(ps), 3), "frequency_bandwidth_hz": round(float(fbw), 1)}
            if float(ps) >= cfg.phase_stability_strong:
                diag["result"] = f"high phase stability (>= {cfg.phase_stability_strong}) -> Support=0.55"
            elif float(ps) >= cfg.phase_stability_moderate:
                diag["result"] = f"moderate phase stability (>= {cfg.phase_stability_moderate}) -> Support=0.35"
            else:
                diag["result"] = f"low phase stability (< {cfg.phase_stability_moderate}) -> Support=0.15"

    elif template_id == "log_extraction":
        nr = stats.get("null_ratio")
        vr = stats.get("value_range")
        si = stats.get("sampling_interval")
        if nr is not None and vr is not None and si is not None:
            diag["inputs"] = {"null_ratio": float(nr), "value_range": float(vr), "sampling_interval": float(si)}

    elif template_id == "metadata_query":
        diag["result"] = "metadata only (no seismic evidence)"

    return diag


def _compute_mass(template_id: str, stats: dict, config: ThresholdConfig) -> MassFunction:
    """Compute mass function for a template given extracted stats."""
    try:
        if template_id == "seismic_extraction":
            dr = stats.get("dynamic_range_db")
            nr = stats.get("null_trace_ratio")
            if dr is not None and nr is not None:
                return seismic_extraction_mass(float(dr), float(nr), config)

        elif template_id == "amplitude_analysis":
            cr = stats.get("contrast_ratio")
            if cr is not None:
                return amplitude_analysis_mass(float(cr), config)

        elif template_id == "snr_computation":
            snr = stats.get("snr_db")
            if snr is not None:
                return snr_mass(float(snr), config)

        elif template_id == "coherence_check":
            cd = stats.get("coherence_drop")
            tc = stats.get("trace_count")
            if cd is not None and tc is not None:
                return coherence_mass(float(cd), int(tc), config)

        elif template_id == "spatial_analysis":
            cr = stats.get("continuity_ratio")
            ac = stats.get("amplitude_correlation")
            if cr is not None and ac is not None:
                return lateral_continuity_mass(float(cr), float(ac), config)

        elif template_id == "spectral_decomposition":
            bw = stats.get("spectral_bandwidth_hz")
            df = stats.get("dominant_frequency_hz")
            if bw is not None and df is not None:
                return spectral_decomp_mass(float(bw), float(df), config)

        elif template_id == "rms_amplitude":
            dr = stats.get("rms_dynamic_range_db")
            ar = stats.get("anomalous_trace_ratio")
            if dr is not None and ar is not None:
                return rms_amplitude_mass(float(dr), float(ar), config)

        elif template_id == "instantaneous_attributes":
            ps = stats.get("phase_stability")
            fbw = stats.get("frequency_bandwidth_hz")
            if ps is not None and fbw is not None:
                return instantaneous_attributes_mass(float(ps), float(fbw), config)

        elif template_id == "log_extraction":
            nr = stats.get("null_ratio")
            vr = stats.get("value_range")
            si = stats.get("sampling_interval")
            if nr is not None and vr is not None and si is not None:
                return log_curve_quality_mass(float(nr), float(vr), float(si), config)

        elif template_id == "well_seismic_tie":
            cc = stats.get("correlation_coefficient")
            ts = stats.get("time_shift_ms")
            if cc is not None and ts is not None:
                return well_seismic_tie_mass(float(cc), float(ts), config)

        elif template_id == "horizon_validation":
            rm = stats.get("residual_ms")
            cov = stats.get("coverage")
            if rm is not None and cov is not None:
                return horizon_consistency_mass(float(rm), float(cov), config)

        elif template_id == "formation_pick":
            nc = stats.get("num_confirming_curves")
            pm = stats.get("pick_method", "auto")
            if nc is not None:
                return formation_top_mass(int(nc), str(pm), config)

    except (ValueError, TypeError, ZeroDivisionError):
        pass

    return _PASSTHROUGH_MASS


# ---------------------------------------------------------------------------
# ChatInterceptor
# ---------------------------------------------------------------------------

# Template categories for DAG edge logic
_METADATA_TEMPLATES = {"metadata_query"}
_EXTRACTION_TEMPLATES = {"seismic_extraction", "log_extraction"}
_ATTRIBUTE_TEMPLATES = {"amplitude_analysis", "spatial_analysis", "coherence_check", "snr_computation",
                        "spectral_decomposition", "rms_amplitude", "instantaneous_attributes",
                        "well_seismic_tie", "formation_pick"}
_INTERPRETATION_TEMPLATES = {"interpretation", "validation", "remediation", "confidence_score"}


def _get_survey_id(tool_input: dict, tool_result: Any) -> Optional[str]:
    """Extract survey_id from tool input or result."""
    if isinstance(tool_input, dict):
        sid = tool_input.get("survey_id")
        if sid:
            return str(sid)
    if isinstance(tool_result, dict):
        sid = tool_result.get("survey_id")
        if sid:
            return str(sid)
    return None


class ChatInterceptor:
    """Intercepts tool calls and builds VERITY session DAGs."""

    def __init__(
        self,
        config: Optional[ThresholdConfig] = None,
        store: Optional[PersistenceStore] = None,
        sync_adapter: Optional[SyncAdapter] = None,
    ):
        self._config = config or ThresholdConfig()
        self._store = store
        self._sync_adapter = sync_adapter
        self._dags: Dict[str, ActivityDAG] = {}
        self._sync_failures: Dict[str, str] = {}  # node_id → error message
        self._tool_calls: Dict[str, List[str]] = defaultdict(list)  # session → tool names
        self._well_refs: Dict[str, List[str]] = defaultdict(list)  # session → well refs
        # DAG edge tracking: session → {survey_id → metadata_node_id}
        self._metadata_nodes: Dict[str, Dict[str, str]] = defaultdict(dict)
        # session → {survey_id → [extraction_node_ids]}
        self._extraction_nodes: Dict[str, Dict[str, List[str]]] = defaultdict(lambda: defaultdict(list))
        # session → last extraction node_id (for attribute tools that don't specify survey)
        self._last_extraction_id: Dict[str, str] = {}
        # session → all evidence node ids (extractions + attributes with real mass)
        self._evidence_nodes: Dict[str, List[str]] = defaultdict(list)
        # session → tool-node ids that became roots (parent_ids==[]) since last interpretation.
        # Consumed by validation_pipeline to wire them under the operator_query root.
        self._current_turn_new_roots: Dict[str, List[str]] = defaultdict(list)
        # session → turn counter. Incremented each time validation_pipeline
        # creates a new operator_query node, so queries can be labeled 1, 2, 3.
        self._turn_counter: Dict[str, int] = defaultdict(int)
        # session → current turn's operator_query node id. Reused across
        # remediation retries so a single user question produces exactly
        # one op_query root, even if validate() runs multiple times.
        self._current_turn_op_id: Dict[str, Optional[str]] = {}

    def on_tool_call(
        self,
        tool_name: str,
        tool_input: dict,
        tool_result: Any,
        session_id: str,
    ) -> ActivityInstance:
        """Create ActivityInstance from a tool call and add to session DAG."""
        # Resolve template
        template_id = _TOOL_TEMPLATE_MAP.get(tool_name, "metadata_query")
        template = get_template(template_id)

        # Extract stats and compute mass
        stats = _extract_stats(tool_result)
        intent = get_tool_intent(tool_name)
        if intent == "discovery":
            # Discovery tools record lineage but produce zero belief.
            # Viewing data is not evidence — only analysis tools generate belief.
            mass = _PASSTHROUGH_MASS
            diagnostics = {"intent": "discovery", "mass_override": "passthrough"}
        else:
            mass = _compute_mass(template_id, stats, self._config)
            diagnostics = _compute_mass_diagnostics(template_id, stats, self._config)

        # Determine parent IDs based on data dependencies
        survey_id = _get_survey_id(tool_input, tool_result)
        parent_ids = self._resolve_parents(
            session_id, template_id, survey_id, mass,
        )

        # Build ActivityInstance
        node_id = str(uuid.uuid4())

        # Provenance: what, who, inputs/outputs
        description = _build_description(tool_name, tool_input, tool_result)
        actor = _resolve_actor(tool_name, template_id)
        input_refs = _build_input_refs(tool_name, tool_input)
        output_refs = _build_output_refs(tool_name, template_id, stats)

        ai = ActivityInstance(
            id=node_id,
            template_id=template_id,
            name=f"{template.name} ({tool_name})",
            compute_tier=template.compute_tier,
            parent_ids=parent_ids,
            input_refs=input_refs,
            output_refs=output_refs,
            parameters={
                "tool_name": tool_name,
                "tool_input": tool_input,
                "description": description,
                "actor": actor,
                "_diagnostics": diagnostics,
                "_extracted_stats": {k: v for k, v in stats.items()
                                     if k in ("dynamic_range_db", "null_trace_ratio", "snr_db",
                                              "coherence_drop", "trace_count", "contrast_ratio",
                                              "amplitude_range", "null_traces",
                                              "spectral_bandwidth_hz", "dominant_frequency_hz",
                                              "rms_dynamic_range_db", "anomalous_trace_ratio",
                                              "phase_stability", "frequency_bandwidth_hz",
                                              "null_ratio", "value_range", "sampling_interval",
                                              "correlation_coefficient", "time_shift_ms",
                                              "num_confirming_curves", "pick_method")},
            },
            validation=_EMPTY_VALIDATION,
            mass=mass,
            timestamp_start=datetime.now(UTC),
            session_id=session_id,
            evidence_group=template.evidence_group,
            status="completed",
        )

        # Add to DAG
        dag = self._ensure_dag(session_id)
        dag.add_node(ai)
        for pid in parent_ids:
            dag.add_edge(pid, node_id)

        # Track node for future edge resolution
        self._track_node(session_id, node_id, template_id, survey_id, mass)

        # Track root tool nodes for this turn — validation_pipeline will
        # wire them under the operator_query root at interpretation time.
        if not parent_ids:
            self._current_turn_new_roots[session_id].append(node_id)

        # Persist to store (write-through)
        if self._store is not None:
            self._store.save_node(ai)
            for pid in parent_ids:
                self._store.save_edge(pid, node_id, session_id)

        # Sync to external platform (fire-and-forget to avoid blocking chat loop)
        if self._sync_adapter is not None:
            self._fire_and_forget_sync(ai)

        # Track tool calls and well refs
        self._tool_calls[session_id].append(tool_name)
        if tool_name in _WELL_TOOLS:
            well_id = tool_input.get("well_id", tool_name)
            self._well_refs[session_id].append(well_id)

        # RC5: When osdu_get_well_info returns formation tops, create a
        # secondary formation_pick node. The picks exist in OSDU but
        # haven't been cross-referenced with log curves in this session,
        # so num_confirming_curves=0 (honest minimal belief).
        if tool_name == "osdu_get_well_info":
            normalized = _normalize_tool_result(tool_result)
            tops = normalized.get("formation_tops", []) if isinstance(normalized, dict) else []
            if tops and len(tops) > 0:
                self._create_formation_pick_node(
                    session_id, node_id, survey_id, len(tops),
                )

        return ai

    def _create_formation_pick_node(
        self,
        session_id: str,
        parent_id: str,
        survey_id: Optional[str],
        num_tops: int,
    ) -> None:
        """Create a formation_pick node from osdu_get_well_info formation tops."""
        from verity.core.mass_functions import formation_top_mass

        pick_template = get_template("formation_pick")
        # Passthrough: picks retrieved from OSDU are discovery, not analysis.
        # They become evidence only when confirm_formation_tops runs
        # multi-curve gradient analysis against actual log curves.
        mass = _PASSTHROUGH_MASS

        fp_id = str(uuid.uuid4())
        fp_node = ActivityInstance(
            id=fp_id,
            template_id="formation_pick",
            name=f"Formation Top Identification (osdu_get_well_info, {num_tops} tops)",
            compute_tier=pick_template.compute_tier,
            parent_ids=[parent_id],
            input_refs=[],
            output_refs=[DataRef(ref_type="formation_top", uri="osdu:marker_set",
                                parameters={"num_tops": num_tops})],
            parameters={
                "tool_name": "osdu_get_well_info",
                "description": f"Identified {num_tops} formation tops from OSDU well marker set (not yet confirmed against log curves)",
                "actor": "MCP:osdu_get_well_info",
                "num_tops": num_tops,
                "_diagnostics": {
                    "template": "formation_pick",
                    "inputs": {
                        "num_tops_from_osdu": num_tops,
                    },
                    "steps": [
                        f"{num_tops} formation tops retrieved from OSDU marker set",
                        "Discovery only — passthrough mass (no belief contribution)",
                        "Run confirm_formation_tops to validate picks against log curves",
                    ],
                    "result": "Passthrough (discovery)",
                },
            },
            validation=_EMPTY_VALIDATION,
            mass=mass,
            timestamp_start=datetime.now(UTC),
            session_id=session_id,
            evidence_group=pick_template.evidence_group,
            status="completed",
        )

        dag = self._ensure_dag(session_id)
        dag.add_node(fp_node)
        dag.add_edge(parent_id, fp_id)
        self._track_node(session_id, fp_id, "formation_pick", survey_id, mass)

        if self._store is not None:
            self._store.save_node(fp_node)
            self._store.save_edge(parent_id, fp_id, session_id)

        if self._sync_adapter is not None:
            self._fire_and_forget_sync(fp_node)

    def get_dag(self, session_id: str) -> ActivityDAG:
        """Return the current DAG for a session (creates empty if missing)."""
        return self._ensure_dag(session_id)

    def get_evidence_node_ids(self, session_id: str) -> List[str]:
        """Return IDs of all evidence nodes (extractions + attributes with mass) in a session."""
        return list(self._evidence_nodes.get(session_id, []))

    def consume_current_turn_new_roots(self, session_id: str) -> List[str]:
        """Return and clear the list of tool-node roots created during the current turn.

        Called by validation_pipeline once per turn. Any tool node recorded here
        had no parent at creation time (metadata_query at root, or an orphan
        fallback), and should be wired as a child of the operator_query node
        so every lineage chain traces back to the operator's question.
        """
        ids = list(self._current_turn_new_roots.get(session_id, []))
        self._current_turn_new_roots[session_id] = []
        return ids

    def next_turn_number(self, session_id: str) -> int:
        """Increment and return the turn number for this session.

        Used by validation_pipeline to label operator_query nodes "Query 1",
        "Query 2", etc. so the visual order of turns in the DAG is obvious.
        """
        self._turn_counter[session_id] += 1
        return self._turn_counter[session_id]

    def set_current_turn_op_id(self, session_id: str, op_id: str) -> None:
        """Record the op_query node id for the current user turn.

        Used so that remediation retries (which call validate() again for the
        same user question) reuse the same op_query root instead of creating
        a new one per retry.
        """
        self._current_turn_op_id[session_id] = op_id

    def get_current_turn_op_id(self, session_id: str) -> Optional[str]:
        """Return the op_query node id for the current turn, or None."""
        return self._current_turn_op_id.get(session_id)

    def reset_session(self, session_id: str) -> None:
        """Clear all state for a session, starting a fresh DAG."""
        self._dags.pop(session_id, None)
        self._tool_calls.pop(session_id, None)
        self._well_refs.pop(session_id, None)
        self._metadata_nodes.pop(session_id, None)
        self._extraction_nodes.pop(session_id, None)
        self._last_extraction_id.pop(session_id, None)
        self._evidence_nodes.pop(session_id, None)
        self._current_turn_new_roots.pop(session_id, None)
        self._turn_counter.pop(session_id, None)
        self._current_turn_op_id.pop(session_id, None)

        # Reset OSDU ID mapping on the sync adapter
        if self._sync_adapter is not None and hasattr(self._sync_adapter, '_verity_to_osdu_ids'):
            self._sync_adapter._verity_to_osdu_ids.clear()

    def clear_all_sessions(self) -> None:
        """Clear all session DAGs and associated state."""
        self._dags.clear()
        self._tool_calls.clear()
        self._well_refs.clear()
        self._metadata_nodes.clear()
        self._extraction_nodes.clear()
        self._last_extraction_id.clear()
        self._evidence_nodes.clear()

    def get_session_context(self, session_id: str) -> dict:
        """Return context dict for rule engine evaluation."""
        return {
            "tool_calls_made": list(self._tool_calls.get(session_id, [])),
            "well_data_refs": list(self._well_refs.get(session_id, [])),
            "source_count": len(self._tool_calls.get(session_id, [])),
            "units_present": None,
            "crs_specified": False,
            "polarity_specified": False,
        }

    # -------------------------------------------------------------------
    # Data-dependency edge resolution
    # -------------------------------------------------------------------

    def _resolve_parents(
        self,
        session_id: str,
        template_id: str,
        survey_id: Optional[str],
        mass: MassFunction,
    ) -> List[str]:
        """Determine parent node IDs based on data dependencies.

        Rules:
        - Metadata queries: root nodes (no parents), unless a prior metadata
          node exists for the same survey (chain metadata lookups).
        - Extractions: child of the metadata node for the same survey.
          Multiple extractions from the same survey are siblings, not a chain.
        - Attribute computations: child of the most recent extraction for
          the same survey (or last extraction if no survey context).
        - Interpretation/validation/confidence: child of ALL evidence nodes
          (extractions + attributes with real mass) — multi-parent merge.
        """
        if template_id in _METADATA_TEMPLATES:
            # Chain metadata for the same survey, otherwise root
            if survey_id and survey_id in self._metadata_nodes.get(session_id, {}):
                return [self._metadata_nodes[session_id][survey_id]]
            return []

        if template_id in _EXTRACTION_TEMPLATES:
            # Child of the metadata node for this survey
            if survey_id and survey_id in self._metadata_nodes.get(session_id, {}):
                return [self._metadata_nodes[session_id][survey_id]]
            # Fallback: child of any metadata node in the session
            meta_nodes = self._metadata_nodes.get(session_id, {})
            if meta_nodes:
                # Use the most recently added metadata node
                return [list(meta_nodes.values())[-1]]
            return []

        if template_id in _ATTRIBUTE_TEMPLATES:
            # Child of the most recent extraction for this survey
            if survey_id and survey_id in self._extraction_nodes.get(session_id, {}):
                ext_ids = self._extraction_nodes[session_id][survey_id]
                if ext_ids:
                    return [ext_ids[-1]]
            # Fallback: last extraction in the session
            last_ext = self._last_extraction_id.get(session_id)
            if last_ext:
                return [last_ext]
            return []

        if template_id in _INTERPRETATION_TEMPLATES:
            # Multi-parent: all evidence nodes (extractions + attributes with mass)
            evidence = self._evidence_nodes.get(session_id, [])
            if evidence:
                return list(evidence)
            return []

        # Unknown template: no parents (root)
        return []

    def _track_node(
        self,
        session_id: str,
        node_id: str,
        template_id: str,
        survey_id: Optional[str],
        mass: MassFunction,
    ) -> None:
        """Track a node for future edge resolution."""
        has_evidence = mass.m_h > 0.0  # contributed real evidence

        if template_id in _METADATA_TEMPLATES:
            key = survey_id or "_default"
            self._metadata_nodes[session_id][key] = node_id

        elif template_id in _EXTRACTION_TEMPLATES:
            key = survey_id or "_default"
            self._extraction_nodes[session_id][key].append(node_id)
            self._last_extraction_id[session_id] = node_id
            if has_evidence:
                self._evidence_nodes[session_id].append(node_id)

        elif template_id in _ATTRIBUTE_TEMPLATES:
            if has_evidence:
                self._evidence_nodes[session_id].append(node_id)

        # Interpretation/validation/confidence nodes are leaves — not tracked as parents

    # -------------------------------------------------------------------

    def _fire_and_forget_sync(self, activity: ActivityInstance) -> None:
        """Sync to external platform without blocking the chat loop.

        If a running event loop exists (FastAPI), schedules the async sync
        as a task on that loop. Otherwise falls back to a background thread.
        Errors are logged and recorded in _sync_failures, never raised.
        """
        import asyncio
        import logging

        _logger = logging.getLogger("chat-interceptor")

        # Try to schedule on the existing event loop (preferred — avoids
        # httpx AsyncClient thread-safety issues)
        try:
            loop = asyncio.get_running_loop()
            if loop.is_running() and hasattr(self._sync_adapter, '_async_sync_node'):
                async def _async_do_sync():
                    try:
                        await self._sync_adapter._async_sync_node(activity)
                    except Exception as e:
                        self._sync_failures[activity.id] = str(e)
                        _logger.warning(
                            f"OSDU sync failed for {activity.id} (non-blocking): {e}"
                        )
                loop.create_task(_async_do_sync())
                return
        except RuntimeError:
            pass

        # Fallback: background thread (no running event loop)
        import threading

        def _do_sync():
            try:
                self._sync_adapter.sync_node(activity)
            except Exception as e:
                self._sync_failures[activity.id] = str(e)
                _logger.warning(
                    f"OSDU sync failed for {activity.id} (non-blocking): {e}"
                )

        threading.Thread(target=_do_sync, daemon=True).start()

    def get_sync_failure(self, node_id: str) -> Optional[str]:
        """Return sync error message for a node, or None if no failure."""
        return self._sync_failures.get(node_id)

    def _ensure_dag(self, session_id: str) -> ActivityDAG:
        if session_id not in self._dags:
            self._dags[session_id] = ActivityDAG()
        return self._dags[session_id]
