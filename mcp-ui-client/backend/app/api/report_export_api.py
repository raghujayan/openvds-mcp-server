"""Report Export API — PDF export endpoint for interpretation sessions.

GET /api/conversations/{conv_id}/export → application/pdf

Template-driven only. No LLM re-interpretation.
Reference: docs/REPORT-EXPORT-SPEC.md
"""

import logging
import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import Response

from ..report_export import ReportDataAssembler, ReportRenderer

logger = logging.getLogger("report-export-api")

router = APIRouter(prefix="/api/conversations", tags=["report-export"])


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

_store = None
_validation_wrapper = None


def _get_conversation_store():
    global _store
    if _store is None:
        import os
        from pathlib import Path
        from verity.persistence.conversation_store import SQLiteConversationStore

        db_path = os.environ.get("VERITY_DB_PATH")
        if not db_path:
            db_dir = Path.home() / ".verity"
            db_dir.mkdir(parents=True, exist_ok=True)
            db_path = str(db_dir / "sessions.db")
        _store = SQLiteConversationStore(db_path)
    return _store


def _get_validation_wrapper():
    global _validation_wrapper
    if _validation_wrapper is None:
        try:
            from ..validation_wrapper import get_validation_wrapper
            _validation_wrapper = get_validation_wrapper()
        except Exception:
            pass  # validation wrapper may not be available
    return _validation_wrapper


def _sanitize_filename(title: str) -> str:
    """Convert title to a safe filename."""
    safe = re.sub(r"[^\w\s-]", "", title).strip()
    safe = re.sub(r"[\s]+", "_", safe)
    return safe[:80] or "report"


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.get("/{conv_id}/export")
def export_conversation_pdf(
    conv_id: str,
    store=Depends(_get_conversation_store),
    validation_wrapper=Depends(_get_validation_wrapper),
):
    """Export a conversation as a PDF interpretation report."""
    assembler = ReportDataAssembler(store, validation_wrapper)

    try:
        report_data = assembler.assemble(conv_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Conversation not found")

    renderer = ReportRenderer()
    pdf_bytes = renderer.render(report_data)

    filename = _sanitize_filename(report_data.title) + ".pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
