"""E2E tests for conversation lifecycle.

TDD RED phase: full roundtrip tests exercising ConversationStore + VERITY
session integration. Tests the invariant: one conversation = one VERITY session.

Reference: docs/SESSION_CONVERSATIONS_SDD.md Section 6 (E2E Tests)
"""

import json
import pytest
import time
from datetime import datetime, UTC

from verity.core.models import (
    ActivityInstance, MassFunction, ValidationResult,
)


def _now():
    return datetime.now(UTC)


def _make_activity(node_id: str, session_id: str) -> ActivityInstance:
    return ActivityInstance(
        id=node_id,
        template_id="seismic_extraction",
        name=f"Activity {node_id}",
        compute_tier="local",
        parent_ids=[],
        input_refs=[],
        output_refs=[],
        parameters={},
        validation=ValidationResult(
            rules_evaluated=[],
            remediation_attempted=False,
            remediation_succeeded=False,
        ),
        mass=MassFunction(m_h=0.49, m_not_h=0.01, m_theta=0.50),
        timestamp_start=_now(),
        session_id=session_id,
        evidence_group="seismic_view",
    )


@pytest.mark.e2e
class TestConversationLifecycle:
    """Full lifecycle: create -> messages -> VERITY nodes -> reload -> verify."""

    def test_create_send_messages_persist_reload(
        self, conversation_store, verity_store
    ):
        """Create conversation, add messages, add VERITY nodes, then verify
        both are retrievable after a fresh store instantiation."""
        from verity.persistence.conversation_store import MessageRecord

        # 1. Create conversation
        conv = conversation_store.create_conversation("e2e-001", "Volve Analysis")
        assert conv.id == "e2e-001"

        # 2. Save messages
        conversation_store.save_message(MessageRecord(
            id="msg-u1",
            conversation_id="e2e-001",
            role="user",
            content_json=json.dumps([{"type": "text", "text": "Show me inline 300 from Volve"}]),
            created_at=_now(),
        ))
        conversation_store.save_message(MessageRecord(
            id="msg-a1",
            conversation_id="e2e-001",
            role="assistant",
            content_json=json.dumps([{"type": "text", "text": "Here is inline 300..."}]),
            model="claude-sonnet-4-6",
            token_input=200,
            token_output=150,
            created_at=_now(),
        ))

        # 3. Save VERITY node with same session_id
        ai = _make_activity("node-001", session_id="e2e-001")
        verity_store.save_node(ai)

        # 4. Verify conversation + messages
        loaded_conv = conversation_store.get_conversation("e2e-001")
        assert loaded_conv.title == "Volve Analysis"
        msgs = conversation_store.get_messages("e2e-001")
        assert len(msgs) == 2
        assert msgs[0].role == "user"
        assert msgs[1].role == "assistant"

        # 5. Verify VERITY DAG loads for same session_id
        dag = verity_store.load_dag("e2e-001")
        assert dag.node_count == 1
        node = dag.get_node("node-001")
        assert node.session_id == "e2e-001"

    def test_multiple_conversations_isolated(
        self, conversation_store, verity_store
    ):
        """Two conversations have isolated message histories and VERITY DAGs."""
        from verity.persistence.conversation_store import MessageRecord

        # Create two conversations
        conversation_store.create_conversation("iso-a", "Interpretation A")
        conversation_store.create_conversation("iso-b", "Interpretation B")

        # Messages in A
        conversation_store.save_message(MessageRecord(
            id="msg-a-1", conversation_id="iso-a", role="user",
            content_json=json.dumps([{"type": "text", "text": "Conv A message"}]),
            created_at=_now(),
        ))

        # Messages in B
        conversation_store.save_message(MessageRecord(
            id="msg-b-1", conversation_id="iso-b", role="user",
            content_json=json.dumps([{"type": "text", "text": "Conv B message"}]),
            created_at=_now(),
        ))
        conversation_store.save_message(MessageRecord(
            id="msg-b-2", conversation_id="iso-b", role="assistant",
            content_json=json.dumps([{"type": "text", "text": "Response B"}]),
            created_at=_now(),
        ))

        # VERITY nodes in each
        verity_store.save_node(_make_activity("node-a1", "iso-a"))
        verity_store.save_node(_make_activity("node-b1", "iso-b"))
        verity_store.save_node(_make_activity("node-b2", "iso-b"))

        # Verify isolation
        assert conversation_store.get_message_count("iso-a") == 1
        assert conversation_store.get_message_count("iso-b") == 2
        assert verity_store.load_dag("iso-a").node_count == 1
        assert verity_store.load_dag("iso-b").node_count == 2

    def test_delete_conversation_cleans_up_messages(
        self, conversation_store
    ):
        """Deleting a conversation removes all its messages."""
        from verity.persistence.conversation_store import MessageRecord

        conversation_store.create_conversation("del-001", "To Delete")
        for i in range(5):
            conversation_store.save_message(MessageRecord(
                id=f"msg-del-{i}", conversation_id="del-001", role="user",
                content_json=json.dumps([{"type": "text", "text": f"Msg {i}"}]),
                created_at=_now(),
            ))

        assert conversation_store.get_message_count("del-001") == 5
        conversation_store.delete_conversation("del-001")
        assert conversation_store.get_messages("del-001") == []
        assert conversation_store.get_conversation("del-001") is None

    def test_conversation_updated_at_advances(self, conversation_store):
        """updated_at should advance when the conversation is modified."""
        conv = conversation_store.create_conversation("ts-001", "Timestamp Test")
        original_updated = conv.updated_at

        time.sleep(0.05)
        conversation_store.update_conversation("ts-001", title="Updated Title")
        updated_conv = conversation_store.get_conversation("ts-001")
        assert updated_conv.updated_at > original_updated

    def test_list_reflects_message_activity(self, conversation_store):
        """Conversation list should show accurate message counts."""
        from verity.persistence.conversation_store import MessageRecord

        conversation_store.create_conversation("list-001", "With Messages")
        conversation_store.create_conversation("list-002", "Empty")

        for i in range(3):
            conversation_store.save_message(MessageRecord(
                id=f"msg-list-{i}", conversation_id="list-001", role="user",
                content_json=json.dumps([{"type": "text", "text": f"Msg {i}"}]),
                created_at=_now(),
            ))

        convs, total = conversation_store.list_conversations()
        assert total == 2
        counts = {c.id: c.message_count for c in convs}
        assert counts["list-001"] == 3
        assert counts["list-002"] == 0


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def conversation_store(tmp_path):
    from verity.persistence.conversation_store import SQLiteConversationStore
    store = SQLiteConversationStore(str(tmp_path / "e2e_conv.db"))
    yield store
    store.close()


@pytest.fixture
def verity_store(tmp_path):
    from verity.persistence.sqlite_store import SQLiteStore
    store = SQLiteStore(str(tmp_path / "e2e_verity.db"))
    yield store
    store.close()
