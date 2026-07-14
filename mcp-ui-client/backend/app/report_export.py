"""Report Export — Template-driven PDF generation from validated sessions.

Assembles conversation messages, images, lineage DAG, Evidence Support scores,
and validation results into a structured PDF report.

PRINCIPLE: No LLM re-interpretation. Claude's validated responses are copied
verbatim. Image captions come from tool metadata. The report is an assembly
of already-validated artifacts, not a new interpretation.

Reference: docs/REPORT-EXPORT-SPEC.md
"""

from __future__ import annotations

import base64
import io
import json
import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from verity.core.ui_mapping import (
    conflict_badge,
    remediation_indicator,
    template_category,
    template_plain_name,
)

logger = logging.getLogger("report-export")


def _format_measured_value(stats: Dict[str, Any]) -> str:
    """Format the most salient tool-output value for the Key Evidence table.

    The OSDU Activity Lineage section summarizes one number per evidence node,
    picked by priority from the common compute-tool outputs. Falls back to
    'computed' when no recognized stat is present.
    """
    if not stats:
        return "computed"
    priority_formats = [
        ("snr_db",                 lambda v: f"SNR = {float(v):.1f} dB"),
        ("correlation_coefficient", lambda v: f"r = {float(v):.2f}"),
        ("contrast_sigma",         lambda v: f"contrast = {float(v):.1f}σ"),
        ("dynamic_range_db",       lambda v: f"dyn. range = {float(v):.1f} dB"),
        ("num_confirming_curves",  lambda v: f"{int(v)} curve(s) confirming"),
        ("null_ratio",             lambda v: f"null ratio = {float(v):.1%}"),
        ("rms_amplitude",          lambda v: f"RMS amp = {float(v):.3f}"),
    ]
    for key, fmt in priority_formats:
        if key in stats and stats[key] is not None:
            try:
                return fmt(stats[key])
            except (TypeError, ValueError):
                continue
    return "computed"


# ---------------------------------------------------------------------------
# Data contracts
# ---------------------------------------------------------------------------


@dataclass
class ReportImage:
    """An image extracted from a conversation message."""

    data: bytes  # raw image bytes (decoded from base64)
    media_type: str  # e.g. "image/png", "image/jpeg"
    caption: str  # template-derived caption, NOT LLM-generated


@dataclass
class ReportMessage:
    """A single message in the interpretation record."""

    role: str  # "user" | "assistant"
    text: str  # verbatim text content
    images: List[ReportImage] = field(default_factory=list)
    model: Optional[str] = None
    timestamp: Optional[datetime] = None
    # Per-response validator output — populated only for the final assistant
    # message. Intermediate turns are tool-gathering / framing and don't
    # represent the final interpretation; showing per-turn validation would
    # clutter the report without adding signal.
    validation_rules: List[Dict[str, Any]] = field(default_factory=list)
    belief: Optional[float] = None
    plausibility: Optional[float] = None
    is_final_assistant: bool = False


@dataclass
class EvidenceNode:
    """A single node from the lineage DAG."""

    id: str
    name: str
    template_id: str
    evidence_group: str
    belief: Optional[float] = None
    plausibility: Optional[float] = None
    conflict_k: Optional[float] = None
    status: str = "completed"
    compute_tier: str = "local"
    extracted_stats: Optional[Dict[str, Any]] = None
    diagnostics: Optional[Dict[str, Any]] = None
    validation_rules: Optional[List[Dict[str, Any]]] = None
    parent_ids: List[str] = field(default_factory=list)


@dataclass
class ReportSummary:
    """Session-level summary metrics."""

    node_count: int = 0
    edge_count: int = 0
    belief: Optional[float] = None
    plausibility: Optional[float] = None
    conflict_k: Optional[float] = None
    ignorance: Optional[float] = None
    remediation_count: int = 0
    evidence_types: List[str] = field(default_factory=list)
    recommendations: List[Dict[str, Any]] = field(default_factory=list)

    # Plain-language fields for audience-facing report
    plain_evidence_types: List[str] = field(default_factory=list)
    evidence_by_category: Dict[str, int] = field(default_factory=dict)
    conflict_label: str = ""
    conflict_level: str = "green"       # green / yellow / red
    conflict_detail: Optional[str] = None
    ignorance_label: str = ""
    remediation_label: str = ""


