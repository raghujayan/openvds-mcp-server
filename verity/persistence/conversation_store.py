"""ConversationStore — persistence for chat conversations and messages.

Extends the VERITY persistence layer with conversation management.
One conversation = one VERITY session (shared session_id).

Reference: docs/SESSION_CONVERSATIONS_SDD.md Sections 3.1, 3.4, 3.5
"""

from __future__ import annotations

import json
import sqlite3
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, UTC
from typing import List, Optional, Tuple


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class ConversationRecord:
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    status: str  # 'active' | 'archived'
    metadata_json: Optional[str] = None


@dataclass
class ConversationSummaryRecord:
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    status: str
    message_count: int
    verity_node_count: int
    last_message_preview: Optional[str] = None
    final_belief: Optional[float] = None


@dataclass
class MessageRecord:
    id: str
    conversation_id: str
    role: str  # 'user' | 'assistant'
    content_json: str  # JSON array of content blocks
    model: Optional[str] = None
    token_input: Optional[int] = None
    token_output: Optional[int] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


# ---------------------------------------------------------------------------
# Abstract interface
# ---------------------------------------------------------------------------

class ConversationStore(ABC):
    """Persistence interface for conversations and messages."""

    @abstractmethod
    def create_conversation(
        self, conv_id: str, title: str, metadata_json: Optional[str] = None,
    ) -> ConversationRecord:
        ...

    @abstractmethod
    def get_conversation(self, conv_id: str) -> Optional[ConversationRecord]:
        ...

    @abstractmethod
    def list_conversations(
        self, status: str = "active", limit: int = 50, offset: int = 0,
    ) -> Tuple[List[ConversationSummaryRecord], int]:
        ...

    @abstractmethod
    def update_conversation(self, conv_id: str, **fields) -> Optional[ConversationRecord]:
        ...

    @abstractmethod
    def delete_conversation(self, conv_id: str) -> bool:
        ...

    @abstractmethod
    def delete_all_conversations(self) -> int:
        """Delete all conversations and their messages. Returns count deleted."""
        ...

    @abstractmethod
    def save_message(self, msg: MessageRecord) -> None:
        ...

    @abstractmethod
    def get_messages(self, conv_id: str) -> List[MessageRecord]:
        ...

    @abstractmethod
    def get_message_count(self, conv_id: str) -> int:
        ...

    @abstractmethod
    def get_last_message_preview(self, conv_id: str) -> Optional[str]:
        ...


# ---------------------------------------------------------------------------
# SQLite implementation
# ---------------------------------------------------------------------------

_SCHEMA = """\
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now')),
    status TEXT NOT NULL DEFAULT 'active',
    metadata_json TEXT,
    final_belief REAL
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content_json TEXT NOT NULL,
    model TEXT,
    token_input INTEGER,
    token_output INTEGER,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conversation_id, created_at);
"""


