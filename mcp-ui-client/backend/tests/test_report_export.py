"""Tests for report export — data assembly, rendering, and API endpoint.

RED PHASE: These tests define the contract for the report export feature.
They should FAIL until implementation is complete.

Principle: Report is template-driven, not LLM-generated.
All content is verbatim from validated session data.
"""

import base64
import json
import pytest
from datetime import datetime, UTC
from unittest.mock import MagicMock, patch

from app.report_export import (
    ReportData,
    ReportDataAssembler,
    ReportImage,
    ReportMessage,
    ReportSummary,
    EvidenceNode,
)


# ---------------------------------------------------------------------------
# Fixtures — realistic session data
# ---------------------------------------------------------------------------


def _make_conversation_record(conv_id="test-conv-001", title="Test Interpretation"):
    """Create a mock ConversationRecord."""
    from verity.persistence.conversation_store import ConversationRecord

    return ConversationRecord(
        id=conv_id,
        title=title,
        created_at=datetime(2026, 4, 15, 10, 0, 0, tzinfo=UTC),
        updated_at=datetime(2026, 4, 15, 10, 30, 0, tzinfo=UTC),
        status="active",
    )


def _make_message_records(conv_id="test-conv-001"):
    """Create mock MessageRecords with text and images."""
    from verity.persistence.conversation_store import MessageRecord

    # Small 1x1 red PNG for testing
    test_png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00"
        b"\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00"
        b"\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    test_png_b64 = base64.b64encode(test_png).decode("ascii")

    return [
        MessageRecord(
            id="msg-001",
            conversation_id=conv_id,
            role="user",
            content_json=json.dumps([
                {"type": "text", "text": "Show me inline 342 from the Volve survey"},
            ]),
            model=None,
            token_input=None,
            token_output=None,
            created_at=datetime(2026, 4, 15, 10, 1, 0, tzinfo=UTC),
        ),
        MessageRecord(
            id="msg-002",
            conversation_id=conv_id,
            role="assistant",
            content_json=json.dumps([
                {
                    "type": "text",
                    "text": (
                        "Here is inline 342 from the Volve survey. "
                        "The RMS amplitude is 0.016 with a z-score of -0.04, "
                        "consistent with background levels."
                    ),
                },
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": test_png_b64,
                    },
                },
            ]),
            model="claude-sonnet-4-20250514",
            token_input=1200,
            token_output=350,
            created_at=datetime(2026, 4, 15, 10, 2, 0, tzinfo=UTC),
        ),
        MessageRecord(
            id="msg-003",
            conversation_id=conv_id,
            role="user",
            content_json=json.dumps([
                {"type": "text", "text": "What is the SNR?"},
            ]),
            model=None,
            created_at=datetime(2026, 4, 15, 10, 3, 0, tzinfo=UTC),
        ),
        MessageRecord(
            id="msg-004",
            conversation_id=conv_id,
            role="assistant",
            content_json=json.dumps([
                {
                    "type": "text",
                    "text": "The computed SNR is 25.3 dB, indicating good data quality.",
                },
            ]),
            model="claude-sonnet-4-20250514",
            token_input=800,
            token_output=120,
            created_at=datetime(2026, 4, 15, 10, 4, 0, tzinfo=UTC),
        ),
    ]


