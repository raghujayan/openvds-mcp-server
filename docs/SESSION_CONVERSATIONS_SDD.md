# Session & Conversation Management — SDD

**Version:** 0.1 (Draft)
**Date:** 2026-04-08
**Status:** Pending approval

## 1. Problem Statement

Chat messages are ephemeral (frontend RAM only). Page reload loses all conversation history. There is no way to:
- List past interpretation sessions
- Resume a prior interpretation
- Review message history alongside VERITY lineage
- Isolate one interpretation from another in the UI

VERITY DAGs are already persisted per `session_id` in SQLite, but there is no corresponding message persistence or conversation management layer.

## 2. Design Principle

**One interpretation = one conversation = one VERITY session.**

A conversation is the container for a complete interpretation workflow. It holds both the chat messages (human-readable audit trail) and the VERITY session (machine-readable evidence DAG). The `conversation_id` IS the `session_id` — no separate mapping.

## 3. Architecture

```
Frontend (React)                    Backend (FastAPI)                    Storage
+-----------------------+           +---------------------------+        +------------------+
| ConversationSidebar   |--REST---->| /api/conversations        |------->| conversations    |
|   - list              |           |   GET /      (list)       |        | table (SQLite)   |
|   - new               |           |   POST /     (create)     |        +------------------+
|   - select            |           |   GET /:id   (get + msgs) |        | messages         |
|   - delete            |           |   PUT /:id   (update)     |        | table (SQLite)   |
| ChatPage              |           |   DELETE /:id (delete)    |        +------------------+
|   - sends conv_id     |           +---------------------------+        | VERITY tables    |
|   - loads history     |           | /api/chat/message         |        | (existing)       |
+-----------------------+           |   - persists each msg     |        +------------------+
                                    +---------------------------+
```

### 3.1 Storage

Extend the existing VERITY SQLite database (`~/.verity/sessions.db`) with two new tables. Single DB avoids cross-DB consistency issues — conversation and VERITY DAG share a transaction boundary.

#### `conversations` table

| Column | Type | Notes |
|--------|------|-------|
| id | TEXT PK | UUID, same as VERITY session_id |
| title | TEXT NOT NULL | Auto-generated from first user message, editable |
| created_at | TEXT | ISO 8601, DEFAULT datetime('now') |
| updated_at | TEXT | ISO 8601, updated on each new message |
| status | TEXT | 'active', 'archived' |
| metadata_json | TEXT | Optional JSON blob (data source mode, survey context) |

#### `messages` table

| Column | Type | Notes |
|--------|------|-------|
| id | TEXT PK | UUID |
| conversation_id | TEXT FK | References conversations(id) ON DELETE CASCADE |
| role | TEXT NOT NULL | 'user' or 'assistant' |
| content_json | TEXT NOT NULL | JSON array of content blocks (text, image, tool_use, tool_result) |
| model | TEXT | Claude model used (assistant messages only) |
| token_input | INTEGER | Input tokens (assistant messages only) |
| token_output | INTEGER | Output tokens (assistant messages only) |
| created_at | TEXT | ISO 8601 |

Indexes: `idx_msg_conv` on `(conversation_id, created_at)`.

### 3.2 Backend API

All endpoints under `/api/conversations`.

#### `POST /api/conversations` — Create conversation

Request: `{}` (empty body, or `{ "title": "optional" }`)
Response:
```json
{
  "id": "uuid",
  "title": "New Interpretation",
  "created_at": "2026-04-08T...",
  "updated_at": "2026-04-08T...",
  "status": "active",
  "message_count": 0,
  "verity_node_count": 0
}
```

#### `GET /api/conversations` — List conversations

Query params: `?status=active&limit=50&offset=0`
Response:
```json
{
  "conversations": [
    {
      "id": "uuid",
      "title": "Volve Inline 300 Analysis",
      "created_at": "...",
      "updated_at": "...",
      "status": "active",
      "message_count": 12,
      "verity_node_count": 5,
      "last_message_preview": "The amplitude anomaly at..."
    }
  ],
  "total": 3
}
```

Sorted by `updated_at DESC` (most recent first).

#### `GET /api/conversations/{id}` — Get conversation with messages

Response:
```json
{
  "id": "uuid",
  "title": "Volve Inline 300 Analysis",
  "created_at": "...",
  "updated_at": "...",
  "status": "active",
  "messages": [
    {
      "id": "msg-uuid",
      "role": "user",
      "content": [{ "type": "text", "text": "Show me inline 300" }],
      "created_at": "..."
    },
    {
      "id": "msg-uuid-2",
      "role": "assistant",
      "content": [{ "type": "text", "text": "Here is inline 300..." }],
      "model": "claude-sonnet-4-6",
      "created_at": "..."
    }
  ]
}
```

#### `PUT /api/conversations/{id}` — Update conversation

Request: `{ "title": "New title" }` or `{ "status": "archived" }`
Response: updated conversation summary (no messages).

#### `DELETE /api/conversations/{id}` — Delete conversation

Deletes conversation, all messages (CASCADE), and resets the VERITY session. Returns `204 No Content`.

### 3.3 Message Persistence in Chat Flow

The existing `POST /api/chat/message` endpoint changes:

