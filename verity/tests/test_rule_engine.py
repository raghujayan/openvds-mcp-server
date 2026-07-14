"""Tests for VERITY rule engine.

TDD RED phase — tests define the contract for rule_engine.py.
MVP rules: VR-C01 through VR-C04 (CRITICAL), VR-W01 through VR-W05 (WARNING).
Reference: SDD Section 4.
"""

import pytest


class TestCriticalRules:
    """CRITICAL rules block output and trigger remediation."""

    def test_vr_c01_numerical_value_without_provenance(self):
        """VR-C01: Numerical seismic value cited without tool call provenance."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The amplitude at this location is 0.53, indicating a bright spot.",
            context={"tool_calls_made": []},
        )
        assert result.overall_tier == "CRITICAL"
        failed = [r for r in result.rules_evaluated if not r.passed]
        assert any(r.rule_id == "VR-C01" for r in failed)

    def test_vr_c01_passes_with_tool_provenance(self):
        """VR-C01: Value with tool call reference → PASS."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The amplitude at this location is 0.53, indicating a bright spot.",
            context={"tool_calls_made": ["extract_inline", "extract_window"]},
        )
        c01 = [r for r in result.rules_evaluated if r.rule_id == "VR-C01"]
        assert len(c01) == 1
        assert c01[0].passed

    def test_vr_c01_no_numerical_value_passes(self):
        """VR-C01: Text without numerical seismic values → PASS (rule doesn't trigger)."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The survey covers a large area with good data quality.",
            context={"tool_calls_made": []},
        )
        c01 = [r for r in result.rules_evaluated if r.rule_id == "VR-C01"]
        assert len(c01) == 1
        assert c01[0].passed

    def test_vr_c02_formation_name_without_well_data(self):
        """VR-C02: Formation name cited without well data reference."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="This reflector corresponds to the top of the Brent Formation.",
            context={"tool_calls_made": [], "well_data_refs": []},
        )
        assert result.overall_tier == "CRITICAL"
        failed = [r for r in result.rules_evaluated if not r.passed]
        assert any(r.rule_id == "VR-C02" for r in failed)

    def test_vr_c02_passes_with_well_data(self):
        """VR-C02: Formation name with well data reference → PASS."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="This reflector corresponds to the top of the Brent Formation.",
            context={"tool_calls_made": ["get_formation_tops"],
                     "well_data_refs": ["well-A-GR"]},
        )
        c02 = [r for r in result.rules_evaluated if r.rule_id == "VR-C02"]
        assert c02[0].passed

    def test_vr_c03_qualitative_amplitude_without_comparison(self):
        """VR-C03: 'high amplitude' without quantitative comparison."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="There is a zone of high amplitude in this region that may indicate hydrocarbons.",
            context={"tool_calls_made": []},
        )
        failed = [r for r in result.rules_evaluated if not r.passed]
        assert any(r.rule_id == "VR-C03" for r in failed)

    def test_vr_c03_passes_with_quantitative(self):
        """VR-C03: Amplitude described with sigma comparison → PASS."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The anomaly amplitude is 2.3 sigma above the background mean.",
            context={"tool_calls_made": ["extract_window"]},
        )
        c03 = [r for r in result.rules_evaluated if r.rule_id == "VR-C03"]
        assert c03[0].passed

    def test_vr_c03_low_amplitude_also_triggers(self):
        """VR-C03: 'low amplitude' without comparison is also a violation."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="This area shows low amplitude response suggesting poor reservoir.",
            context={"tool_calls_made": []},
        )
        failed = [r for r in result.rules_evaluated if not r.passed]
        assert any(r.rule_id == "VR-C03" for r in failed)

    def test_vr_c03_fails_with_trace_extraction_only(self):
        """VR-C03: extract_trace_at_well is raw extraction, NOT quantitative computation.

        Claude said 'strong amplitude reflections' after only calling extract_trace_at_well.
        This MUST fail — raw trace data is not a quantitative amplitude comparison.
        """
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The Hugin interval shows moderate to strong amplitude reflections on the seismic trace.",
            context={"tool_calls_made": ["extract_trace_at_well"]},
        )
        c03 = [r for r in result.rules_evaluated if r.rule_id == "VR-C03"]
        assert len(c03) == 1
        assert not c03[0].passed, (
            "VR-C03 should FAIL when only extract_trace_at_well was called — "
            "raw trace extraction is not quantitative amplitude analysis"
        )

    def test_vr_c03_catches_plural_amplitudes(self):
        """VR-C03: 'bright amplitudes' (plural) must also be caught."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The bright amplitudes in this zone are consistent with sand-rich reservoir.",
            context={"tool_calls_made": ["extract_trace_at_well"]},
        )
        c03 = [r for r in result.rules_evaluated if r.rule_id == "VR-C03"]
        assert len(c03) == 1
        assert not c03[0].passed, "VR-C03 must catch plural 'amplitudes' too"

    def test_vr_c03_passes_with_extract_window(self):
        """VR-C03: extract_window computes z-scores + background comparison → should pass."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The Hugin interval shows strong amplitude response.",
            context={"tool_calls_made": ["extract_window"]},
        )
        c03 = [r for r in result.rules_evaluated if r.rule_id == "VR-C03"]
        assert c03[0].passed

    def test_vr_c03_passes_with_compute_rms_amplitude(self):
        """VR-C03: compute_rms_amplitude IS quantitative → should pass."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The Hugin interval shows strong amplitude response.",
            context={"tool_calls_made": ["compute_rms_amplitude"]},
        )
        c03 = [r for r in result.rules_evaluated if r.rule_id == "VR-C03"]
        assert c03[0].passed

    def test_vr_c04_snr_claim_without_computation(self):
        """VR-C04: SNR or quality claim without computation."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The data has good signal-to-noise ratio in this area.",
            context={"tool_calls_made": []},
        )
        failed = [r for r in result.rules_evaluated if not r.passed]
        assert any(r.rule_id == "VR-C04" for r in failed)

    def test_vr_c04_passes_with_snr_computation(self):
        """VR-C04: SNR claim backed by computation → PASS."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The computed SNR is 22 dB, indicating excellent data quality.",
            context={"tool_calls_made": ["compute_snr"]},
        )
        c04 = [r for r in result.rules_evaluated if r.rule_id == "VR-C04"]
        assert c04[0].passed

    def test_vr_c04_quality_without_computation(self):
        """VR-C04: 'poor quality' or 'excellent quality' without computation."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The seismic data quality is excellent for structural interpretation.",
            context={"tool_calls_made": []},
        )
        failed = [r for r in result.rules_evaluated if not r.passed]
        assert any(r.rule_id == "VR-C04" for r in failed)