def _make_lineage_data():
    """Create mock lineage data matching ValidationWrapper.get_lineage_data() format."""
    return {
        "session_id": "test-conv-001",
        "nodes": [
            {
                "id": "node-001",
                "name": "Survey Metadata (get_survey_metadata)",
                "template_id": "metadata_query",
                "parent_ids": [],
                "belief": 0.50,
                "plausibility": 0.90,
                "conflict_k": 0.0,
                "evidence_group": "metadata",
                "status": "completed",
                "compute_tier": "local",
                "plain_name": "Metadata Query",
                "category": "tool_evidence",
                "extracted_stats": {"trace_count": 601},
                "diagnostics": None,
            },
            {
                "id": "node-002",
                "name": "Seismic Extraction (extract_inline_image)",
                "template_id": "seismic_extraction",
                "parent_ids": ["node-001"],
                "belief": 0.65,
                "plausibility": 0.80,
                "conflict_k": 0.02,
                "evidence_group": "seismic_view",
                "status": "completed",
                "compute_tier": "local",
                "plain_name": "Seismic Extraction",
                "category": "tool_evidence",
                "extracted_stats": {
                    "inline_number": 342,
                    "dynamic_range_db": 42.5,
                    "null_ratio": 0.02,
                },
                "diagnostics": {"template": "seismic_extraction"},
            },
            {
                "id": "node-003",
                "name": "SNR Computation (compute_snr)",
                "template_id": "snr_computation",
                "parent_ids": ["node-002"],
                "belief": 0.78,
                "plausibility": 0.90,
                "conflict_k": 0.01,
                "evidence_group": "seismic_attribute",
                "status": "completed",
                "compute_tier": "local",
                "plain_name": "SNR Computation",
                "category": "tool_evidence",
                "extracted_stats": {"snr_db": 25.3},
                "diagnostics": {"template": "snr_computation"},
            },
        ],
        "edges": [
            {"parent_id": "node-001", "child_id": "node-002"},
            {"parent_id": "node-002", "child_id": "node-003"},
        ],
        "summary": {
            "node_count": 3,
            "edge_count": 2,
            "belief": 0.72,
            "plausibility": 0.89,
            "conflict_k": 0.02,
            "ignorance": 0.11,
            "remediation_count": 0,
            "recommendations": [
                {
                    "action": "Extract more seismic windows",
                    "reason": "Single extraction limits confidence",
                    "impact": "high",
                    "expected_boost": 15,
                },
            ],
        },
    }


@pytest.fixture
def mock_store():
    """Mock ConversationStore with realistic data."""
    store = MagicMock()
    store.get_conversation.return_value = _make_conversation_record()
    store.get_messages.return_value = _make_message_records()
    return store


@pytest.fixture
def mock_validation_wrapper():
    """Mock ValidationWrapper with lineage data."""
    wrapper = MagicMock()
    wrapper.get_lineage_data.return_value = _make_lineage_data()
    return wrapper


# =============================================================================
# ReportDataAssembler tests (RED)
# =============================================================================


