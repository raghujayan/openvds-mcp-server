"""Tests for ConversationStore — SQLite implementation.

TDD RED phase: these tests define the contract for conversation and message
persistence. All should FAIL until the store is implemented.

Reference: docs/SESSION_CONVERSATIONS_SDD.md Section 3.1, 3.4, 3.5
"""

import json
import pytest
import time
from datetime import datetime, UTC


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now():
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Unit Tests — ConversationStore contract
# ---------------------------------------------------------------------------

class TestConversationCRUD:
    """Create, read, update, delete conversations."""

    def test_create_conversation(self, conversation_store):
        rec = conversation_store.create_conversation("conv-001", "Test Interpretation")
        assert rec.id == "conv-001"
        assert rec.title == "Test Interpretation"
        assert rec.status == "active"
        assert rec.created_at is not None
        assert rec.updated_at is not None

    def test_get_conversation(self, conversation_store):
        conversation_store.create_conversation("conv-002", "Get Test")
        rec = conversation_store.get_conversation("conv-002")
        assert rec is not None
        assert rec.id == "conv-002"
        assert rec.title == "Get Test"

    def test_get_nonexistent_returns_none(self, conversation_store):
        assert conversation_store.get_conversation("no-such-id") is None

    def test_update_title(self, conversation_store):
        conversation_store.create_conversation("conv-003", "Old Title")
        updated = conversation_store.update_conversation("conv-003", title="New Title")
        assert updated is not None
        assert updated.title == "New Title"
        # Verify persisted
        rec = conversation_store.get_conversation("conv-003")
        assert rec.title == "New Title"

    def test_update_status(self, conversation_store):
        conversation_store.create_conversation("conv-004", "Status Test")
        updated = conversation_store.update_conversation("conv-004", status="archived")
        assert updated.status == "archived"

    def test_update_nonexistent_returns_none(self, conversation_store):
        assert conversation_store.update_conversation("no-such", title="X") is None

    def test_delete_conversation(self, conversation_store):
        conversation_store.create_conversation("conv-005", "Delete Me")
        assert conversation_store.delete_conversation("conv-005") is True
        assert conversation_store.get_conversation("conv-005") is None

    def test_delete_nonexistent_returns_false(self, conversation_store):
        assert conversation_store.delete_conversation("no-such") is False

    def test_create_with_metadata(self, conversation_store):
        meta = json.dumps({"data_source_mode": "osdu"})
        rec = conversation_store.create_conversation("conv-006", "Meta Test", metadata_json=meta)
        assert rec.metadata_json == meta
        loaded = conversation_store.get_conversation("conv-006")
        assert loaded.metadata_json == meta


class TestConversationList:
    """List and filter conversations."""

    def test_list_empty(self, conversation_store):
        convs, total = conversation_store.list_conversations()
        assert convs == []
        assert total == 0

    def test_list_returns_summaries(self, conversation_store):
        conversation_store.create_conversation("conv-a", "Alpha")
        conversation_store.create_conversation("conv-b", "Beta")
        convs, total = conversation_store.list_conversations()
        assert total == 2
        assert len(convs) == 2
        # Should have summary fields
        assert convs[0].message_count == 0

    def test_list_sorted_by_updated_at_desc(self, conversation_store):
        conversation_store.create_conversation("conv-old", "Old")
        time.sleep(0.05)  # ensure different timestamps
        conversation_store.create_conversation("conv-new", "New")
        convs, _ = conversation_store.list_conversations()
        assert convs[0].id == "conv-new"
        assert convs[1].id == "conv-old"

    def test_list_filter_by_status(self, conversation_store):
        conversation_store.create_conversation("conv-active", "Active")
        conversation_store.create_conversation("conv-arch", "Archived")
        conversation_store.update_conversation("conv-arch", status="archived")

        active, total_active = conversation_store.list_conversations(status="active")
        assert total_active == 1
        assert active[0].id == "conv-active"

        archived, total_arch = conversation_store.list_conversations(status="archived")
        assert total_arch == 1
        assert archived[0].id == "conv-arch"

    def test_list_pagination(self, conversation_store):
        for i in range(5):
            conversation_store.create_conversation(f"conv-{i}", f"Conv {i}")
        convs, total = conversation_store.list_conversations(limit=2, offset=0)
        assert total == 5
        assert len(convs) == 2

        convs2, _ = conversation_store.list_conversations(limit=2, offset=2)
        assert len(convs2) == 2
        # No overlap
        ids1 = {c.id for c in convs}
        ids2 = {c.id for c in convs2}
        assert ids1.isdisjoint(ids2)