class TestWarningRules:
    """WARNING rules flag but don't block."""

    def test_vr_w01_inference_without_hedging(self):
        """VR-W01: Geological inference without hedging language."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="This is a fault plane cutting through the reservoir.",
            context={"tool_calls_made": ["extract_inline"]},
        )
        w01 = [r for r in result.rules_evaluated if r.rule_id == "VR-W01"]
        assert len(w01) == 1
        assert not w01[0].passed

    def test_vr_w01_passes_with_hedging(self):
        """VR-W01: Hedged statement → PASS."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="This likely represents a fault plane, possibly cutting through the reservoir.",
            context={"tool_calls_made": ["extract_inline"]},
        )
        w01 = [r for r in result.rules_evaluated if r.rule_id == "VR-W01"]
        assert w01[0].passed

    def test_vr_w02_value_without_units(self):
        """VR-W02: Depth/time value without unit specification."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The event occurs at 2500 in the middle of the survey.",
            context={"tool_calls_made": ["extract_inline"], "units_present": False},
        )
        w02 = [r for r in result.rules_evaluated if r.rule_id == "VR-W02"]
        assert not w02[0].passed

    def test_vr_w02_passes_with_units(self):
        """VR-W02: Value with units → PASS."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The event occurs at 2500 ms TWT in the middle of the survey.",
            context={"tool_calls_made": ["extract_inline"], "units_present": True},
        )
        w02 = [r for r in result.rules_evaluated if r.rule_id == "VR-W02"]
        assert w02[0].passed

    def test_vr_w03_coordinates_without_crs(self):
        """VR-W03: Coordinates referenced without CRS context."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The well is located at coordinates 456000, 6234000.",
            context={"tool_calls_made": [], "crs_specified": False},
        )
        w03 = [r for r in result.rules_evaluated if r.rule_id == "VR-W03"]
        assert not w03[0].passed

    def test_vr_w03_passes_with_crs(self):
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="The well is located at 456000, 6234000 (EPSG:23031).",
            context={"tool_calls_made": [], "crs_specified": True},
        )
        w03 = [r for r in result.rules_evaluated if r.rule_id == "VR-W03"]
        assert w03[0].passed

    def test_vr_w04_reflector_without_polarity(self):
        """VR-W04: Reflector discussion without polarity convention."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="A strong reflector is visible at the base of the interval.",
            context={"tool_calls_made": ["extract_inline"], "polarity_specified": False},
        )
        w04 = [r for r in result.rules_evaluated if r.rule_id == "VR-W04"]
        assert not w04[0].passed

    def test_vr_w04_passes_with_polarity(self):
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="A strong positive (SEG normal polarity) reflector is visible.",
            context={"tool_calls_made": ["extract_inline"], "polarity_specified": True},
        )
        w04 = [r for r in result.rules_evaluated if r.rule_id == "VR-W04"]
        assert w04[0].passed

    def test_vr_w05_single_source_interpretation(self):
        """VR-W05: Interpretation from single data source."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="Based on this inline, the fault extends across the survey.",
            context={"tool_calls_made": ["extract_inline"], "source_count": 1},
        )
        w05 = [r for r in result.rules_evaluated if r.rule_id == "VR-W05"]
        assert not w05[0].passed

    def test_vr_w05_passes_with_multiple_sources(self):
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="Based on inline 2150, crossline 7900, and coherence analysis, the fault extends across the survey.",
            context={"tool_calls_made": ["extract_inline", "extract_crossline", "compute_coherence"],
                     "source_count": 3},
        )
        w05 = [r for r in result.rules_evaluated if r.rule_id == "VR-W05"]
        assert w05[0].passed


class TestOverallTierLogic:
    """Overall tier = worst failed tier."""

    def test_critical_overrides_warning(self):
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        # Triggers VR-C01 (numerical without provenance) AND VR-W01 (no hedging)
        result = engine.evaluate(
            text="This is a fault with amplitude of 0.5 at the boundary.",
            context={"tool_calls_made": []},
        )
        assert result.overall_tier == "CRITICAL"

    def test_warnings_only(self):
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        # Has tool calls (passes C01), no formation names (passes C02),
        # no qualitative amplitude (passes C03), no SNR claim (passes C04)
        # But no hedging → W01 fires
        result = engine.evaluate(
            text="This is a fault plane cutting through the reservoir section.",
            context={"tool_calls_made": ["extract_inline"],
                     "source_count": 3, "units_present": True,
                     "crs_specified": True, "polarity_specified": True},
        )
        assert result.overall_tier == "WARNING"

    def test_all_pass(self):
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(
            text="This likely represents a fault plane, possibly extending laterally. "
                 "The computed SNR is 22 dB. Amplitude anomaly is 3.2 sigma above background.",
            context={
                "tool_calls_made": ["extract_inline", "extract_crossline", "compute_snr",
                                     "extract_window"],
                "well_data_refs": [],
                "source_count": 3,
                "units_present": True,
                "crs_specified": True,
                "polarity_specified": True,
            },
        )
        assert result.overall_tier == "PASS"


class TestRuleEngineAPI:
    """Rule engine public API."""

    def test_all_default_enabled_rules_evaluated(self):
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        result = engine.evaluate(text="Test text.", context={"tool_calls_made": []})
        # 9 MVP + VR-W21 (well-tie substitution) all default_enabled
        assert len(result.rules_evaluated) == 10

    def test_get_rules_by_category(self):
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        provenance = engine.get_rules_by_category("Provenance")
        assert len(provenance) >= 1
        assert all(r.category == "Provenance" for r in provenance)

    def test_get_rules_by_tier(self):
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        criticals = engine.get_rules_by_tier("CRITICAL")
        # 4 MVP critical + 6 expanded-library critical (default OFF)
        assert len(criticals) == 10
        warnings = engine.get_rules_by_tier("WARNING")
        # 5 MVP warning + 15 expanded-library warning + 1 well-tie substitution
        assert len(warnings) == 21

    def test_default_context_keys(self):
        """Missing context keys should use safe defaults, not crash."""
        from verity.core.rule_engine import RuleEngine

        engine = RuleEngine()
        # Minimal context — engine should not KeyError
        result = engine.evaluate(text="Some text.", context={})
        assert result.overall_tier in ("PASS", "WARNING", "CRITICAL")