class TestReportDataAssembler:
    """Test data assembly from conversation store + lineage DAG."""

    def test_assemble_returns_report_data(self, mock_store, mock_validation_wrapper):
        """Assembler returns a ReportData with correct conversation metadata."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert isinstance(report, ReportData)
        assert report.conversation_id == "test-conv-001"
        assert report.title == "Test Interpretation"
        assert report.created_at == datetime(2026, 4, 15, 10, 0, 0, tzinfo=UTC)

    def test_assemble_raises_on_missing_conversation(self, mock_store, mock_validation_wrapper):
        """Assembler raises ValueError for nonexistent conversation."""
        mock_store.get_conversation.return_value = None
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)

        with pytest.raises(ValueError, match="not found"):
            assembler.assemble("nonexistent")

    def test_messages_extracted_verbatim(self, mock_store, mock_validation_wrapper):
        """Messages text must be copied verbatim, not summarized or rephrased."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert len(report.messages) == 4
        assert report.messages[0].role == "user"
        assert report.messages[0].text == "Show me inline 342 from the Volve survey"
        assert report.messages[1].role == "assistant"
        assert "RMS amplitude is 0.016" in report.messages[1].text

    def test_images_decoded_from_base64(self, mock_store, mock_validation_wrapper):
        """Images in message content_json must be decoded to raw bytes."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        # Second message (assistant) has one image
        assistant_msg = report.messages[1]
        assert len(assistant_msg.images) == 1
        img = assistant_msg.images[0]
        assert isinstance(img, ReportImage)
        assert img.media_type == "image/png"
        assert isinstance(img.data, bytes)
        assert img.data[:4] == b"\x89PNG"  # PNG magic bytes

    def test_image_caption_is_template_derived(self, mock_store, mock_validation_wrapper):
        """Image captions must come from tool metadata, not LLM generation."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        # Caption should be non-empty and not contain LLM-style language
        report = assembler.assemble("test-conv-001")
        for msg in report.messages:
            for img in msg.images:
                assert img.caption  # non-empty
                assert "I think" not in img.caption  # not LLM-generated
                assert "appears to" not in img.caption

    def test_lineage_nodes_extracted(self, mock_store, mock_validation_wrapper):
        """Lineage DAG nodes must be extracted as EvidenceNode list."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert len(report.evidence_nodes) == 3
        node = report.evidence_nodes[1]  # seismic_extraction
        assert isinstance(node, EvidenceNode)
        assert node.template_id == "seismic_extraction"
        assert node.belief == 0.65
        assert node.extracted_stats["inline_number"] == 342

    def test_edges_extracted(self, mock_store, mock_validation_wrapper):
        """DAG edges must be extracted."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert len(report.edges) == 2
        assert report.edges[0] == {"parent_id": "node-001", "child_id": "node-002"}

    def test_summary_metrics(self, mock_store, mock_validation_wrapper):
        """Summary must contain belief, plausibility, conflict, ignorance."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert report.summary.node_count == 3
        assert report.summary.belief == 0.72
        assert report.summary.plausibility == 0.89
        assert report.summary.conflict_k == 0.02
        assert report.summary.ignorance == 0.11

    def test_token_usage_aggregated(self, mock_store, mock_validation_wrapper):
        """Token usage should be summed across all messages."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert report.total_token_input == 2000  # 1200 + 800
        assert report.total_token_output == 470  # 350 + 120

    def test_model_name_from_messages(self, mock_store, mock_validation_wrapper):
        """Model name should be extracted from assistant messages."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert report.model_name == "claude-sonnet-4-20250514"

    def test_no_lineage_graceful(self, mock_store):
        """Assembler works without validation wrapper (no lineage data)."""
        assembler = ReportDataAssembler(mock_store, validation_wrapper=None)
        report = assembler.assemble("test-conv-001")

        assert len(report.messages) == 4
        assert len(report.evidence_nodes) == 0
        assert report.summary.node_count == 0

    def test_evidence_types_in_summary(self, mock_store, mock_validation_wrapper):
        """Summary should list distinct evidence types used."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert "metadata_query" in report.summary.evidence_types
        assert "seismic_extraction" in report.summary.evidence_types
        assert "snr_computation" in report.summary.evidence_types

    def test_recommendations_passed_through(self, mock_store, mock_validation_wrapper):
        """Recommendations from lineage summary should be included."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert len(report.summary.recommendations) == 1
        assert report.summary.recommendations[0]["action"] == "Extract more seismic windows"

    def test_plain_evidence_types(self, mock_store, mock_validation_wrapper):
        """Summary should have plain-language evidence type names."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert "Metadata Lookup" in report.summary.plain_evidence_types
        assert "Amplitude Extraction" in report.summary.plain_evidence_types
        assert "Signal-to-Noise Ratio" in report.summary.plain_evidence_types

    def test_evidence_by_category(self, mock_store, mock_validation_wrapper):
        """Summary should group evidence counts by category."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert isinstance(report.summary.evidence_by_category, dict)
        assert len(report.summary.evidence_by_category) > 0
        # All counts should be positive
        for count in report.summary.evidence_by_category.values():
            assert count > 0

    def test_conflict_label_plain_language(self, mock_store, mock_validation_wrapper):
        """Summary should have a plain-language conflict label."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        # K=0.02 → green → "Sources agree"
        assert report.summary.conflict_label == "Sources agree"
        assert report.summary.conflict_level == "green"

    def test_ignorance_label_plain_language(self, mock_store, mock_validation_wrapper):
        """Summary should express ignorance as audience-friendly text."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        # ignorance=0.11 → "11% could change with more data"
        assert "11%" in report.summary.ignorance_label
        assert "could change" in report.summary.ignorance_label

    def test_remediation_label_when_zero(self, mock_store, mock_validation_wrapper):
        """Summary should show 'None needed' when no remediations."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        assert report.summary.remediation_label == "None needed"

    def test_recommendations_have_projected_range(self, mock_store, mock_validation_wrapper):
        """Recommendations should include projected confidence range."""
        assembler = ReportDataAssembler(mock_store, mock_validation_wrapper)
        report = assembler.assemble("test-conv-001")

        rec = report.summary.recommendations[0]
        assert "projected_range" in rec
        # Should be a string like "87%–99%"
        assert "%" in rec["projected_range"]