class TestMessagePersistence:
    """Save and retrieve messages."""

    def _make_msg(self, conv_id, role="user", text="Hello", msg_id=None):
        from verity.persistence.conversation_store import MessageRecord
        return MessageRecord(
            id=msg_id or f"msg-{conv_id}-{role}-{id(text)}",
            conversation_id=conv_id,
            role=role,
            content_json=json.dumps([{"type": "text", "text": text}]),
            created_at=_now(),
        )

    def test_save_and_get_messages(self, conversation_store):
        conversation_store.create_conversation("conv-msg", "Msg Test")
        msg = self._make_msg("conv-msg", "user", "Show me inline 300", "msg-1")
        conversation_store.save_message(msg)
        msgs = conversation_store.get_messages("conv-msg")
        assert len(msgs) == 1
        assert msgs[0].id == "msg-1"
        assert msgs[0].role == "user"
        content = json.loads(msgs[0].content_json)
        assert content[0]["text"] == "Show me inline 300"

    def test_messages_ordered_by_created_at(self, conversation_store):
        conversation_store.create_conversation("conv-order", "Order Test")
        msg1 = self._make_msg("conv-order", "user", "First", "msg-first")
        conversation_store.save_message(msg1)
        time.sleep(0.01)
        msg2 = self._make_msg("conv-order", "assistant", "Second", "msg-second")
        conversation_store.save_message(msg2)
        msgs = conversation_store.get_messages("conv-order")
        assert len(msgs) == 2
        assert msgs[0].id == "msg-first"
        assert msgs[1].id == "msg-second"

    def test_message_count(self, conversation_store):
        conversation_store.create_conversation("conv-count", "Count Test")
        assert conversation_store.get_message_count("conv-count") == 0
        conversation_store.save_message(
            self._make_msg("conv-count", "user", "One", "m1")
        )
        conversation_store.save_message(
            self._make_msg("conv-count", "assistant", "Two", "m2")
        )
        assert conversation_store.get_message_count("conv-count") == 2

    def test_last_message_preview(self, conversation_store):
        conversation_store.create_conversation("conv-preview", "Preview Test")
        conversation_store.save_message(
            self._make_msg("conv-preview", "user", "First message", "mp1")
        )
        conversation_store.save_message(
            self._make_msg("conv-preview", "assistant", "The amplitude anomaly at inline 300 shows...", "mp2")
        )
        preview = conversation_store.get_last_message_preview("conv-preview")
        assert preview is not None
        assert "amplitude" in preview

    def test_last_message_preview_empty(self, conversation_store):
        conversation_store.create_conversation("conv-empty", "Empty")
        assert conversation_store.get_last_message_preview("conv-empty") is None

    def test_save_message_with_model_and_tokens(self, conversation_store):
        from verity.persistence.conversation_store import MessageRecord
        conversation_store.create_conversation("conv-tok", "Token Test")
        msg = MessageRecord(
            id="msg-tok",
            conversation_id="conv-tok",
            role="assistant",
            content_json=json.dumps([{"type": "text", "text": "Response"}]),
            model="claude-sonnet-4-6",
            token_input=150,
            token_output=80,
            created_at=_now(),
        )
        conversation_store.save_message(msg)
        msgs = conversation_store.get_messages("conv-tok")
        assert msgs[0].model == "claude-sonnet-4-6"
        assert msgs[0].token_input == 150
        assert msgs[0].token_output == 80


class TestCascadeDelete:
    """Deleting a conversation should delete its messages."""

    def test_delete_cascades_messages(self, conversation_store):
        from verity.persistence.conversation_store import MessageRecord
        conversation_store.create_conversation("conv-cascade", "Cascade Test")
        for i in range(3):
            conversation_store.save_message(MessageRecord(
                id=f"msg-c-{i}",
                conversation_id="conv-cascade",
                role="user",
                content_json=json.dumps([{"type": "text", "text": f"Message {i}"}]),
                created_at=_now(),
            ))
        assert conversation_store.get_message_count("conv-cascade") == 3
        conversation_store.delete_conversation("conv-cascade")
        assert conversation_store.get_messages("conv-cascade") == []
        assert conversation_store.get_message_count("conv-cascade") == 0


class TestListIncludesMessageStats:
    """list_conversations summaries should include message_count and preview."""

    def test_summary_has_message_count(self, conversation_store):
        from verity.persistence.conversation_store import MessageRecord
        conversation_store.create_conversation("conv-stats", "Stats Test")
        conversation_store.save_message(MessageRecord(
            id="msg-s1",
            conversation_id="conv-stats",
            role="user",
            content_json=json.dumps([{"type": "text", "text": "Hello"}]),
            created_at=_now(),
        ))
        convs, _ = conversation_store.list_conversations()
        assert convs[0].message_count == 1

    def test_summary_has_last_message_preview(self, conversation_store):
        from verity.persistence.conversation_store import MessageRecord
        conversation_store.create_conversation("conv-prev", "Preview")
        conversation_store.save_message(MessageRecord(
            id="msg-p1",
            conversation_id="conv-prev",
            role="assistant",
            content_json=json.dumps([{"type": "text", "text": "The seismic data shows..."}]),
            created_at=_now(),
        ))
        convs, _ = conversation_store.list_conversations()
        assert convs[0].last_message_preview is not None
        assert "seismic" in convs[0].last_message_preview


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def conversation_store(tmp_path):
    """Create a fresh SQLiteConversationStore for each test."""
    from verity.persistence.conversation_store import SQLiteConversationStore
    db_path = str(tmp_path / "test_conversations.db")
    store = SQLiteConversationStore(db_path)
    yield store
    store.close()