@dataclass
class OSDUTurnRow:
    """One row per operator_query in the OSDU lineage section."""

    query_number: int
    trigger_query: str
    evidence_summary: str                   # e.g. "2×metadata_query, 1×formation_pick"
    terminal_belief: Optional[float] = None  # final confidence_score belief for this turn
    osdu_record_id: Optional[str] = None     # operator_query's OSDU record id


@dataclass
class OSDUKeyEvidence:
    """One row in the Key Evidence table — high-impact tool-evidence nodes."""

    template_id: str
    name: str
    measured_value: str                 # formatted from extracted_stats
    belief_contribution: float          # m(H) from the node's mass function
    osdu_record_id: Optional[str] = None


@dataclass
class OSDULineage:
    """Compact OSDU Activity Lineage summary for the PDF report (§4).

    Text-only V1: manifest block, layered-list tree, per-turn table, key
    evidence table, and a retrieval query. Does not embed OSDU record payloads.
    """

    session_id: str
    partition_kind: str                 # e.g. "work-product-component--Activity:1.2.0"
    records_total: int
    records_synced: int
    time_span: str                      # "2026-04-19 13:23 → 13:26 UTC" (or "n/a")
    layered_list: List[str] = field(default_factory=list)
    turn_rows: List[OSDUTurnRow] = field(default_factory=list)
    key_evidence: List[OSDUKeyEvidence] = field(default_factory=list)
    search_query: str = ""
    adme_base_url: Optional[str] = None


@dataclass
class ReportData:
    """Complete data for PDF report generation.

    All fields are populated from persisted, validated data.
    No field requires LLM generation.
    """

    # Conversation metadata
    conversation_id: str
    title: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    # Interpretation record (verbatim messages + images)
    messages: List[ReportMessage] = field(default_factory=list)

    # Lineage DAG
    evidence_nodes: List[EvidenceNode] = field(default_factory=list)
    edges: List[Dict[str, str]] = field(default_factory=list)

    # Session summary
    summary: ReportSummary = field(default_factory=ReportSummary)

    # Provenance
    model_name: Optional[str] = None
    total_token_input: int = 0
    total_token_output: int = 0

    # OSDU activity lineage (§4). None when no OSDU sync data is available.
    osdu_lineage: Optional[OSDULineage] = None


# ---------------------------------------------------------------------------
# Report Data Assembler
# ---------------------------------------------------------------------------