# =============================================================================
# ReportRenderer tests (RED)
# =============================================================================


def _make_report_data():
    """Build a complete ReportData for renderer tests."""
    test_png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00"
        b"\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00"
        b"\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return ReportData(
        conversation_id="test-conv-001",
        title="Volve Inline 342 Interpretation",
        created_at=datetime(2026, 4, 15, 10, 0, 0, tzinfo=UTC),
        updated_at=datetime(2026, 4, 15, 10, 30, 0, tzinfo=UTC),
        messages=[
            ReportMessage(
                role="user",
                text="Show me inline 342 from the Volve survey",
                timestamp=datetime(2026, 4, 15, 10, 1, 0, tzinfo=UTC),
            ),
            ReportMessage(
                role="assistant",
                text=(
                    "Here is inline 342 from the Volve survey. "
                    "The RMS amplitude is 0.016 with a z-score of -0.04."
                ),
                images=[
                    ReportImage(
                        data=test_png,
                        media_type="image/png",
                        caption="Figure 1",
                    ),
                ],
                model="claude-sonnet-4-20250514",
                timestamp=datetime(2026, 4, 15, 10, 2, 0, tzinfo=UTC),
            ),
        ],
        evidence_nodes=[
            EvidenceNode(
                id="node-001",
                name="Metadata Query",
                template_id="metadata_query",
                evidence_group="metadata",
                belief=0.50,
                plausibility=0.90,
            ),
            EvidenceNode(
                id="node-002",
                name="Seismic Extraction",
                template_id="seismic_extraction",
                evidence_group="seismic_view",
                belief=0.65,
                plausibility=0.80,
                parent_ids=["node-001"],
                extracted_stats={"inline_number": 342, "dynamic_range_db": 42.5},
            ),
        ],
        edges=[{"parent_id": "node-001", "child_id": "node-002"}],
        summary=ReportSummary(
            node_count=2,
            edge_count=1,
            belief=0.72,
            plausibility=0.89,
            conflict_k=0.02,
            ignorance=0.11,
            evidence_types=["metadata_query", "seismic_extraction"],
            plain_evidence_types=["Amplitude Extraction", "Metadata Lookup"],
            evidence_by_category={"Seismic Data": 2},
            conflict_label="Sources agree",
            conflict_level="green",
            ignorance_label="11% could change with more data",
            remediation_label="None needed",
            recommendations=[
                {
                    "action": "Compute seismic attributes",
                    "reason": "No quality checks were run",
                    "impact": "moderate",
                    "expected_boost": 12,
                    "projected_range": "84%–99%",
                },
            ],
        ),
        model_name="claude-sonnet-4-20250514",
        total_token_input=1200,
        total_token_output=350,
    )


