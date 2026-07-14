"""Compute actual VERITY values for demo scenarios.

Run this to get real numbers from the current pipeline implementation.
These numbers become the regression test baselines.

Usage: python3 -m verity.tests.compute_demo_baselines
"""

from verity.integration.chat_interceptor import ChatInterceptor
from verity.integration.validation_pipeline import ValidationPipeline


def scenario_1_progressive_confidence():
    """Scenario 1: Progressive Confidence Building (4 turns)."""
    print("\n" + "=" * 70)
    print("SCENARIO 1: Progressive Confidence Building")
    print("=" * 70)

    ci = ChatInterceptor()
    pipeline = ValidationPipeline()
    session = "demo-s1"

    # Turn 1: Well info (metadata + formation tops)
    ci.on_tool_call(
        "osdu_get_well_info",
        {"well_name": "15/9-F-11 B"},
        {
            "well": {"id": "well-1", "name": "15/9-F-11 B"},
            "formation_tops": [
                {"MarkerName": "Hugin VOLVE Top", "MarkerMeasuredDepth": 3467.47},
                {"MarkerName": "Draupne Fm.", "MarkerMeasuredDepth": 3350.98},
            ],
        },
        session,
    )
    r1 = pipeline.validate(
        "Well 15/9-F-11 B is located in the Volve field with Hugin formation at 3467m.",
        ci, session,
    )
    print(f"\nTurn 1 (well info + formation tops):")
    print(f"  Belief:      {r1.belief:.4f} ({r1.belief:.1%})")
    print(f"  Plausibility:{r1.plausibility:.4f}")
    print(f"  Conflict K:  {r1.conflict_k:.4f}")
    print(f"  Ignorance:   {r1.ignorance:.4f}")
    print(f"  Nodes:       {r1.dag_node_count}")

    # Turn 2: Seismic trace extraction (with quality stats)
    ci.on_tool_call(
        "osdu_search_surveys",
        {"name_filter": "Volve"},
        {"surveys": [{"name": "VolveCompressedWithCRS"}]},
        session,
    )
    ci.on_tool_call(
        "extract_trace_at_well",
        {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "well_name": "15/9-F-11 B"},
        {
            "survey_id": "sd://opendes/converter/VolveCompressedWithCRS",
            "well_name": "15/9-F-11 B",
            "well_position": {"inline": 10151, "crossline": 2276, "inside_survey": True},
            "trace": {"sample_count": 1126, "sample_start": 0, "sample_end": 4500, "sample_interval": 4},
            "statistics": {
                "dynamic_range_db": 12.69,
                "null_trace_ratio": 0.0,
                "amplitude_range": [-0.063, 0.068],
                "mean_amplitude": -0.0002,
                "std_amplitude": 0.018,
            },
        },
        session,
    )
    r2 = pipeline.validate(
        "Seismic trace extracted at well location. Dynamic range 12.7 dB.",
        ci, session,
    )
    print(f"\nTurn 2 (seismic trace extraction):")
    print(f"  Belief:      {r2.belief:.4f} ({r2.belief:.1%})")
    print(f"  Plausibility:{r2.plausibility:.4f}")
    print(f"  Conflict K:  {r2.conflict_k:.4f}")
    print(f"  Ignorance:   {r2.ignorance:.4f}")
    print(f"  Nodes:       {r2.dag_node_count}")

    # Turn 3: Quantitative seismic analysis (extract_window + compute_snr)
    ci.on_tool_call(
        "extract_window",
        {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS",
         "inline_range": [10145, 10155], "crossline_range": [2270, 2280],
         "sample_range": [625, 675]},
        {
            "contrast_ratio": 0.007,
            "window_stats": {"mean": -0.000193, "std": 0.0184, "rms": 0.0184,
                           "min": -0.0572, "max": 0.0513, "sample_count": 5000},
            "background_stats": {"mean": -0.000026, "std": 0.0243, "rms": 0.0243},
            "comparison": {"z_score": -0.007, "std_ratio": 0.756, "percentile_rank": 45.4},
            "data_quality": {"window": {"clean_ratio": 1.0}},
        },
        session,
    )
    ci.on_tool_call(
        "compute_snr",
        {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS",
         "signal_inline_range": [10145, 10155], "signal_crossline_range": [2270, 2280],
         "signal_sample_range": [625, 675], "noise_sample_range": [25, 75]},
        {
            "snr_db": 17.9,
            "signal_rms": 0.0186,
            "noise_rms": 0.00236,
        },
        session,
    )
    r3 = pipeline.validate(
        "SNR of 17.9 dB indicates good data quality. Window analysis shows moderate amplitude.",
        ci, session,
    )
    print(f"\nTurn 3 (extract_window + compute_snr):")
    print(f"  Belief:      {r3.belief:.4f} ({r3.belief:.1%})")
    print(f"  Plausibility:{r3.plausibility:.4f}")
    print(f"  Conflict K:  {r3.conflict_k:.4f}")
    print(f"  Ignorance:   {r3.ignorance:.4f}")
    print(f"  Nodes:       {r3.dag_node_count}")

    # Turn 4: Well logs from F-11 T2 (has DT sonic) + well-seismic tie
    ci.on_tool_call(
        "osdu_get_well_logs",
        {"well_name": "15/9-F-11 T2", "curves": ["DT", "RHOB"]},
        {
            "well_name": "15/9-F-11 T2",
            "curves": {"DEPTH": list(range(2576, 3876)), "DT": [95.0] * 1300,
                       "RHOB": [2.35] * 1300},
            "row_count": 1300,
            "null_ratio": 0.014,
            "value_range": 98.5,
            "sampling_interval": 0.1,
        },
        session,
    )
    ci.on_tool_call(
        "compute_well_tie",
        {"well_name": "15/9-F-11 T2", "survey_id": "sd://opendes/converter/VolveCompressedWithCRS"},
        {"correlation_coefficient": 0.65, "time_shift_ms": 4.0},
        session,
    )
    r4 = pipeline.validate(
        "F-11 T2 has DT and RHOB logs. Well-tie correlation 0.65 with 4ms shift.",
        ci, session,
    )
    print(f"\nTurn 4 (well logs DT, RHOB + well tie):")
    print(f"  Belief:      {r4.belief:.4f} ({r4.belief:.1%})")
    print(f"  Plausibility:{r4.plausibility:.4f}")
    print(f"  Conflict K:  {r4.conflict_k:.4f}")
    print(f"  Ignorance:   {r4.ignorance:.4f}")
    print(f"  Nodes:       {r4.dag_node_count}")

    # Turn 5: Formation top confirmation (analysis — confirm_formation_tops)
    ci.on_tool_call(
        "confirm_formation_tops",
        {"well_name": "15/9-F-11 B", "curve_names": ["GR", "RHOB", "DT"]},
        {
            "well_name": "15/9-F-11 B",
            "num_confirming_curves": 3,
            "pick_method": "manual",
            "formation_tops": [
                {"name": "Hugin Fm. VOLVE Top", "md": 3467.47,
                 "num_confirming_curves": 3, "confirming_curves": ["GR", "RHOB", "DT"]},
            ],
            "curves_checked": ["GR", "RHOB", "DT"],
        },
        session,
    )
    r5 = pipeline.validate(
        "Formation tops confirmed: 3 of 3 curves show character changes at Hugin pick.",
        ci, session,
    )
    print(f"\nTurn 5 (formation top confirmation):")
    print(f"  Belief:      {r5.belief:.4f} ({r5.belief:.1%})")
    print(f"  Plausibility:{r5.plausibility:.4f}")
    print(f"  Conflict K:  {r5.conflict_k:.4f}")
    print(f"  Ignorance:   {r5.ignorance:.4f}")
    print(f"  Nodes:       {r5.dag_node_count}")

    # Structural assertions
    print(f"\n--- Structural Properties ---")
    print(f"  Monotonic: T1→T2={r2.belief >= r1.belief}, T2→T3={r3.belief > r2.belief}, T3→T4={r4.belief > r3.belief}, T4→T5={r5.belief > r4.belief}")
    print(f"  All monotonic (from T3): {r3.belief < r4.belief < r5.belief}")
    print(f"  Progression: {r1.belief:.1%} → {r2.belief:.1%} → {r3.belief:.1%} → {r4.belief:.1%} → {r5.belief:.1%}")

    return r1, r2, r3, r4, r5