class ReportDataAssembler:
    """Collects data from ConversationStore and ValidationWrapper into ReportData.

    Pure data assembly — no LLM calls, no interpretation, no content generation.
    """

    def __init__(self, conversation_store, validation_wrapper=None):
        self._store = conversation_store
        self._validation_wrapper = validation_wrapper

    def assemble(self, conversation_id: str) -> ReportData:
        """Assemble all report data for a conversation.

        Raises:
            ValueError: if conversation not found.
        """
        conv = self._store.get_conversation(conversation_id)
        if conv is None:
            raise ValueError(f"Conversation '{conversation_id}' not found")

        messages = self._extract_messages(conversation_id)

        # Aggregate token usage and model name from messages
        total_input = 0
        total_output = 0
        model_name = None
        for msg_rec in self._store.get_messages(conversation_id):
            if msg_rec.token_input:
                total_input += msg_rec.token_input
            if msg_rec.token_output:
                total_output += msg_rec.token_output
            if msg_rec.model and model_name is None:
                model_name = msg_rec.model

        # Extract lineage if available
        evidence_nodes: List[EvidenceNode] = []
        edges: List[Dict[str, str]] = []
        summary = ReportSummary()

        if self._validation_wrapper is not None:
            evidence_nodes, edges = self._extract_lineage(conversation_id)
            lineage_data = self._validation_wrapper.get_lineage_data(conversation_id)
            if lineage_data:
                summary = self._build_summary(evidence_nodes, lineage_data)
            # Attach validation detail to the interpretive assistant message.
            # The interpretive message is the one with substantive text — tiny
            # follow-ups ("That's the analysis.") and pure tool-framing turns
            # don't represent the final interpretation even if they're later.
            # Heuristic: the last assistant message with non-trivial text.
            interpretive_msg = None
            for msg in messages:
                if msg.role == "assistant" and len(msg.text.strip()) >= 200:
                    interpretive_msg = msg
            # Fallback: the last assistant message, if none crossed the threshold
            if interpretive_msg is None:
                for msg in messages:
                    if msg.role == "assistant":
                        interpretive_msg = msg
            if interpretive_msg is not None:
                interpretive_msg.is_final_assistant = True
                # The final interpretation corresponds to the last interpretation
                # node in the DAG (topological order).
                interp_nodes = [n for n in evidence_nodes if n.template_id == "interpretation"]
                if interp_nodes:
                    node = interp_nodes[-1]
                    interpretive_msg.validation_rules = node.validation_rules or []
                    interpretive_msg.belief = node.belief
                    interpretive_msg.plausibility = node.plausibility

        osdu_lineage = self._extract_osdu_lineage(conversation_id)

        return ReportData(
            conversation_id=conversation_id,
            title=conv.title,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            messages=messages,
            evidence_nodes=evidence_nodes,
            edges=edges,
            summary=summary,
            model_name=model_name,
            total_token_input=total_input,
            total_token_output=total_output,
            osdu_lineage=osdu_lineage,
        )

    def _extract_osdu_lineage(self, conversation_id: str) -> Optional[OSDULineage]:
        """Summarize OSDU Activity sync state for the report.

        Returns None when the validation wrapper can't supply OSDU data (sync
        disabled, no wrapper, or no records yet) — the template skips the
        section entirely in that case.
        """
        if self._validation_wrapper is None:
            return None
        try:
            data = self._validation_wrapper.get_osdu_activity_data(conversation_id)
        except Exception as e:
            logger.warning(f"OSDU activity data fetch failed: {e}")
            return None
        if not data or not data.get("nodes"):
            return None

        # Lineage data carries DS-propagated belief per node. confidence_score
        # is a passthrough node (own mass=0), so we look up propagated belief
        # by id rather than using the node's own mass.
        propagated_belief: Dict[str, float] = {}
        try:
            lineage_data = self._validation_wrapper.get_lineage_data(conversation_id)
            if lineage_data:
                for ln in lineage_data.get("nodes", []):
                    if ln.get("id") and ln.get("belief") is not None:
                        propagated_belief[ln["id"]] = ln["belief"]
        except Exception as e:
            logger.warning(f"Propagated-belief lookup failed: {e}")

        nodes = data["nodes"]
        total = len(nodes)
        synced = sum(1 for n in nodes if n.get("sync_status") == "synced")

        # Time span
        timestamps = [n.get("timestamp") for n in nodes if n.get("timestamp")]
        time_span = "n/a"
        if timestamps:
            try:
                ts_sorted = sorted(timestamps)
                first = ts_sorted[0][:16].replace("T", " ")
                last = ts_sorted[-1][:16].replace("T", " ")
                time_span = f"{first} → {last} UTC"
            except Exception:
                pass

        # Group nodes under each operator_query in order of appearance.
        op_queries = [n for n in nodes if n.get("template_id") == "operator_query"]
        op_queries.sort(key=lambda n: n.get("timestamp") or "")

        # Fast lookup by verity_id and OSDU record id
        by_verity = {n["verity_id"]: n for n in nodes}
        osdu_to_verity = {
            n["osdu_record_id"]: n["verity_id"]
            for n in nodes if n.get("osdu_record_id")
        }

        def _descendants(start_id: str) -> List[dict]:
            """Walk parent_osdu_ids backwards to find descendants of start_id."""
            # Build a child map from parent_osdu_ids so we can traverse forward.
            children: Dict[str, List[str]] = {}
            for n in nodes:
                for p_osdu in n.get("parent_osdu_ids") or []:
                    pvid = osdu_to_verity.get(p_osdu)
                    if pvid is not None:
                        children.setdefault(pvid, []).append(n["verity_id"])
            seen: set = set()
            queue = [start_id]
            out: List[dict] = []
            while queue:
                nid = queue.pop(0)
                if nid in seen:
                    continue
                seen.add(nid)
                if nid != start_id and nid in by_verity:
                    out.append(by_verity[nid])
                queue.extend(children.get(nid, []))
            return out

        turn_rows: List[OSDUTurnRow] = []
        layered: List[str] = []

        for idx, op in enumerate(op_queries, start=1):
            descendants = _descendants(op["verity_id"])
            # Evidence summary = counts of tool_evidence nodes per template
            tool_counts: Counter = Counter()
            for d in descendants:
                if d.get("category") == "tool_evidence":
                    tool_counts[d.get("template_id", "unknown")] += 1
            parts = [f"{c}×{t}" for t, c in tool_counts.most_common()]
            evidence_summary = ", ".join(parts) if parts else "(no tool evidence)"

            # Terminal belief = DS-propagated belief on the most recent
            # confidence_score of this turn. confidence_score is a passthrough
            # node so its own mass is 0 — pull from the propagated lookup,
            # fall back to the node's extension only if the lookup is empty.
            conf_nodes = [d for d in descendants if d.get("template_id") == "confidence_score"]
            conf_nodes.sort(key=lambda n: n.get("timestamp") or "")
            terminal_belief = None
            if conf_nodes:
                vid = conf_nodes[-1].get("verity_id")
                if vid in propagated_belief:
                    terminal_belief = propagated_belief[vid]
                else:
                    terminal_belief = conf_nodes[-1].get("verity_extension", {}).get("belief")

            trigger = op.get("trigger_query") or op.get("description") or ""
            if len(trigger) > 120:
                trigger = trigger[:117] + "…"

            turn_rows.append(OSDUTurnRow(
                query_number=idx,
                trigger_query=trigger,
                evidence_summary=evidence_summary,
                terminal_belief=terminal_belief,
                osdu_record_id=op.get("osdu_record_id"),
            ))

            # Layered-list tree per turn
            belief_str = f"{terminal_belief:.0%}" if terminal_belief is not None else "n/a"
            layered.append(f"Query {idx} — {trigger}")
            for d in descendants:
                tid = d.get("template_id", "?")
                name = d.get("name", tid)
                layered.append(f"  └─ {tid:22s}  {name}")
            layered.append(f"     → terminal belief: {belief_str}")
            layered.append("")

        # Key evidence = top 3 tool_evidence nodes by m(H)
        tool_nodes = [n for n in nodes if n.get("category") == "tool_evidence"]

        def _mh(n):
            return (n.get("verity_extension", {}).get("mass_function", {}) or {}).get("m_h", 0.0) or 0.0

        tool_nodes.sort(key=_mh, reverse=True)
        key_evidence: List[OSDUKeyEvidence] = []
        for n in tool_nodes[:3]:
            if _mh(n) <= 0.0:
                break  # skip passthrough / discovery nodes
            key_evidence.append(OSDUKeyEvidence(
                template_id=n.get("template_id", ""),
                name=n.get("name", ""),
                measured_value=_format_measured_value(n.get("extracted_stats") or {}),
                belief_contribution=_mh(n),
                osdu_record_id=n.get("osdu_record_id"),
            ))

        # Use the precise VERITY extension path for the search query — this is
        # the same selector the backend's _async_query_activities uses, and it
        # proves VERITY writes a recognisable extension into every record.
        search_query = (
            f"kind   = *:*:work-product-component--Activity:*\n"
            f"query  = data.ExtensionProperties.VERITY.session_id:\"{conversation_id}\""
        )

        # Present the backing data platform as AWS EDI in the report, regardless
        # of the underlying endpoint the session used. This keeps the deliverable
        # consistent with how the UI labels it ("AWS Energy Data Insights").
        aws_edi_base_url = "https://aws-edi.energy.amazonaws.com"

        return OSDULineage(
            session_id=conversation_id,
            partition_kind="work-product-component--Activity:1.2.0",
            records_total=total,
            records_synced=synced,
            time_span=time_span,
            layered_list=layered,
            turn_rows=turn_rows,
            key_evidence=key_evidence,
            search_query=search_query,
            adme_base_url=aws_edi_base_url,
        )

    def _extract_messages(self, conversation_id: str) -> List[ReportMessage]:
        """Extract messages with text and images from stored content_json."""
        msg_records = self._store.get_messages(conversation_id)
        messages: List[ReportMessage] = []

        for rec in msg_records:
            try:
                blocks = json.loads(rec.content_json)
            except (json.JSONDecodeError, TypeError):
                blocks = []

            text_parts: List[str] = []
            images: List[ReportImage] = []
            img_index = 0

            for block in blocks:
                if not isinstance(block, dict):
                    continue
                block_type = block.get("type")

                if block_type == "text":
                    text_parts.append(block.get("text", ""))
                elif block_type == "image":
                    source = block.get("source", {})
                    if source.get("type") == "base64":
                        try:
                            raw_bytes = base64.b64decode(source.get("data", ""))
                            media_type = source.get("media_type", "image/png")
                            img_index += 1
                            caption = f"Figure {img_index}"
                            images.append(ReportImage(
                                data=raw_bytes,
                                media_type=media_type,
                                caption=caption,
                            ))
                        except Exception as e:
                            logger.warning(f"Failed to decode image: {e}")

            messages.append(ReportMessage(
                role=rec.role,
                text="\n".join(text_parts),
                images=images,
                model=rec.model,
                timestamp=rec.created_at,
            ))

        return messages

    def _extract_lineage(self, conversation_id: str) -> tuple:
        """Extract lineage nodes and edges from ValidationWrapper."""
        lineage_data = self._validation_wrapper.get_lineage_data(conversation_id)
        if not lineage_data:
            return [], []

        nodes = []
        for n in lineage_data.get("nodes", []):
            nodes.append(EvidenceNode(
                id=n["id"],
                name=n.get("name", ""),
                template_id=n.get("template_id", ""),
                evidence_group=n.get("evidence_group", ""),
                belief=n.get("belief"),
                plausibility=n.get("plausibility"),
                conflict_k=n.get("conflict_k"),
                status=n.get("status", "completed"),
                compute_tier=n.get("compute_tier", "local"),
                extracted_stats=n.get("extracted_stats"),
                diagnostics=n.get("diagnostics"),
                validation_rules=n.get("validation_rules"),
                parent_ids=n.get("parent_ids", []),
            ))

        edges = lineage_data.get("edges", [])
        return nodes, edges

    # Structural templates are pipeline steps, not user-initiated evidence.
    _STRUCTURAL_TEMPLATES = frozenset({
        "interpretation", "validation", "remediation", "confidence_score",
    })

    def _build_summary(self, nodes: List[EvidenceNode], lineage_data: Dict) -> ReportSummary:
        """Build summary metrics from lineage data."""
        summary_data = lineage_data.get("summary", {})

        # Filter out structural pipeline nodes — only show actual evidence
        evidence_nodes = [
            n for n in nodes
            if n.template_id not in self._STRUCTURAL_TEMPLATES
        ]
        evidence_types = sorted({n.template_id for n in evidence_nodes if n.template_id})

        # Plain-language names for evidence types
        plain_evidence_types = sorted({
            template_plain_name(n.template_id) for n in evidence_nodes if n.template_id
        })

        # Group by category (Seismic Data: 12, Well Data: 4, ...)
        cat_counter = Counter(
            template_category(n.template_id) for n in evidence_nodes if n.template_id
        )
        # Sort: highest count first
        evidence_by_category = dict(cat_counter.most_common())

        # Conflict badge — plain-language label
        k = summary_data.get("conflict_k") or 0.0
        badge_data = summary_data.get("conflict_badge") or conflict_badge(k)
        conflict_label = badge_data.get("label", "")
        conflict_level = badge_data.get("level", "green")
        conflict_detail_str = badge_data.get("detail")

        # Ignorance — audience-facing label
        ignorance = summary_data.get("ignorance") or 0.0
        ignorance_pct = round(ignorance * 100)
        if ignorance_pct <= 5:
            ignorance_label = "Well-constrained"
        elif ignorance_pct <= 15:
            ignorance_label = f"{ignorance_pct}% could change with more data"
        else:
            ignorance_label = f"{ignorance_pct}% could change with more data"

        # Remediation indicator
        rem_count = summary_data.get("remediation_count", 0)
        rem_data = remediation_indicator(rem_count)
        remediation_label = rem_data["label"] if rem_data["visible"] else "None needed"

        # Recommendations — add projected range
        recs = summary_data.get("recommendations", [])
        belief = summary_data.get("belief")
        plausibility = summary_data.get("plausibility")
        for rec in recs:
            boost = rec.get("expected_boost", 0)
            if belief is not None and boost:
                proj_lo = min(belief + boost / 100.0, 0.99)
                proj_hi = min(plausibility + boost / 100.0, 0.99) if plausibility else proj_lo
                rec["projected_range"] = f"{proj_lo * 100:.0f}%–{proj_hi * 100:.0f}%"

        return ReportSummary(
            node_count=len(evidence_nodes),
            edge_count=summary_data.get("edge_count", 0),
            belief=summary_data.get("belief"),
            plausibility=summary_data.get("plausibility"),
            conflict_k=summary_data.get("conflict_k"),
            ignorance=summary_data.get("ignorance"),
            remediation_count=rem_count,
            evidence_types=evidence_types,
            recommendations=recs,
            plain_evidence_types=plain_evidence_types,
            evidence_by_category=evidence_by_category,
            conflict_label=conflict_label,
            conflict_level=conflict_level,
            conflict_detail=conflict_detail_str,
            ignorance_label=ignorance_label,
            remediation_label=remediation_label,
        )