class SQLiteConversationStore(ConversationStore):
    """SQLite-backed conversation and message store."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(_SCHEMA)
        # Migration: add final_belief column if not present (existing DBs)
        try:
            self._conn.execute("ALTER TABLE conversations ADD COLUMN final_belief REAL")
        except sqlite3.OperationalError:
            pass  # column already exists
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # -- Conversations -------------------------------------------------------

    def create_conversation(
        self, conv_id: str, title: str, metadata_json: Optional[str] = None,
    ) -> ConversationRecord:
        now = datetime.now(UTC).isoformat()
        self._conn.execute(
            """INSERT INTO conversations (id, title, created_at, updated_at, status, metadata_json)
            VALUES (?, ?, ?, ?, 'active', ?)""",
            (conv_id, title, now, now, metadata_json),
        )
        self._conn.commit()
        return ConversationRecord(
            id=conv_id, title=title,
            created_at=datetime.fromisoformat(now),
            updated_at=datetime.fromisoformat(now),
            status="active", metadata_json=metadata_json,
        )

    def get_conversation(self, conv_id: str) -> Optional[ConversationRecord]:
        row = self._conn.execute(
            "SELECT id, title, created_at, updated_at, status, metadata_json "
            "FROM conversations WHERE id = ?",
            (conv_id,),
        ).fetchone()
        if row is None:
            return None
        return self._row_to_record(row)

    def list_conversations(
        self, status: str = "active", limit: int = 50, offset: int = 0,
    ) -> Tuple[List[ConversationSummaryRecord], int]:
        # Total count for the filter
        total = self._conn.execute(
            "SELECT COUNT(*) FROM conversations WHERE status = ?", (status,),
        ).fetchone()[0]

        rows = self._conn.execute(
            """SELECT c.id, c.title, c.created_at, c.updated_at, c.status,
                      (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) as msg_count,
                      c.final_belief
               FROM conversations c
               WHERE c.status = ?
               ORDER BY c.updated_at DESC
               LIMIT ? OFFSET ?""",
            (status, limit, offset),
        ).fetchall()

        summaries = []
        for row in rows:
            preview = self.get_last_message_preview(row[0])
            summaries.append(ConversationSummaryRecord(
                id=row[0], title=row[1],
                created_at=datetime.fromisoformat(row[2]),
                updated_at=datetime.fromisoformat(row[3]),
                status=row[4],
                message_count=row[5],
                verity_node_count=0,  # populated by caller if needed
                last_message_preview=preview,
                final_belief=row[6],
            ))

        return summaries, total

    def update_conversation(self, conv_id: str, **fields) -> Optional[ConversationRecord]:
        existing = self.get_conversation(conv_id)
        if existing is None:
            return None

        allowed = {"title", "status", "metadata_json", "final_belief"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return existing

        now = datetime.now(UTC).isoformat()
        updates["updated_at"] = now

        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [conv_id]
        self._conn.execute(
            f"UPDATE conversations SET {set_clause} WHERE id = ?", values,
        )
        self._conn.commit()
        return self.get_conversation(conv_id)

    def delete_conversation(self, conv_id: str) -> bool:
        existing = self.get_conversation(conv_id)
        if existing is None:
            return False
        # CASCADE deletes messages due to FK constraint
        self._conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
        self._conn.commit()
        return True

    def delete_all_conversations(self) -> int:
        count = self._conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        if count > 0:
            # CASCADE deletes all messages due to FK constraint
            self._conn.execute("DELETE FROM conversations")
            self._conn.commit()
        return count

    # -- Messages ------------------------------------------------------------

    def save_message(self, msg: MessageRecord) -> None:
        self._conn.execute(
            """INSERT INTO messages (id, conversation_id, role, content_json,
                                    model, token_input, token_output, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                msg.id, msg.conversation_id, msg.role, msg.content_json,
                msg.model, msg.token_input, msg.token_output,
                msg.created_at.isoformat(),
            ),
        )
        self._conn.commit()

    def get_messages(self, conv_id: str) -> List[MessageRecord]:
        rows = self._conn.execute(
            """SELECT id, conversation_id, role, content_json, model,
                      token_input, token_output, created_at
               FROM messages WHERE conversation_id = ?
               ORDER BY created_at ASC""",
            (conv_id,),
        ).fetchall()
        return [self._row_to_message(row) for row in rows]

    def get_message_count(self, conv_id: str) -> int:
        return self._conn.execute(
            "SELECT COUNT(*) FROM messages WHERE conversation_id = ?", (conv_id,),
        ).fetchone()[0]

    def get_last_message_preview(self, conv_id: str) -> Optional[str]:
        row = self._conn.execute(
            """SELECT content_json FROM messages
               WHERE conversation_id = ?
               ORDER BY created_at DESC LIMIT 1""",
            (conv_id,),
        ).fetchone()
        if row is None:
            return None
        try:
            blocks = json.loads(row[0])
            for block in blocks:
                if isinstance(block, dict) and block.get("type") == "text":
                    text = block.get("text", "")
                    return text[:120] if len(text) > 120 else text
        except (json.JSONDecodeError, TypeError):
            pass
        return None

    # -- Helpers -------------------------------------------------------------

    @staticmethod
    def _row_to_record(row: tuple) -> ConversationRecord:
        return ConversationRecord(
            id=row[0], title=row[1],
            created_at=datetime.fromisoformat(row[2]),
            updated_at=datetime.fromisoformat(row[3]),
            status=row[4], metadata_json=row[5],
        )

    @staticmethod
    def _row_to_message(row: tuple) -> MessageRecord:
        return MessageRecord(
            id=row[0], conversation_id=row[1], role=row[2],
            content_json=row[3], model=row[4],
            token_input=row[5], token_output=row[6],
            created_at=datetime.fromisoformat(row[7]),
        )
