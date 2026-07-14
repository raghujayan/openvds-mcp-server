"""Tests for VERITY activity template registry.

TDD RED phase — tests define the contract for templates.py.
All 13 templates from SDD Section 3.5 + DD-1 (well log additions).
"""

import pytest


class TestTemplateRegistry:
    """Template registry: lookup, listing, and validation."""

    def test_get_seismic_extraction(self):
        from verity.core.templates import get_template

        t = get_template("seismic_extraction")
        assert t.template_id == "seismic_extraction"
        assert t.name == "Inline/Crossline/Timeslice Extract"
        assert t.compute_tier == "local"
        assert t.evidence_group == "seismic_view"
        assert t.mass_function_name == "seismic_extraction_mass"

    def test_get_metadata_query(self):
        from verity.core.templates import get_template

        t = get_template("metadata_query")
        assert t.template_id == "metadata_query"
        assert t.compute_tier == "local"

    def test_get_amplitude_analysis(self):
        from verity.core.templates import get_template

        t = get_template("amplitude_analysis")
        assert t.template_id == "amplitude_analysis"
        assert t.evidence_group == "seismic_attribute"
        assert t.mass_function_name == "amplitude_analysis_mass"

    def test_get_spatial_analysis(self):
        from verity.core.templates import get_template

        t = get_template("spatial_analysis")
        assert t.evidence_group == "seismic_attribute"
        assert t.mass_function_name == "lateral_continuity_mass"

    def test_get_coherence_check(self):
        from verity.core.templates import get_template

        t = get_template("coherence_check")
        assert t.evidence_group == "seismic_attribute"
        assert t.mass_function_name == "coherence_mass"

    def test_get_snr_computation(self):
        from verity.core.templates import get_template

        t = get_template("snr_computation")
        assert t.evidence_group == "seismic_attribute"
        assert t.mass_function_name == "snr_mass"

    def test_get_interpretation(self):
        from verity.core.templates import get_template

        t = get_template("interpretation")
        assert t.compute_tier == "cloud"
        assert t.evidence_group == "interpretation"
        assert t.mass_function_name == "interpretation_mass"

    def test_get_validation(self):
        from verity.core.templates import get_template

        t = get_template("validation")
        assert t.compute_tier == "local"
        assert t.mass_function_name is None  # passthrough, no mass

    def test_get_remediation(self):
        from verity.core.templates import get_template

        t = get_template("remediation")
        assert t.compute_tier == "cloud"
        assert t.evidence_group == "interpretation"

    def test_get_confidence_score(self):
        from verity.core.templates import get_template

        t = get_template("confidence_score")
        assert t.compute_tier == "local"
        assert t.mass_function_name is None  # combined from parents

    def test_get_log_extraction(self):
        """DD-1: well log template."""
        from verity.core.templates import get_template

        t = get_template("log_extraction")
        assert t.name == "Well Log Curve Extraction"
        assert t.compute_tier == "local"
        assert t.evidence_group == "well_data"
        assert t.mass_function_name == "log_curve_quality_mass"

    def test_get_well_seismic_tie(self):
        """DD-1: well-seismic tie template."""
        from verity.core.templates import get_template

        t = get_template("well_seismic_tie")
        assert t.compute_tier == "local"
        assert t.evidence_group == "well_tie"
        assert t.mass_function_name == "well_seismic_tie_mass"

    def test_get_formation_pick(self):
        """DD-1: formation pick template."""
        from verity.core.templates import get_template

        t = get_template("formation_pick")
        assert t.compute_tier == "local"
        assert t.evidence_group == "well_data"
        assert t.mass_function_name == "formation_top_mass"

    def test_nonexistent_raises(self):
        from verity.core.templates import get_template

        with pytest.raises(KeyError):
            get_template("nonexistent_template")

    def test_list_templates_count(self):
        """All 18 templates registered (13 original + 3 Phase 4 + operator_query + horizon_validation)."""
        from verity.core.templates import list_templates

        templates = list_templates()
        assert len(templates) == 18

    def test_list_templates_ids(self):
        from verity.core.templates import list_templates

        ids = {t.template_id for t in list_templates()}
        expected = {
            "operator_query",
            "metadata_query", "seismic_extraction", "amplitude_analysis",
            "spatial_analysis", "coherence_check", "snr_computation",
            "spectral_decomposition", "rms_amplitude", "instantaneous_attributes",
            "log_extraction", "well_seismic_tie", "horizon_validation", "formation_pick",
            "interpretation", "validation", "remediation", "confidence_score",
        }
        assert ids == expected

    def test_all_templates_have_required_fields(self):
        from verity.core.templates import list_templates

        for t in list_templates():
            assert t.template_id
            assert t.name
            assert t.compute_tier in ("local", "cloud", "hpc")
            assert t.evidence_group  # must not be empty

    def test_template_expected_inputs(self):
        """Each template defines what inputs it expects."""
        from verity.core.templates import get_template

        t = get_template("seismic_extraction")
        assert "survey" in t.expected_inputs

        t = get_template("well_seismic_tie")
        assert "well_log" in t.expected_inputs
        assert "seismic" in t.expected_inputs or "inline" in t.expected_inputs

    def test_template_expected_outputs(self):
        from verity.core.templates import get_template

        t = get_template("seismic_extraction")
        assert len(t.expected_outputs) > 0

        t = get_template("interpretation")
        assert "interpretation" in t.expected_outputs

    def test_template_to_dict(self):
        from verity.core.templates import get_template

        t = get_template("seismic_extraction")
        d = t.to_dict()
        assert d["template_id"] == "seismic_extraction"
        assert d["evidence_group"] == "seismic_view"
        assert "mass_function_name" in d
