"""Conversations API Router.

REST API endpoints for managing interpretation conversations.
One conversation = one VERITY session (shared ID).

Reference: docs/SESSION_CONVERSATIONS_SDD.md Section 3.2
"""

import logging
import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field

from verity.persistence.conversation_store import (
    SQLiteConversationStore,
    ConversationStore,
)

logger = logging.getLogger("conversations-api")

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


# ---------------------------------------------------------------------------
# Dependency — conversation store singleton
# ---------------------------------------------------------------------------

_store: Optional[SQLiteConversationStore] = None


def _get_conversation_store() -> ConversationStore:
    global _store
    if _store is None:
        import os
        from pathlib import Path
        db_path = os.environ.get("VERITY_DB_PATH")
        if not db_path:
            db_dir = Path.home() / ".verity"
            db_dir.mkdir(parents=True, exist_ok=True)
            db_path = str(db_dir / "sessions.db")
        _store = SQLiteConversationStore(db_path)
    return _store


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------

class CreateConversationRequest(BaseModel):
    title: Optional[str] = Field(None, description="Conversation title")


class UpdateConversationRequest(BaseModel):
    title: Optional[str] = None
    status: Optional[str] = None


class ConversationResponse(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str
    status: str
    message_count: int = 0
    verity_node_count: int = 0
    final_belief: Optional[float] = None


class ConversationDetailResponse(ConversationResponse):
    messages: list = []


class ConversationListResponse(BaseModel):
    conversations: list[ConversationResponse]
    total: int


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("", status_code=201, response_model=ConversationResponse)
def create_conversation(
    req: CreateConversationRequest = CreateConversationRequest(),
    store: ConversationStore = Depends(_get_conversation_store),
):
    conv_id = str(uuid.uuid4())
    if req.title:
        title = req.title
    else:
        # Generate unique name with timestamp
        from datetime import datetime, UTC
        ts = datetime.now(UTC).strftime("%b %d, %H:%M")
        # Count existing conversations for numbering
        existing = store.list_conversations(status="active", limit=1000, offset=0)
        num = len(existing) + 1
        title = f"Interpretation {num} — {ts}"
    rec = store.create_conversation(conv_id, title)
    return ConversationResponse(
        id=rec.id, title=rec.title,
        created_at=rec.created_at.isoformat(),
        updated_at=rec.updated_at.isoformat(),
        status=rec.status,
        message_count=0, verity_node_count=0,
    )


@router.get("", response_model=ConversationListResponse)
def list_conversations(
    status: str = "active",
    limit: int = 50,
    offset: int = 0,
    store: ConversationStore = Depends(_get_conversation_store),
):
    summaries, total = store.list_conversations(status=status, limit=limit, offset=offset)
    return ConversationListResponse(
        conversations=[
            ConversationResponse(
                id=s.id, title=s.title,
                created_at=s.created_at.isoformat(),
                updated_at=s.updated_at.isoformat(),
                status=s.status,
                message_count=s.message_count,
                verity_node_count=s.verity_node_count,
                final_belief=s.final_belief,
            )
            for s in summaries
        ],
        total=total,
    )


@router.get("/{conv_id}", response_model=ConversationDetailResponse)
def get_conversation(
    conv_id: str,
    store: ConversationStore = Depends(_get_conversation_store),
):
    rec = store.get_conversation(conv_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    messages = store.get_messages(conv_id)
    import json
    return ConversationDetailResponse(
        id=rec.id, title=rec.title,
        created_at=rec.created_at.isoformat(),
        updated_at=rec.updated_at.isoformat(),
        status=rec.status,
        message_count=len(messages),
        messages=[
            {
                "id": m.id, "role": m.role,
                "content": json.loads(m.content_json),
                "model": m.model,
                "created_at": m.created_at.isoformat(),
            }
            for m in messages
        ],
    )


@router.put("/{conv_id}", response_model=ConversationResponse)
def update_conversation(
    conv_id: str,
    req: UpdateConversationRequest,
    store: ConversationStore = Depends(_get_conversation_store),
):
    fields = {}
    if req.title is not None:
        fields["title"] = req.title
    if req.status is not None:
        fields["status"] = req.status

    rec = store.update_conversation(conv_id, **fields)
    if rec is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return ConversationResponse(
        id=rec.id, title=rec.title,
        created_at=rec.created_at.isoformat(),
        updated_at=rec.updated_at.isoformat(),
        status=rec.status,
        message_count=store.get_message_count(conv_id),
    )


@router.delete("", status_code=200)
def delete_all_conversations(
    store: ConversationStore = Depends(_get_conversation_store),
):
    count = store.delete_all_conversations()
    # Clear all in-memory VERITY DAGs
    try:
        from ..validation_wrapper import get_validation_wrapper
        get_validation_wrapper().clear_all_sessions()
    except Exception as e:
        logger.warning(f"Failed to clear VERITY sessions: {e}")
    return {"deleted_count": count}


@router.delete("/{conv_id}", status_code=204)
def delete_conversation(
    conv_id: str,
    store: ConversationStore = Depends(_get_conversation_store),
):
    deleted = store.delete_conversation(conv_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return None
