"""
Tests for VERITY-footer stripping in convert_to_anthropic_messages.

The VERITY footer is appended to every persisted assistant message. Without
stripping, Claude sees those footers in prior turns and starts imitating the
pattern — emitting hallucinated "**VERITY Confidence: X%**" lines in its own
responses alongside the real pipeline-generated one.
"""

from types import SimpleNamespace

from app.api.chat import convert_to_anthropic_messages


def _msg(role, content):
    return SimpleNamespace(role=role, content=content)


class TestStripVerityFooter:
    def test_strips_footer_from_string_content(self):
        text = (
            "The Hugin formation shows strong amplitude.\n\n"
            "**VERITY Confidence: 59.5% MODERATE** (+12.9% from previous) "
            "\u2014 Check the VERITY panel for the full evidence chain. "
            "Review the evidence chain and what could strengthen it.\n"
        )
        result = convert_to_anthropic_messages([_msg("assistant", text)])
        assert "VERITY Confidence" not in result[0]["content"]
        assert result[0]["content"].strip().endswith("strong amplitude.")

    def test_strips_footer_from_text_block_in_list(self):
        content = [
            {"type": "text", "text": (
                "Answer body.\n\n"
                "**VERITY Confidence: 71.2% HIGH** \u2014 Check the VERITY "
                "panel for the full evidence chain. Strong multi-source "
                "evidence supports this interpretation.\n"
            )},
        ]
        result = convert_to_anthropic_messages([_msg("assistant", content)])
        block = result[0]["content"][0]
        assert block["type"] == "text"
        assert "VERITY Confidence" not in block["text"]
        assert block["text"].strip().endswith("Answer body.")

    def test_strips_claude_imitated_footer(self):
        """Claude-generated mimicry also matches the pattern — strip it too."""
        text = (
            "Results summary.\n\n"
            "**VERITY Confidence: 60.7% MODERATE** (+14.1% from previous) "
            "\u2014 Strong 3-curve confirmations increase confidence.\n"
        )
        result = convert_to_anthropic_messages([_msg("assistant", text)])
        assert "VERITY Confidence" not in result[0]["content"]

    def test_strips_multiple_footers(self):
        """Defensive — if both Claude and pipeline footers survived into history."""
        text = (
            "Answer.\n\n"
            "**VERITY Confidence: 60.7% MODERATE** \u2014 Claude's version.\n\n"
            "**VERITY Confidence: 59.5% MODERATE** \u2014 Real pipeline version.\n"
        )
        result = convert_to_anthropic_messages([_msg("assistant", text)])
        assert "VERITY Confidence" not in result[0]["content"]
        assert result[0]["content"].strip().endswith("Answer.")

    def test_preserves_user_messages_untouched(self):
        """User messages that happen to quote the footer must not be stripped."""
        text = "Why did you say **VERITY Confidence: 70% HIGH** earlier?"
        result = convert_to_anthropic_messages([_msg("user", text)])
        assert result[0]["content"] == text

    def test_preserves_tool_use_blocks(self):
        """Non-text blocks pass through unchanged."""
        content = [
            {"type": "text", "text": "I'll run the tool.\n\n**VERITY Confidence: 50% MODERATE** \u2014 reason.\n"},
            {"type": "tool_use", "id": "toolu_1", "name": "extract_window", "input": {"inline_range": [10, 20]}},
        ]
        result = convert_to_anthropic_messages([_msg("assistant", content)])
        blocks = result[0]["content"]
        assert "VERITY Confidence" not in blocks[0]["text"]
        assert blocks[1]["type"] == "tool_use"
        assert blocks[1]["input"] == {"inline_range": [10, 20]}

    def test_no_change_when_footer_absent(self):
        text = "Plain response with no footer."
        result = convert_to_anthropic_messages([_msg("assistant", text)])
        assert result[0]["content"] == text