class TestReportRenderer:
    """Test PDF rendering from ReportData."""

    def test_render_returns_pdf_bytes(self):
        """Renderer must return bytes that start with PDF magic number."""
        from app.report_export import ReportRenderer

        renderer = ReportRenderer()
        pdf_bytes = renderer.render(_make_report_data())

        assert isinstance(pdf_bytes, bytes)
        assert pdf_bytes[:5] == b"%PDF-"

    def test_render_html_contains_title(self):
        """Report HTML must contain the conversation title."""
        from app.report_export import ReportRenderer

        renderer = ReportRenderer()
        html = renderer.render_html(_make_report_data())

        assert "Volve Inline 342 Interpretation" in html

    def test_render_html_contains_verbatim_text(self):
        """Report HTML must contain Claude's response text (markdown rendered to HTML)."""
        from app.report_export import ReportRenderer

        renderer = ReportRenderer()
        html = renderer.render_html(_make_report_data())

        # Text content preserved even after markdown→HTML conversion
        assert "RMS amplitude is 0.016" in html

    def test_render_html_contains_confidence_scores(self):
        """Report HTML must show DS belief and plausibility scores."""
        from app.report_export import ReportRenderer

        renderer = ReportRenderer()
        html = renderer.render_html(_make_report_data())

        assert "72%" in html  # belief (in confidence interval)
        assert "89%" in html  # plausibility (in confidence interval)

    def test_render_html_contains_plain_language_summary(self):
        """Report HTML should use plain-language labels, not raw code identifiers."""
        from app.report_export import ReportRenderer

        renderer = ReportRenderer()
        html = renderer.render_html(_make_report_data())

        # Plain-language evidence types instead of underscore IDs
        assert "Amplitude Extraction" in html
        assert "Metadata Lookup" in html
        # Category pills
        assert "Seismic Data" in html
        # Conflict badge label
        assert "Sources agree" in html
        # Ignorance as uncertainty
        assert "could change with more data" in html
        # Remediation label
        assert "None needed" in html
        # Recommendations show projected range
        assert "projected Evidence Support" in html

    def test_render_html_contains_evidence_table(self):
        """Report HTML must contain evidence node names."""
        from app.report_export import ReportRenderer

        renderer = ReportRenderer()
        html = renderer.render_html(_make_report_data())

        assert "Metadata Query" in html
        assert "Seismic Extraction" in html

    def test_render_html_contains_provenance(self):
        """Report HTML must show model name."""
        from app.report_export import ReportRenderer

        renderer = ReportRenderer()
        html = renderer.render_html(_make_report_data())

        assert "claude-sonnet" in html

    def test_render_empty_messages_no_crash(self):
        """Renderer handles empty message list gracefully."""
        from app.report_export import ReportRenderer

        renderer = ReportRenderer()
        data = ReportData(
            conversation_id="empty",
            title="Empty Session",
        )
        pdf_bytes = renderer.render(data)
        assert pdf_bytes[:5] == b"%PDF-"

    def test_render_dag_image_generated(self):
        """Renderer generates a DAG visualization when nodes+edges exist."""
        from app.report_export import ReportRenderer

        renderer = ReportRenderer()
        dag_png = renderer.render_dag(_make_report_data())

        # Should return PNG bytes or None
        if dag_png is not None:
            assert dag_png[:4] == b"\x89PNG"

    def test_markdown_converted_to_html(self):
        """Assistant markdown must be rendered as HTML, not raw markup."""
        from app.report_export import ReportRenderer

        data = ReportData(
            conversation_id="md-test",
            title="Markdown Test",
            messages=[
                ReportMessage(
                    role="assistant",
                    text="The **amplitude** is `0.016` and the results are:\n\n- Item 1\n- Item 2",
                ),
            ],
        )
        renderer = ReportRenderer()
        html = renderer.render_html(data)

        # Markdown should be converted — no raw ** or ` in output
        assert "**amplitude**" not in html
        assert "<strong>amplitude</strong>" in html
        assert "<code>0.016</code>" in html
        assert "<li>" in html

    def test_user_text_not_markdown_processed(self):
        """User messages should be plain text, not markdown-processed."""
        from app.report_export import ReportRenderer

        data = ReportData(
            conversation_id="user-test",
            title="User Text Test",
            messages=[
                ReportMessage(role="user", text="Show me **inline** 342"),
            ],
        )
        renderer = ReportRenderer()
        html = renderer.render_html(data)

        # User text should NOT be converted to markdown HTML —
        # the raw ** should remain (Jinja2 passes it through since
        # ** is not an HTML special character)
        assert "**inline**" in html

    def test_images_embedded_in_html(self):
        """Images must appear as base64 data URIs in rendered HTML."""
        from app.report_export import ReportRenderer

        test_png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
            b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00"
            b"\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00"
            b"\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        data = ReportData(
            conversation_id="img-test",
            title="Image Test",
            messages=[
                ReportMessage(
                    role="assistant",
                    text="Here is the seismic section.",
                    images=[
                        ReportImage(
                            data=test_png,
                            media_type="image/png",
                            caption="Inline 342",
                        ),
                    ],
                ),
            ],
        )
        renderer = ReportRenderer()
        html = renderer.render_html(data)

        # Image should be embedded as data URI
        assert "data:image/png;base64," in html
        assert "Inline 342" in html
        # The base64 data should not be HTML-escaped
        assert "&amp;" not in html.split("data:image/png;base64,")[1].split('"')[0]