1. **Require `conversation_id`** in `ChatRequest`. If missing, auto-create a new conversation and return the ID in the response stream.
2. **Save user message** to `messages` table before calling Claude.
3. **Save assistant message** to `messages` table after streaming completes.
4. **Update `conversations.updated_at`** on each new message.
5. **Auto-title**: On the first user message, generate a title by truncating the user text to 60 chars. (Future: use Claude to summarize.)

Tool-use and tool-result content blocks are stored as part of the assistant message's `content_json` — they are content blocks in the Anthropic API format, not separate messages.

### 3.4 Conversation Store Interface

```python
class ConversationStore(ABC):
    """Persistence interface for conversations and messages."""

    @abstractmethod
    def create_conversation(self, conv_id: str, title: str) -> ConversationRecord: ...

    @abstractmethod
    def get_conversation(self, conv_id: str) -> Optional[ConversationRecord]: ...

    @abstractmethod
    def list_conversations(
        self, status: str = "active", limit: int = 50, offset: int = 0
    ) -> Tuple[List[ConversationSummaryRecord], int]: ...

    @abstractmethod
    def update_conversation(self, conv_id: str, **fields) -> Optional[ConversationRecord]: ...

    @abstractmethod
    def delete_conversation(self, conv_id: str) -> bool: ...

    @abstractmethod
    def save_message(self, msg: MessageRecord) -> None: ...

    @abstractmethod
    def get_messages(self, conv_id: str) -> List[MessageRecord]: ...

    @abstractmethod
    def get_message_count(self, conv_id: str) -> int: ...

    @abstractmethod
    def get_last_message_preview(self, conv_id: str) -> Optional[str]: ...
```

### 3.5 Data Models (Backend)

```python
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

@dataclass
class MessageRecord:
    id: str
    conversation_id: str
    role: str  # 'user' | 'assistant'
    content_json: str  # JSON string of content blocks
    model: Optional[str] = None
    token_input: Optional[int] = None
    token_output: Optional[int] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
```

### 3.6 Frontend Changes

#### ConversationSidebar component

- Renders list of conversations from `GET /api/conversations`
- "New Interpretation" button calls `POST /api/conversations`, navigates to it
- Clicking a conversation loads messages via `GET /api/conversations/{id}` and VERITY lineage via existing `GET /api/chat/{id}/lineage`
- Delete button with confirmation
- Inline title editing (calls `PUT /api/conversations/{id}`)

#### ChatPage changes

- On mount: if no `conversation_id` in URL/state, show sidebar or create new
- On conversation select: load messages into chat state, load lineage panel
- On send message: include `conversation_id` in `ChatRequest`
- On stream complete: messages are already persisted server-side, no client-side save needed
- On page reload: restore from backend (no data loss)

### 3.7 Session Lifecycle

| Event | Action |
|-------|--------|
| "New Interpretation" | `POST /api/conversations` -> new conv_id. ChatInterceptor starts fresh DAG. |
| Send message | User msg saved. Claude response streamed + saved. Tool calls build VERITY DAG. |
| Switch conversation | Frontend loads messages + lineage for selected conv_id. ChatInterceptor loads DAG from SQLiteStore. |
| Delete conversation | Messages deleted (CASCADE). VERITY session reset + nodes deleted. |
| Page reload | Frontend fetches conversation list, loads last active conversation from backend. |

### 3.8 Migration

Schema migration for existing `~/.verity/sessions.db`:
- `CREATE TABLE IF NOT EXISTS` — safe for fresh installs
- Existing VERITY tables untouched
- No data migration needed (no message history exists today)

## 4. What This SDD Does NOT Cover

- Multi-user / auth (single-user local app)
- Conversation search / full-text search
- Conversation export (PDF, JSON)
- Claude-generated conversation titles (use truncation for now)
- Frontend styling / layout details (implementation concern)
- Branching conversations (one linear thread per conversation)

## 5. Implementation Phases

**Phase A — Backend store + API** (this task)
1. ConversationStore ABC + SQLite implementation
2. REST endpoints (`/api/conversations`)
3. Message persistence in chat flow
4. Tests: unit (store), integration (API), e2e (full roundtrip)

**Phase B — Frontend** (separate task)
1. ConversationSidebar component
2. ChatPage integration
3. URL routing per conversation

## 6. Test Plan

### Unit Tests (ConversationStore)
- Create conversation -> verify fields
- List conversations -> sorted by updated_at DESC
- Get conversation with messages -> ordered by created_at
- Update title -> persisted
- Delete conversation -> messages cascade-deleted
- Save message -> retrievable
- Message count and preview -> accurate
- Status filter -> only matching returned

### Integration Tests (API endpoints)
- POST /api/conversations -> 201, returns valid JSON
- GET /api/conversations -> lists created conversations
- GET /api/conversations/{id} -> returns messages
- PUT /api/conversations/{id} -> updates title
- DELETE /api/conversations/{id} -> 204, conversation gone
- POST /api/chat/message with conversation_id -> message persisted
- Auto-create conversation when conversation_id missing

### E2E Tests
- Full interpretation flow: create conv -> send messages -> tool calls build DAG -> reload page -> messages + DAG restored
- Multiple conversations: create 2, switch between them, each has isolated DAG
- Delete conversation: messages and VERITY nodes both cleaned up

### System Tests (real data)
- Send interpretation request against Volve survey in a conversation -> messages persisted -> lineage data matches -> reload recovers state
