"""Integration tests for /api/conversations REST endpoints.

TDD RED phase: these tests exercise the full HTTP layer via FastAPI TestClient.
All should FAIL until the router and store are wired up.

Reference: docs/SESSION_CONVERSATIONS_SDD.md Section 3.2
"""

import json
import sys
import pytest
from pathlib import Path
from unittest.mock import patch

# Add backend app to path
backend_path = Path(__file__).parent.parent
if str(backend_path) not in sys.path:
    sys.path.insert(0, str(backend_path))

# Add project root for verity imports
project_root = Path(__file__).parent.parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path):
    """FastAPI TestClient with a temporary conversation store."""
    db_path = str(tmp_path / "test_conv.db")

    with patch.dict("os.environ", {"VERITY_DB_PATH": db_path}):
        from app.api.conversations import (
            router as conv_router,
            _get_conversation_store,
        )
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from verity.persistence.conversation_store import SQLiteConversationStore

        app = FastAPI()
        app.include_router(conv_router)

        # Override dependency to use temp DB
        store = SQLiteConversationStore(db_path)

        def _override_store():
            return store

        app.dependency_overrides[_get_conversation_store] = _override_store

        client = TestClient(app)
        yield client
        store.close()


# ---------------------------------------------------------------------------
# POST /api/conversations — Create
# ---------------------------------------------------------------------------

class TestCreateConversation:

    def test_create_returns_201(self, client):
        resp = client.post("/api/conversations", json={})
        assert resp.status_code == 201
        data = resp.json()
        assert "id" in data
        assert data["status"] == "active"
        assert data["message_count"] == 0

    def test_create_with_title(self, client):
        resp = client.post("/api/conversations", json={"title": "My Interpretation"})
        assert resp.status_code == 201
        assert resp.json()["title"] == "My Interpretation"

    def test_create_default_title(self, client):
        resp = client.post("/api/conversations", json={})
        assert resp.json()["title"] == "New Interpretation"


# ---------------------------------------------------------------------------
# GET /api/conversations — List
# ---------------------------------------------------------------------------

class TestListConversations:

    def test_list_empty(self, client):
        resp = client.get("/api/conversations")
        assert resp.status_code == 200
        data = resp.json()
        assert data["conversations"] == []
        assert data["total"] == 0

    def test_list_returns_created(self, client):
        client.post("/api/conversations", json={"title": "Alpha"})
        client.post("/api/conversations", json={"title": "Beta"})
        resp = client.get("/api/conversations")
        data = resp.json()
        assert data["total"] == 2
        titles = {c["title"] for c in data["conversations"]}
        assert titles == {"Alpha", "Beta"}

    def test_list_filter_by_status(self, client):
        r1 = client.post("/api/conversations", json={"title": "Active"})
        r2 = client.post("/api/conversations", json={"title": "Archived"})
        conv_id = r2.json()["id"]
        client.put(f"/api/conversations/{conv_id}", json={"status": "archived"})

        resp = client.get("/api/conversations?status=active")
        assert resp.json()["total"] == 1
        assert resp.json()["conversations"][0]["title"] == "Active"

    def test_list_pagination(self, client):
        for i in range(5):
            client.post("/api/conversations", json={"title": f"Conv {i}"})
        resp = client.get("/api/conversations?limit=2&offset=0")
        data = resp.json()
        assert data["total"] == 5
        assert len(data["conversations"]) == 2


# ---------------------------------------------------------------------------
# GET /api/conversations/{id} — Get with messages
# ---------------------------------------------------------------------------

class TestGetConversation:

    def test_get_existing(self, client):
        r = client.post("/api/conversations", json={"title": "Get Me"})
        conv_id = r.json()["id"]
        resp = client.get(f"/api/conversations/{conv_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == conv_id
        assert data["title"] == "Get Me"
        assert "messages" in data
        assert data["messages"] == []

    def test_get_nonexistent_returns_404(self, client):
        resp = client.get("/api/conversations/no-such-id")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# PUT /api/conversations/{id} — Update
# ---------------------------------------------------------------------------

class TestUpdateConversation:

    def test_update_title(self, client):
        r = client.post("/api/conversations", json={"title": "Old"})
        conv_id = r.json()["id"]
        resp = client.put(f"/api/conversations/{conv_id}", json={"title": "New"})
        assert resp.status_code == 200
        assert resp.json()["title"] == "New"

    def test_update_status_to_archived(self, client):
        r = client.post("/api/conversations", json={"title": "Archive Me"})
        conv_id = r.json()["id"]
        resp = client.put(f"/api/conversations/{conv_id}", json={"status": "archived"})
        assert resp.status_code == 200
        assert resp.json()["status"] == "archived"

    def test_update_nonexistent_returns_404(self, client):
        resp = client.put("/api/conversations/no-such", json={"title": "X"})
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# DELETE /api/conversations/{id} — Delete
# ---------------------------------------------------------------------------

class TestDeleteConversation:

    def test_delete_existing(self, client):
        r = client.post("/api/conversations", json={"title": "Delete Me"})
        conv_id = r.json()["id"]
        resp = client.delete(f"/api/conversations/{conv_id}")
        assert resp.status_code == 204
        # Verify gone
        assert client.get(f"/api/conversations/{conv_id}").status_code == 404

    def test_delete_nonexistent_returns_404(self, client):
        resp = client.delete("/api/conversations/no-such")
        assert resp.status_code == 404