# =============================================================================
# API endpoint tests (RED)
# =============================================================================


class TestExportEndpoint:
    """Test the GET /api/conversations/{id}/export endpoint."""

    def _make_app(self, mock_store, mock_validation_wrapper):
        """Create a FastAPI test app with dependency overrides."""
        from fastapi import FastAPI
        from app.api.report_export_api import (
            router,
            _get_conversation_store,
            _get_validation_wrapper,
        )

        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[_get_conversation_store] = lambda: mock_store
        app.dependency_overrides[_get_validation_wrapper] = lambda: mock_validation_wrapper
        return app

    def test_export_returns_pdf(self, mock_store, mock_validation_wrapper):
        """GET /api/conversations/{id}/export returns application/pdf."""
        from fastapi.testclient import TestClient

        app = self._make_app(mock_store, mock_validation_wrapper)
        client = TestClient(app)
        response = client.get("/api/conversations/test-conv-001/export")

        assert response.status_code == 200
        assert response.headers["content-type"] == "application/pdf"
        assert response.content[:5] == b"%PDF-"

    def test_export_404_on_missing(self, mock_store, mock_validation_wrapper):
        """GET /api/conversations/{id}/export returns 404 for missing conversation."""
        from fastapi.testclient import TestClient

        mock_store.get_conversation.return_value = None

        app = self._make_app(mock_store, mock_validation_wrapper)
        client = TestClient(app)
        response = client.get("/api/conversations/nonexistent/export")

        assert response.status_code == 404

    def test_export_content_disposition(self, mock_store, mock_validation_wrapper):
        """Response should have Content-Disposition header for download."""
        from fastapi.testclient import TestClient

        app = self._make_app(mock_store, mock_validation_wrapper)
        client = TestClient(app)
        response = client.get("/api/conversations/test-conv-001/export")

        assert "content-disposition" in response.headers
        assert "attachment" in response.headers["content-disposition"]
        assert ".pdf" in response.headers["content-disposition"]


# =============================================================================
# OSDU Activity Lineage section (V1) — text-only, no record dumps.
# =============================================================================


