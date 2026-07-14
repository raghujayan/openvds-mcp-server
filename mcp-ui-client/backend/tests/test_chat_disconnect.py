"""
Integration test: the streaming chat endpoint must stop its Anthropic/tool
loop when the client disconnects, instead of running unread to completion.

Mocks Claude/MCP so no network is touched. Drives the nested event_generator
directly by patching EventSourceResponse to a passthrough, then asserts that a
disconnect detected between tool iterations prevents a second Claude call and
emits no `error` event.
"""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.api.chat import chat_message
from app.models.chat import ChatRequest, ChatMessage


def _tool_use_stream_factory(call_counter):
    """Return a make_stream(*args, **kwargs) that counts calls and yields a
    single message_stop carrying a tool_use block (so the loop wants to
    continue to another Claude iteration)."""
    def make_stream(*_args, **_kwargs):
        call_counter["n"] += 1

        async def _gen():
            yield {
                "type": "message_stop",
                "message": {
                    "content": [
                        {"type": "tool_use", "id": "t1", "name": "search_surveys", "input": {}}
                    ],
                    "usage": {"input_tokens": 1, "output_tokens": 1},
                    "model": "claude-test",
                },
            }

        return _gen()

    return make_stream


async def _drain(gen):
    events = []
    async for ev in gen:
        events.append(ev)
    return events


@pytest.mark.asyncio
async def test_loop_stops_on_client_disconnect():
    stream_calls = {"n": 0}

    claude = MagicMock()
    claude.model = "claude-test"
    claude.chat_stream = _tool_use_stream_factory(stream_calls)

    mcp = MagicMock()
    mcp.call_tool = AsyncMock(return_value="tool-result")

    # Connected for both checks during iteration 1, disconnected by iteration 2.
    disconnect = {"n": 0}

    async def fake_is_disconnected():
        disconnect["n"] += 1
        return disconnect["n"] >= 3

    http_request = MagicMock()
    http_request.is_disconnected = fake_is_disconnected

    wrapper = MagicMock()
    wrapper.on_tool_call = MagicMock(return_value=None)

    req = ChatRequest(
        messages=[ChatMessage(role="user", content="What seismic datasets are available")],
        stream=True,
        use_tools=False,
        conversation_id="test-conv",
    )

    with patch("app.api.chat.EventSourceResponse", side_effect=lambda gen, **kw: gen), \
         patch("app.api.chat.get_claude_client", return_value=claude), \
         patch("app.api.chat.get_mcp_client", AsyncMock(return_value=mcp)), \
         patch("app.api.chat.get_validation_wrapper", return_value=wrapper), \
         patch("app.api.chat._persist_user_message", return_value="test-conv"), \
         patch("app.api.chat.is_tool_allowed", return_value=True), \
         patch("app.api.chat.get_data_source_mode", return_value="mixed"), \
         patch("app.api.chat.get_mode_system_prompt", return_value=""):
        gen = await chat_message(req, http_request)
        events = await _drain(gen)

    # Only ONE Claude streaming call: the second iteration is short-circuited
    # by the disconnect check before chat_stream is invoked again.
    assert stream_calls["n"] == 1, f"expected 1 Claude call, got {stream_calls['n']}"

    # A disconnect is a clean stop — no error event (and in particular not the
    # "Maximum tool calling iterations reached" error).
    error_events = [e for e in events if e.get("event") == "error"]
    assert error_events == [], f"unexpected error events: {error_events}"


@pytest.mark.asyncio
async def test_no_premature_stop_when_connected():
    """Sanity guard: when never disconnected, the loop runs normally (the
    tool round-trips until Claude returns no tool calls)."""
    stream_calls = {"n": 0}

    def make_stream(*_args, **_kwargs):
        stream_calls["n"] += 1

        async def _gen():
            if stream_calls["n"] == 1:
                # First call: ask for a tool.
                yield {
                    "type": "message_stop",
                    "message": {
                        "content": [
                            {"type": "tool_use", "id": "t1", "name": "search_surveys", "input": {}}
                        ],
                        "usage": {"input_tokens": 1, "output_tokens": 1},
                        "model": "claude-test",
                    },
                }
            else:
                # Second call: final text answer, no tools -> loop ends.
                yield {
                    "type": "message_stop",
                    "message": {
                        "content": [{"type": "text", "text": "Here are the datasets."}],
                        "usage": {"input_tokens": 1, "output_tokens": 1},
                        "model": "claude-test",
                    },
                }

        return _gen()

    claude = MagicMock()
    claude.model = "claude-test"
    claude.chat_stream = make_stream

    mcp = MagicMock()
    mcp.call_tool = AsyncMock(return_value="tool-result")

    http_request = MagicMock()
    http_request.is_disconnected = AsyncMock(return_value=False)

    wrapper = MagicMock()
    wrapper.on_tool_call = MagicMock(return_value=None)
    wrapper.validate_response = MagicMock(return_value={"validated": False})

    req = ChatRequest(
        messages=[ChatMessage(role="user", content="What seismic datasets are available")],
        stream=True,
        use_tools=False,
        conversation_id="test-conv",
    )

    with patch("app.api.chat.EventSourceResponse", side_effect=lambda gen, **kw: gen), \
         patch("app.api.chat.get_claude_client", return_value=claude), \
         patch("app.api.chat.get_mcp_client", AsyncMock(return_value=mcp)), \
         patch("app.api.chat.get_validation_wrapper", return_value=wrapper), \
         patch("app.api.chat._persist_user_message", return_value="test-conv"), \
         patch("app.api.chat._persist_assistant_message", return_value=None), \
         patch("app.api.chat.is_tool_allowed", return_value=True), \
         patch("app.api.chat.get_data_source_mode", return_value="mixed"), \
         patch("app.api.chat.get_mode_system_prompt", return_value=""):
        gen = await chat_message(req, http_request)
        events = await _drain(gen)

    assert stream_calls["n"] == 2, f"expected 2 Claude calls, got {stream_calls['n']}"
    done_events = [e for e in events if e.get("event") == "done"]
    assert len(done_events) == 1, f"expected exactly one done event, got {done_events}"
