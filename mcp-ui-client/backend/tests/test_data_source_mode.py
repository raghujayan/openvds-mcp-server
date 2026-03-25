"""
Tests for Session Data Source Mode — RED PHASE

Tests that tool calls are gated by the active data source mode.
"""

import pytest
from unittest.mock import AsyncMock, patch

from app.data_source_mode import (
    DataSourceMode,
    get_data_source_mode,
    set_data_source_mode,
    is_tool_allowed,
    get_mode_system_prompt,
)


# =============================================================================
# Mode Model
# =============================================================================

class TestDataSourceMode:
    def test_default_is_osdu(self):
        """Default mode should be OSDU."""
        mode = DataSourceMode()
        assert mode.mode == "osdu"

    def test_valid_modes(self):
        """Only osdu, local, mixed are valid."""
        for m in ["osdu", "local", "mixed"]:
            mode = DataSourceMode(mode=m)
            assert mode.mode == m

    def test_invalid_mode_raises(self):
        """Invalid mode should raise validation error."""
        with pytest.raises(Exception):
            DataSourceMode(mode="invalid")


# =============================================================================
# Tool Gating
# =============================================================================

class TestIsToolAllowed:
    # OSDU mode
    def test_osdu_mode_allows_osdu_tools(self):
        assert is_tool_allowed("osdu_search_surveys", "osdu") is True

    def test_osdu_mode_allows_well_tools(self):
        assert is_tool_allowed("osdu_get_well_info", "osdu") is True

    def test_osdu_mode_allows_sd_extraction(self):
        assert is_tool_allowed("extract_inline_image", "osdu", survey_id="sd://opendes/converter/test") is True

    def test_osdu_mode_blocks_local_extraction(self):
        assert is_tool_allowed("extract_inline_image", "osdu", survey_id="/mnt/fatso/test.vds") is False

    def test_osdu_mode_blocks_es_search(self):
        assert is_tool_allowed("search_surveys", "osdu") is False

    # Local mode
    def test_local_mode_allows_local_extraction(self):
        assert is_tool_allowed("extract_inline_image", "local", survey_id="/mnt/fatso/test.vds") is True

    def test_local_mode_allows_es_search(self):
        assert is_tool_allowed("search_surveys", "local") is True

    def test_local_mode_blocks_osdu_tools(self):
        assert is_tool_allowed("osdu_search_surveys", "local") is False

    def test_local_mode_blocks_well_tools(self):
        assert is_tool_allowed("osdu_get_well_info", "local") is False

    def test_local_mode_blocks_sd_urls(self):
        assert is_tool_allowed("extract_inline_image", "local", survey_id="sd://opendes/test") is False

    # Mixed mode
    def test_mixed_mode_allows_everything(self):
        assert is_tool_allowed("osdu_search_surveys", "mixed") is True
        assert is_tool_allowed("search_surveys", "mixed") is True
        assert is_tool_allowed("extract_inline_image", "mixed", survey_id="sd://test") is True
        assert is_tool_allowed("extract_inline_image", "mixed", survey_id="/mnt/fatso/test") is True
        assert is_tool_allowed("osdu_get_well_info", "mixed") is True


# =============================================================================
# System Prompt
# =============================================================================

class TestModeSystemPrompt:
    def test_osdu_prompt_mentions_osdu(self):
        prompt = get_mode_system_prompt("osdu")
        assert "OSDU" in prompt
        assert "local" not in prompt.lower() or "do not" in prompt.lower()

    def test_local_prompt_mentions_local(self):
        prompt = get_mode_system_prompt("local")
        assert "local" in prompt.lower()
        assert "OSDU tools are not available" in prompt

    def test_mixed_prompt_mentions_both(self):
        prompt = get_mode_system_prompt("mixed")
        assert "multiple" in prompt.lower() or "both" in prompt.lower()


# =============================================================================
# Persistence (get/set)
# =============================================================================

class TestModePersistence:
    def test_get_default(self):
        mode = get_data_source_mode()
        assert mode in ("osdu", "local", "mixed")

    def test_set_and_get(self):
        set_data_source_mode("local")
        assert get_data_source_mode() == "local"
        # Reset
        set_data_source_mode("osdu")