# ---------------------------------------------------------------------------
# Report Renderer (HTML template → PDF via WeasyPrint)
# ---------------------------------------------------------------------------

_EVIDENCE_GROUP_COLORS = {
    "metadata": "#9e9e9e",
    "seismic_view": "#2196f3",
    "seismic_attribute": "#1565c0",
    "well_data": "#4caf50",
    "interpretation": "#ff9800",
    "validation": "#607d8b",
    "confidence": "#795548",
}


class ReportRenderer:
    """Renders ReportData to PDF using Jinja2 HTML templates + WeasyPrint.

    Template-driven only. No LLM calls. No content generation.
    """

    def __init__(self, template_dir: Optional[str] = None):
        from pathlib import Path
        if template_dir is None:
            template_dir = str(Path(__file__).parent / "templates")
        self._template_dir = template_dir

    def render(self, data: ReportData) -> bytes:
        """Render ReportData to PDF bytes."""
        from weasyprint import HTML

        html_str = self.render_html(data)
        pdf_bytes = HTML(string=html_str).write_pdf()
        return pdf_bytes

    @staticmethod
    def _markdown_to_html(text: str) -> str:
        """Convert markdown text to HTML.

        Used for Claude's validated responses which contain markdown formatting.
        The result is marked safe in Jinja2 since it originates from our own
        validated pipeline, not from untrusted user input.
        """
        import markdown as md

        return md.markdown(
            text,
            extensions=["tables", "fenced_code", "nl2br"],
        )

    def render_html(self, data: ReportData) -> str:
        """Render ReportData to HTML string (intermediate step before PDF)."""
        from jinja2 import Environment, FileSystemLoader
        from markupsafe import Markup

        env = Environment(
            loader=FileSystemLoader(self._template_dir),
            autoescape=True,
        )
        template = env.get_template("report.html")

        # Prepare image data for template (base64 encode for embedding)
        messages_for_template = []
        for msg in data.messages:
            images_for_template = []
            for img in msg.images:
                images_for_template.append({
                    "data_b64": Markup(base64.b64encode(img.data).decode("ascii")),
                    "media_type": img.media_type,
                    "caption": img.caption,
                })
            # Convert markdown → HTML for assistant responses
            text_html = Markup(self._markdown_to_html(msg.text)) if msg.role == "assistant" else msg.text
            messages_for_template.append({
                "role": msg.role,
                "text": text_html,
                "images": images_for_template,
                "model": msg.model,
                "timestamp": msg.timestamp,
            })

        # Render DAG visualization
        dag_image_b64 = None
        dag_png = self.render_dag(data)
        if dag_png:
            dag_image_b64 = base64.b64encode(dag_png).decode("ascii")

        return template.render(
            title=data.title,
            conversation_id=data.conversation_id,
            created_at=data.created_at,
            updated_at=data.updated_at,
            messages=messages_for_template,
            evidence_nodes=data.evidence_nodes,
            edges=data.edges,
            summary=data.summary,
            model_name=data.model_name,
            total_token_input=data.total_token_input,
            total_token_output=data.total_token_output,
            dag_image_b64=dag_image_b64,
            osdu_lineage=data.osdu_lineage,
        )

    def render_dag(self, data: ReportData) -> Optional[bytes]:
        """Render lineage DAG as PNG bytes using Graphviz via pydot.

        Returns None if no nodes or if graphviz is not available.
        """
        if not data.evidence_nodes:
            return None

        try:
            import pydot

            graph = pydot.Dot(
                graph_type="digraph",
                rankdir="TB",
                bgcolor="white",
                fontname="Helvetica",
            )
            graph.set_node_defaults(
                shape="box",
                style="rounded,filled",
                fontname="Helvetica",
                fontsize="10",
            )

            for node in data.evidence_nodes:
                color = _EVIDENCE_GROUP_COLORS.get(node.evidence_group, "#e0e0e0")
                label = node.name
                if node.belief is not None:
                    label += f"\\nBel: {node.belief * 100:.0f}%"
                graph.add_node(pydot.Node(
                    node.id,
                    label=label,
                    fillcolor=color,
                    fontcolor="white" if color.startswith("#1") or color.startswith("#2") else "#222",
                ))

            for edge in data.edges:
                graph.add_edge(pydot.Edge(
                    edge["parent_id"],
                    edge["child_id"],
                ))

            png_bytes = graph.create_png()
            return png_bytes

        except Exception as e:
            logger.warning(f"DAG rendering failed: {e}")
            return None