def _make_osdu_activity_data(sync_all: bool = True):
    """Mock OSDUActivityData with 2 op_queries + tools + interpretation nodes.

    Shape matches validation_wrapper.get_osdu_activity_data(session_id).
    """
    def osdu_id(verity_id):
        return f"opendes:work-product-component--Activity:{verity_id}:1" if sync_all else None

    def sync_status(sync_all):
        return "synced" if sync_all else "pending"

    return {
        "sync_enabled": True,
        "osdu_base_url": "https://bluwareadme.energy.azure.com",
        "nodes": [
            # --- Turn 1 ---
            {
                "verity_id": "v-op1",
                "osdu_record_id": osdu_id("v-op1"),
                "sync_status": sync_status(sync_all),
                "name": "Query 1",
                "template_id": "operator_query",
                "osdu_url": None,
                "parent_osdu_ids": [],
                "verity_extension": {
                    "belief": 0.0,
                    "mass_function": {"m_h": 0.0, "m_not_h": 0.0, "m_theta": 1.0},
                },
                "category": "operator",
                "description": "Query 1",
                "trigger_query": "List wells and get F-11 B info",
                "timestamp": "2026-04-19T13:23:10+00:00",
                "extracted_stats": None,
            },
            {
                "verity_id": "v-meta1",
                "osdu_record_id": osdu_id("v-meta1"),
                "sync_status": sync_status(sync_all),
                "name": "Survey Metadata (osdu_get_well_info)",
                "template_id": "metadata_query",
                "osdu_url": None,
                "parent_osdu_ids": [osdu_id("v-op1")] if sync_all else [],
                "verity_extension": {
                    "belief": 0.1,
                    "mass_function": {"m_h": 0.1, "m_not_h": 0.0, "m_theta": 0.9},
                },
                "category": "tool_evidence",
                "timestamp": "2026-04-19T13:23:20+00:00",
                "extracted_stats": None,
            },
            {
                "verity_id": "v-interp1",
                "osdu_record_id": osdu_id("v-interp1"),
                "sync_status": sync_status(sync_all),
                "name": "Geological Interpretation",
                "template_id": "interpretation",
                "osdu_url": None,
                "parent_osdu_ids": [osdu_id("v-meta1")] if sync_all else [],
                "verity_extension": {
                    "belief": 0.0,
                    "mass_function": {"m_h": 0.0, "m_not_h": 0.0, "m_theta": 1.0},
                },
                "category": "ai_validation",
                "timestamp": "2026-04-19T13:24:05+00:00",
                "extracted_stats": None,
            },
            {
                "verity_id": "v-conf1",
                "osdu_record_id": osdu_id("v-conf1"),
                "sync_status": sync_status(sync_all),
                "name": "Evidence Combination + Final Scoring",
                "template_id": "confidence_score",
                "osdu_url": None,
                "parent_osdu_ids": [osdu_id("v-interp1")] if sync_all else [],
                "verity_extension": {
                    "belief": 0.45,
                    "mass_function": {"m_h": 0.45, "m_not_h": 0.0, "m_theta": 0.55},
                },
                "category": "scoring",
                "timestamp": "2026-04-19T13:24:10+00:00",
                "extracted_stats": None,
            },
            # --- Turn 2 ---
            {
                "verity_id": "v-op2",
                "osdu_record_id": osdu_id("v-op2"),
                "sync_status": sync_status(sync_all),
                "name": "Query 2",
                "template_id": "operator_query",
                "osdu_url": None,
                "parent_osdu_ids": [],
                "verity_extension": {
                    "belief": 0.0,
                    "mass_function": {"m_h": 0.0, "m_not_h": 0.0, "m_theta": 1.0},
                },
                "category": "operator",
                "description": "Query 2",
                "trigger_query": "Compute SNR in the Hugin interval",
                "timestamp": "2026-04-19T13:25:00+00:00",
                "extracted_stats": None,
            },
            {
                "verity_id": "v-snr2",
                "osdu_record_id": osdu_id("v-snr2"),
                "sync_status": sync_status(sync_all),
                "name": "Signal-to-Noise Ratio Calculation (compute_snr)",
                "template_id": "snr_computation",
                "osdu_url": None,
                "parent_osdu_ids": [osdu_id("v-op2")] if sync_all else [],
                "verity_extension": {
                    "belief": 0.70,
                    "mass_function": {"m_h": 0.70, "m_not_h": 0.02, "m_theta": 0.28},
                },
                "category": "tool_evidence",
                "timestamp": "2026-04-19T13:25:30+00:00",
                "extracted_stats": {"snr_db": 17.9},
            },
            {
                "verity_id": "v-interp2",
                "osdu_record_id": osdu_id("v-interp2"),
                "sync_status": sync_status(sync_all),
                "name": "Geological Interpretation",
                "template_id": "interpretation",
                "osdu_url": None,
                "parent_osdu_ids": [osdu_id("v-snr2")] if sync_all else [],
                "verity_extension": {
                    "belief": 0.0,
                    "mass_function": {"m_h": 0.0, "m_not_h": 0.0, "m_theta": 1.0},
                },
                "category": "ai_validation",
                "timestamp": "2026-04-19T13:26:00+00:00",
                "extracted_stats": None,
            },
            {
                "verity_id": "v-conf2",
                "osdu_record_id": osdu_id("v-conf2"),
                "sync_status": sync_status(sync_all),
                "name": "Evidence Combination + Final Scoring",
                "template_id": "confidence_score",
                "osdu_url": None,
                "parent_osdu_ids": [osdu_id("v-interp2")] if sync_all else [],
                "verity_extension": {
                    "belief": 0.67,
                    "mass_function": {"m_h": 0.67, "m_not_h": 0.02, "m_theta": 0.31},
                },
                "category": "scoring",
                "timestamp": "2026-04-19T13:26:05+00:00",
                "extracted_stats": None,
            },
        ],
    }