def scenario_2_conflict_detection():
    """Scenario 2: Conflicting Evidence."""
    print("\n" + "=" * 70)
    print("SCENARIO 2: Conflict Detection")
    print("=" * 70)

    ci = ChatInterceptor()
    pipeline = ValidationPipeline()
    session = "demo-s2"

    # Strong seismic evidence
    ci.on_tool_call(
        "get_inline", {"survey_id": "s1"},
        {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
        session,
    )
    ci.on_tool_call(
        "compute_snr", {"survey_id": "s1"},
        {"snr_db": 22.0},
        session,
    )

    # Poor well tie (conflicting)
    ci.on_tool_call(
        "compute_well_tie", {"survey_id": "s1"},
        {"correlation_coefficient": 0.15, "time_shift_ms": 25.0},
        session,
    )

    r = pipeline.validate(
        "The seismic data quality is good but the well tie shows poor correlation.",
        ci, session,
    )
    print(f"\n  Belief:      {r.belief:.4f} ({r.belief:.1%})")
    print(f"  Conflict K:  {r.conflict_k:.4f}")
    print(f"  Ignorance:   {r.ignorance:.4f}")
    print(f"  Plausibility:{r.plausibility:.4f}")

    return r


def scenario_3_anti_hallucination():
    """Scenario 3: Anti-Hallucination Catch."""
    print("\n" + "=" * 70)
    print("SCENARIO 3: Anti-Hallucination (no compute tools)")
    print("=" * 70)

    ci = ChatInterceptor()
    pipeline = ValidationPipeline()
    session = "demo-s3"

    # Only extraction (image), no compute tools
    ci.on_tool_call(
        "extract_inline_image", {"survey_id": "s1", "inline": 10177},
        {"statistics": {"dynamic_range_db": 35, "null_trace_ratio": 0.0}},
        session,
    )

    # Response makes amplitude claims without compute tools
    r = pipeline.validate(
        "There is a high amplitude anomaly in the section with strong bright spot character.",
        ci, session,
    )
    print(f"\n  Belief:      {r.belief:.4f} ({r.belief:.1%})")
    print(f"  Should block:{r.should_block}")
    print(f"  Tier:        {r.validation_result.overall_tier}")

    return r


def scenario_5_ignorance_gap():
    """Scenario 5: Ignorance Gap (sparse evidence)."""
    print("\n" + "=" * 70)
    print("SCENARIO 5: Ignorance Gap")
    print("=" * 70)

    ci = ChatInterceptor()
    pipeline = ValidationPipeline()
    session = "demo-s5"

    # Only metadata — no real evidence
    ci.on_tool_call(
        "osdu_search_surveys", {},
        {"surveys": [{"name": "Volve"}]},
        session,
    )

    r = pipeline.validate(
        "Survey found. The data suggests possible features.",
        ci, session,
    )
    print(f"\n  Belief:      {r.belief:.4f} ({r.belief:.1%})")
    print(f"  Ignorance:   {r.ignorance:.4f} ({r.ignorance:.1%})")

    return r


def scenario_6_correlated_discounting():
    """Scenario 6: Correlated Source Discounting."""
    print("\n" + "=" * 70)
    print("SCENARIO 6: Correlated Source Discounting")
    print("=" * 70)

    ci = ChatInterceptor()
    pipeline = ValidationPipeline()

    # Session A: 3 seismic attributes (same group, heavy discount)
    session_a = "demo-s6a"
    ci.on_tool_call("get_inline", {"survey_id": "s1"},
                    {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
                    session_a)
    ci.on_tool_call("compute_snr", {"survey_id": "s1"},
                    {"snr_db": 22.0}, session_a)
    ci.on_tool_call("compute_coherence", {"survey_id": "s1"},
                    {"coherence_drop": 0.45, "trace_count": 8}, session_a)
    ra = pipeline.validate("Good seismic data quality.", ci, session_a)

    # Session B: 1 seismic + 1 well log (cross-group, high discount = more benefit)
    session_b = "demo-s6b"
    ci.on_tool_call("compute_snr", {"survey_id": "s1"},
                    {"snr_db": 22.0}, session_b)
    ci.on_tool_call("compute_well_tie", {},
                    {"correlation_coefficient": 0.65, "time_shift_ms": 4.0},
                    session_b)
    rb = pipeline.validate("Good seismic and well data.", ci, session_b)

    print(f"\n  Session A (3 seismic, same group):")
    print(f"    Belief: {ra.belief:.4f} ({ra.belief:.1%})")
    print(f"  Session B (1 seismic + 1 well, cross-group):")
    print(f"    Belief: {rb.belief:.4f} ({rb.belief:.1%})")
    print(f"  Cross-group > same-group: {rb.belief > ra.belief}")

    return ra, rb


if __name__ == "__main__":
    print("Computing VERITY Demo Scenario Baselines")
    print("=" * 70)

    r1_turns = scenario_1_progressive_confidence()
    r2 = scenario_2_conflict_detection()
    r3 = scenario_3_anti_hallucination()
    r5 = scenario_5_ignorance_gap()
    r6a, r6b = scenario_6_correlated_discounting()

    print("\n" + "=" * 70)
    print("BASELINE SUMMARY FOR REGRESSION TESTS")
    print("=" * 70)

    r1, r2_t, r3_t, r4, r5t = r1_turns
    print(f"""
Scenario 1 Progressive Confidence:
  Turn 1: belief={r1.belief:.4f}, K={r1.conflict_k:.4f}, ignorance={r1.ignorance:.4f}
  Turn 2: belief={r2_t.belief:.4f}, K={r2_t.conflict_k:.4f}, ignorance={r2_t.ignorance:.4f}
  Turn 3: belief={r3_t.belief:.4f}, K={r3_t.conflict_k:.4f}, ignorance={r3_t.ignorance:.4f}
  Turn 4: belief={r4.belief:.4f}, K={r4.conflict_k:.4f}, ignorance={r4.ignorance:.4f}
  Turn 5: belief={r5t.belief:.4f}, K={r5t.conflict_k:.4f}, ignorance={r5t.ignorance:.4f}
  Monotonic (T3+): {r3_t.belief < r4.belief < r5t.belief}

Scenario 2 Conflict Detection:
  belief={r2.belief:.4f}, K={r2.conflict_k:.4f}

Scenario 3 Anti-Hallucination:
  should_block={r3.should_block}, tier={r3.validation_result.overall_tier}

Scenario 5 Ignorance Gap:
  belief={r5.belief:.4f}, ignorance={r5.ignorance:.4f}

Scenario 6 Correlated Discounting:
  same_group={r6a.belief:.4f}, cross_group={r6b.belief:.4f}
  cross > same: {r6b.belief > r6a.belief}
""")