class TestOSDULineageSection:
    """V1 report section 4 — OSDU Activity Lineage, text-only summary."""

    def _assembler_with_osdu(self, mock_store, osdu_data):
        wrapper = MagicMock()
        wrapper.get_lineage_data.return_value = _make_lineage_data()
        wrapper.get_osdu_activity_data.return_value = osdu_data
        return ReportDataAssembler(mock_store, wrapper)

    def test_manifest_fields_populated(self, mock_store):
        """Manifest carries session id, partition kind, sync counts, time span."""
        assembler = self._assembler_with_osdu(mock_store, _make_osdu_activity_data())
        report = assembler.assemble("test-conv-001")

        assert report.osdu_lineage is not None
        m = report.osdu_lineage
        assert m.session_id == "test-conv-001"
        assert "work-product-component--Activity" in m.partition_kind
        assert m.records_total == 8
        assert m.records_synced == 8
        assert "2026-04-19" in m.time_span

    def test_turn_rows_grouped_by_operator_query(self, mock_store):
        """One row per Query N with correct trigger and terminal belief."""
        assembler = self._assembler_with_osdu(mock_store, _make_osdu_activity_data())
        report = assembler.assemble("test-conv-001")

        rows = report.osdu_lineage.turn_rows
        assert len(rows) == 2
        assert rows[0].query_number == 1
        assert "F-11 B" in rows[0].trigger_query
        assert rows[1].query_number == 2
        assert rows[1].trigger_query.startswith("Compute SNR")
        # Terminal belief ≈ the confidence_score of the matching turn.
        assert rows[0].terminal_belief == pytest.approx(0.45, abs=0.01)
        assert rows[1].terminal_belief == pytest.approx(0.67, abs=0.01)

    def test_omitted_when_osdu_data_absent(self, mock_store):
        """If validation wrapper returns no OSDU data, the section is skipped."""
        wrapper = MagicMock()
        wrapper.get_lineage_data.return_value = _make_lineage_data()
        wrapper.get_osdu_activity_data.return_value = None
        assembler = ReportDataAssembler(mock_store, wrapper)
        report = assembler.assemble("test-conv-001")

        assert report.osdu_lineage is None

    def test_terminal_belief_uses_propagated_not_passthrough_mass(self, mock_store):
        """confidence_score is passthrough (own m(H)=0). Terminal belief must
        come from the propagated belief in get_lineage_data(), not from the
        node's own verity_extension.belief."""
        # Build OSDU data with confidence_score nodes that have ZERO own belief
        # (matches real passthrough semantics).
        osdu_data = _make_osdu_activity_data()
        for n in osdu_data["nodes"]:
            if n["template_id"] == "confidence_score":
                n["verity_extension"]["belief"] = 0.0
                n["verity_extension"]["mass_function"] = {
                    "m_h": 0.0, "m_not_h": 0.0, "m_theta": 1.0,
                }

        # Propagated belief for the same node ids (this is what the DAG walk
        # produces). Use distinct numbers so we can verify the lookup worked.
        wrapper = MagicMock()
        wrapper.get_osdu_activity_data.return_value = osdu_data
        wrapper.get_lineage_data.return_value = {
            "session_id": "test-conv-001",
            "nodes": [
                {"id": "v-conf1", "belief": 0.52, "name": "Conf 1", "template_id": "confidence_score"},
                {"id": "v-conf2", "belief": 0.71, "name": "Conf 2", "template_id": "confidence_score"},
            ],
            "edges": [],
            "summary": {"node_count": 2, "edge_count": 0, "belief": 0.71,
                        "plausibility": 0.89, "conflict_k": 0.0, "ignorance": 0.10,
                        "remediation_count": 0, "recommendations": []},
        }
        assembler = ReportDataAssembler(mock_store, wrapper)
        report = assembler.assemble("test-conv-001")

        rows = report.osdu_lineage.turn_rows
        assert len(rows) == 2
        assert rows[0].terminal_belief == pytest.approx(0.52, abs=0.001)
        assert rows[1].terminal_belief == pytest.approx(0.71, abs=0.001)
