"""
Validation Wrapper for VDS Explorer Backend

Integrates VERITY validation into the conversational UI, replacing SeismicCop.
Falls back to SeismicCop if VERITY imports fail.
"""

import sys
import logging
import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List

logger = logging.getLogger("validation-wrapper")

# --- Import VERITY integration layer ---
# Add project root to path for verity imports
_project_root = Path(__file__).parent.parent.parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

try:
    from verity.integration.chat_interceptor import ChatInterceptor
    from verity.integration.validation_pipeline import ValidationPipeline, VerityResult
    from verity.integration.remediation import RemediationLoop
    from verity.persistence.sqlite_store import SQLiteStore
    from verity.persistence.store import SessionSummary
    from verity.core.ui_mapping import (
        conflict_badge,
        disbelief_indicator,
        compute_recommendations,
        validation_display,
        remediation_indicator,
        template_plain_name,
        template_category,
    )
    VERITY_AVAILABLE = True
except ImportError as e:
    logger.warning(f"VERITY validation not available: {e}")
    VERITY_AVAILABLE = False

# --- Fallback: SeismicCop ---
src_path = Path(__file__).parent.parent.parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

try:
    from seismic_cop import SeismicCop, SeismicCopReport, format_validation_report
    SEISMIC_COP_AVAILABLE = True
except ImportError as e:
    logger.warning(f"Seismic Cop validation not available: {e}")
    SEISMIC_COP_AVAILABLE = False
    SeismicCopReport = Any  # type: ignore

VALIDATION_AVAILABLE = VERITY_AVAILABLE or SEISMIC_COP_AVAILABLE


class ValidationWrapper:
    """Wrapper for applying VERITY validation to Claude responses.

    Falls back to SeismicCop if VERITY is not available.
    """

    def __init__(self):
        self._verity_interceptor: Optional[ChatInterceptor] = None
        self._verity_pipeline: Optional[ValidationPipeline] = None
        self._verity_remediation: Optional[RemediationLoop] = None
        self._verity_store: Optional[Any] = None
        self._cop = None

        if VERITY_AVAILABLE:
            # Initialize SQLite persistence
            try:
                verity_db_dir = Path.home() / ".verity"
                verity_db_dir.mkdir(parents=True, exist_ok=True)
                self._verity_store = SQLiteStore(str(verity_db_dir / "sessions.db"))
                logger.info(f"VERITY SQLite store initialized: {verity_db_dir / 'sessions.db'}")
            except Exception as e:
                logger.warning(f"VERITY SQLite store failed, using in-memory: {e}")
                self._verity_store = None

            # Wire OSDU Activity Sync if ActivityManager is available and sync is enabled
            sync_adapter = None
            try:
                from .settings_store import get_settings_store
                sync_enabled = get_settings_store().get_activity_sync_enabled()
                if sync_enabled:
                    from .osdu_activity import get_activity_manager
                    manager = get_activity_manager()
                    if manager is not None:
                        from .osdu_activity_sync import OSDUActivitySync
                        sync_adapter = OSDUActivitySync(activity_manager=manager)
                        logger.info("OSDU Activity Sync adapter initialized")
                    else:
                        logger.info("OSDU Activity Sync skipped: no ActivityManager")
                else:
                    logger.info("OSDU Activity Sync disabled by setting")
            except Exception as e:
                logger.warning(f"OSDU Activity Sync init failed (non-fatal): {e}")

            self._verity_interceptor = ChatInterceptor(store=self._verity_store, sync_adapter=sync_adapter)

            # Load operator-configured thresholds from settings store
            threshold_config = None
            try:
                from .settings_store import get_settings_store
                threshold_config = get_settings_store().get_threshold_config()
                logger.info("Loaded VERITY thresholds from settings store")
            except Exception as e:
                logger.warning(f"Could not load thresholds from settings: {e}, using SDD defaults")

            # Wire a RuleEngine that reads rule enable/disable overrides from
            # the settings store on every evaluation (hot-reload — no restart
            # needed for toggles made mid-session).
            from verity.core.rule_engine import RuleEngine

            def _rule_overrides_provider() -> Dict[str, bool]:
                try:
                    from .settings_store import get_settings_store
                    return get_settings_store().get_rule_overrides()
                except Exception:
                    return {}

            rule_engine = RuleEngine(enabled_provider=_rule_overrides_provider)
            self._verity_pipeline = ValidationPipeline(
                rule_engine=rule_engine,
                config=threshold_config,
            )
            self._verity_remediation = RemediationLoop()
            logger.info("ValidationWrapper initialized with VERITY engine")
        elif SEISMIC_COP_AVAILABLE:
            self._cop = SeismicCop()
            logger.info("ValidationWrapper initialized with SeismicCop fallback")
        else:
            logger.warning("No validation system available")

    @property
    def cop(self):
        """Backward-compatible property for SeismicCop availability checks."""
        if VERITY_AVAILABLE:
            return self._verity_pipeline  # truthy when VERITY is active
        return self._cop

    def reset_session(self, session_id: str) -> None:
        """Reset the VERITY DAG for a session, starting fresh."""
        if self._verity_interceptor is not None:
            self._verity_interceptor.reset_session(session_id)
            logger.info(f"VERITY session '{session_id}' reset")

    def clear_all_sessions(self) -> None:
        """Clear all VERITY session DAGs."""
        if self._verity_interceptor is not None:
            self._verity_interceptor.clear_all_sessions()
            logger.info("All VERITY sessions cleared")

    def on_tool_call(
        self,
        tool_name: str,
        tool_input: dict,
        tool_result: Any,
        session_id: str = "default",
    ) -> Optional[Dict[str, Any]]:
        """Intercept a tool call for VERITY DAG building.

        Called from chat.py after each tool result is stored.
        Returns a serializable dict of the created ActivityInstance node,
        or None if VERITY is not available or interception fails.
        """
        if self._verity_interceptor is not None:
            try:
                ai = self._verity_interceptor.on_tool_call(
                    tool_name, tool_input, tool_result, session_id,
                )
                if ai is not None:
                    return self._activity_instance_to_dict(ai, session_id)
            except Exception as e:
                logger.error(f"VERITY tool interception error: {e}", exc_info=True)
        return None

    def _activity_instance_to_dict(self, ai, session_id: str) -> Dict[str, Any]:
        """Serialize an ActivityInstance to a dict matching the LineageNode type."""
        dag = self._verity_interceptor.get_dag(session_id)
        # Use propagated belief from DAG walk
        try:
            propagated = dag.compute_combined_belief(ai.id)
            belief = propagated["belief"]
            plausibility = propagated["plausibility"]
            conflict_k = propagated.get("conflict_k", 0.0)
        except (KeyError, ValueError):
            belief = ai.belief
            plausibility = ai.plausibility
            conflict_k = ai.conflict_k

        return self._sanitize_floats({
            "id": ai.id,
            "name": ai.name,
            "template_id": ai.template_id,
            "parent_ids": list(ai.parent_ids),
            "belief": belief,
            "plausibility": plausibility,
            "conflict_k": conflict_k,
            "evidence_group": ai.evidence_group,
            "status": ai.status,
            "session_id": ai.session_id,
            "plain_name": template_plain_name(ai.template_id),
            "category": template_category(ai.template_id),
            "compute_tier": ai.compute_tier,
            "diagnostics": ai.parameters.get("_diagnostics"),
            "extracted_stats": ai.parameters.get("_extracted_stats"),
        })

    # Interpretive language patterns — phrases that signal Claude is making
    # a geological claim rather than just displaying data.
    _INTERPRETIVE_PATTERNS = [
        "suggests", "indicates", "consistent with", "evidence of",
        "likely", "appears to be", "interpreted as", "correlates with",
        "anomaly", "anomalous", "fault", "fracture", "gas sand",
        "hydrocarbon", "fluid contact", "unconformity", "pinch-out",
        "good correlation", "poor correlation", "high confidence",
        "low confidence", "significant", "characteristic of",
        "bright spot", "dim spot", "flat spot",
    ]

    def should_validate(self, response_text: str, tool_outputs: Dict[str, Any]) -> bool:
        if not VALIDATION_AVAILABLE:
            return False
        if not response_text or not response_text.strip():
            return False

        if VERITY_AVAILABLE:
            # Intent-based gating: check tool types + interpretive language.
            # Only validate when Claude is making interpretive claims.
            from verity.integration.chat_interceptor import get_tool_intent

            # Option 1: Did any analysis tools fire?
            has_analysis_tools = any(
                get_tool_intent(name) == "analysis"
                for name in tool_outputs.keys()
            )

            # Option 2: Does the response contain interpretive language?
            text_lower = response_text.lower()
            has_interpretive_language = any(
                phrase in text_lower
                for phrase in self._INTERPRETIVE_PATTERNS
            )

            return has_analysis_tools or has_interpretive_language

        # SeismicCop fallback (legacy — uses old keyword approach)
        has_validation_metadata = any(
            isinstance(output, dict) and "_seismic_cop_validation" in output
            for output in tool_outputs.values()
        )
        seismic_keywords = [
            "survey", "inline", "crossline", "amplitude", "seismic",
            "crs", "epsg", "vds", "statistics", "min", "max", "mean"
        ]
        mentions_seismic = any(kw in response_text.lower() for kw in seismic_keywords)
        return has_validation_metadata or (tool_outputs and mentions_seismic)

    def validate_response(
        self,
        response_text: str,
        tool_outputs: Optional[Dict[str, Any]] = None,
        context: Optional[str] = None,
        session_id: str = "default",
        model_name: Optional[str] = None,
        is_remediation: bool = False,
    ) -> Dict[str, Any]:
        """Validate a Claude response.

        Returns dict with: validated, approved, validated_text, and VERITY-specific fields.
        """
        # --- VERITY path ---
        # Runs on every turn (discovery or interpretation) so each user question
        # gets its lineage anchor (operator_query root + interp/val/conf nodes).
        # should_validate() is only used to gate the legacy SeismicCop path.
        if VERITY_AVAILABLE and self._verity_pipeline and self._verity_interceptor:
            if not response_text or not response_text.strip():
                return {
                    "validated": False, "approved": True, "report": None,
                    "validated_text": response_text,
                    "reason": "Empty response",
                }
            return self._validate_with_verity(
                response_text, session_id,
                trigger_query=context, model_name=model_name,
                is_remediation=is_remediation,
            )

        # --- SeismicCop fallback (only when VERITY isn't available) ---
        if not self.should_validate(response_text, tool_outputs or {}):
            return {
                "validated": False,
                "approved": True,
                "report": None,
                "validated_text": response_text,
                "reason": "Validation not applicable",
            }
        if self._cop is not None:
            return self._validate_with_seismic_cop(response_text, tool_outputs or {}, context)

        return {
            "validated": False,
            "approved": True,
            "report": None,
            "validated_text": response_text,
            "reason": "No validation engine available",
        }

    def _validate_with_verity(
        self, response_text: str, session_id: str,
        trigger_query: Optional[str] = None,
        model_name: Optional[str] = None,
        is_remediation: bool = False,
    ) -> Dict[str, Any]:
        """Run VERITY validation pipeline."""
        try:
            result: VerityResult = self._verity_pipeline.validate(
                response_text, self._verity_interceptor, session_id,
                trigger_query=trigger_query, model_name=model_name,
                is_remediation=is_remediation,
            )

            validated_text = response_text + result.footer_text

            logger.info(
                f"VERITY validation: Bel={result.belief:.1%}, "
                f"Pl={result.plausibility:.1%}, K={result.conflict_k:.3f}, "
                f"block={result.should_block}, nodes={result.dag_node_count}"
            )

            # Persist session summary
            if self._verity_store is not None:
                try:
                    from datetime import datetime, UTC
                    summary = SessionSummary(
                        session_id=session_id,
                        user_query=None,
                        final_belief=result.belief,
                        final_plausibility=result.plausibility,
                        final_conflict_k=result.conflict_k,
                        node_count=result.dag_node_count,
                        remediation_count=result.remediation_count,
                        created_at=datetime.now(UTC),
                    )
                    self._verity_store.save_session_summary(summary)
                except Exception as e:
                    logger.error(f"VERITY session summary save failed: {e}")

            return {
                "validated": True,
                "approved": not result.should_block,
                "report": result,
                "validated_text": validated_text,
                "verdict": "BLOCKED" if result.should_block else "APPROVED",
                "summary": {
                    "belief": result.belief,
                    "plausibility": result.plausibility,
                    "conflict_k": result.conflict_k,
                    "ignorance": result.ignorance,
                    "dag_nodes": result.dag_node_count,
                    "remediation_count": result.remediation_count,
                },
                # VERITY-specific fields
                "verity": {
                    "belief": result.belief,
                    "plausibility": result.plausibility,
                    "conflict_k": result.conflict_k,
                    "ignorance": result.ignorance,
                    "should_block": result.should_block,
                    "footer_text": result.footer_text,
                },
            }

        except Exception as e:
            logger.error(f"VERITY validation error: {e}", exc_info=True)
            return {
                "validated": False,
                "approved": True,
                "report": None,
                "validated_text": response_text,
                "error": str(e),
            }

    def _validate_with_seismic_cop(
        self, response_text: str, tool_outputs: Dict[str, Any], context: Optional[str],
    ) -> Dict[str, Any]:
        """Fallback: run SeismicCop validation."""
        try:
            metadata = self._extract_seismic_cop_metadata(tool_outputs)

            report = self._cop.validate_response(
                response_text=response_text,
                tool_outputs=tool_outputs,
                survey_metadata=metadata["survey_metadata"],
                vds_crs_metadata=metadata["vds_crs_metadata"],
                context=context,
            )

            validated_text = self._append_seismic_cop_footer(response_text, report)

            return {
                "validated": True,
                "approved": report.overall_verdict in ["APPROVED", "WARNING"],
                "report": report,
                "validated_text": validated_text,
                "verdict": report.overall_verdict,
                "summary": {
                    "total_checks": report.total_checks,
                    "passed": report.passed,
                    "failed": report.failed,
                    "warnings": report.warnings,
                },
            }

        except Exception as e:
            logger.error(f"SeismicCop validation error: {e}", exc_info=True)
            return {
                "validated": False,
                "approved": True,
                "report": None,
                "validated_text": response_text,
                "error": str(e),
            }

    def _extract_seismic_cop_metadata(self, tool_outputs: Dict[str, Any]) -> Dict[str, Any]:
        metadata = {"vds_crs_metadata": None, "survey_metadata": None}
        for tool_name, output in tool_outputs.items():
            if not isinstance(output, dict):
                continue
            if "_seismic_cop_validation" in output:
                val_meta = output["_seismic_cop_validation"]
                if not metadata["vds_crs_metadata"] and val_meta.get("vds_crs_metadata"):
                    metadata["vds_crs_metadata"] = val_meta["vds_crs_metadata"]
                if not metadata["survey_metadata"] and val_meta.get("survey_metadata"):
                    metadata["survey_metadata"] = val_meta["survey_metadata"]
        return metadata

    def _append_seismic_cop_footer(self, response_text: str, report) -> str:
        footer = "\n\n---\n\n## Validation Report\n\n"
        if report.overall_verdict == "APPROVED":
            footer += f"✅ **APPROVED** • {report.passed} passed • {report.failed} failed • {report.warnings} warnings\n\n"
        elif report.overall_verdict == "WARNING":
            footer += f"⚠️ **WARNING** • {report.passed} passed • {report.failed} failed • {report.warnings} warnings\n\n"
        else:
            footer += f"❌ **REJECTED** • {report.passed} passed • {report.failed} failed • {report.warnings} warnings\n\n"
        return response_text + footer

    @staticmethod
    def _sanitize_floats(obj):
        """Replace inf/nan floats with None for JSON serialization."""
        import math
        if isinstance(obj, float):
            if math.isinf(obj) or math.isnan(obj):
                return None
            return obj
        if isinstance(obj, dict):
            return {k: ValidationWrapper._sanitize_floats(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [ValidationWrapper._sanitize_floats(v) for v in obj]
        return obj

    def get_lineage_summary(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Get a lightweight lineage summary for SSE streaming.

        Returns just the summary metrics without full node serialization.
        """
        if not self._verity_interceptor:
            return None

        dag = self._verity_interceptor.get_dag(session_id)
        if dag.node_count == 0:
            return None

        summary_data: Dict[str, Any] = {
            "node_count": dag.node_count,
            "edge_count": dag.edge_count,
        }

        leaves = dag.get_leaves()
        if leaves:
            belief_result = dag.compute_combined_belief(leaves[-1].id)
            summary_data.update({
                "belief": belief_result["belief"],
                "plausibility": belief_result["plausibility"],
                "conflict_k": belief_result["conflict_k"],
                "ignorance": belief_result["ignorance"],
            })

        return self._sanitize_floats(summary_data)

    def get_lineage_data(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Get lineage DAG data for a session, suitable for JSON API response."""
        if not self._verity_interceptor:
            return None

        dag = self._verity_interceptor.get_dag(session_id)
        if dag.node_count == 0:
            return None

        nodes = []
        edges = []
        present_evidence_groups = set()
        present_templates = set()
        for node in dag.topological_sort():
            summary = self._sanitize_floats(node.to_summary_dict())
            # Override raw node mass with propagated belief from DAG walk.
            # The raw mass (node.belief = mass.m_h) doesn't account for
            # sequential propagation — interpretation nodes show their own
            # mass instead of the evidence-bounded value. Computing per-node
            # gives the honest, propagated belief at each point in the DAG.
            try:
                propagated = dag.compute_combined_belief(node.id)
                summary["belief"] = propagated["belief"]
                summary["plausibility"] = propagated["plausibility"]
                summary["conflict_k"] = propagated.get("conflict_k", 0.0)
            except (KeyError, ValueError):
                pass  # keep raw values if computation fails
            summary = self._sanitize_floats(summary)
            # Include diagnostics for the lineage panel
            summary["diagnostics"] = self._sanitize_floats(node.parameters.get("_diagnostics"))
            summary["extracted_stats"] = self._sanitize_floats(node.parameters.get("_extracted_stats"))
            # Per-node validation rule detail (populated for interpretation nodes).
            # Used by the report generator to show "what the validator flagged"
            # under each assistant message.
            rules_out = []
            if node.validation and node.validation.rules_evaluated:
                for r in node.validation.rules_evaluated:
                    rules_out.append({
                        "rule_id": r.rule_id,
                        "passed": r.passed,
                        "message": r.message,
                        "tier": r.enforcement_tier,
                        "source": r.source,
                        "source_url": r.source_url,
                    })
            summary["validation_rules"] = rules_out
            # Phase 6: plain-language UI mapping fields
            summary["plain_name"] = template_plain_name(node.template_id)
            summary["category"] = template_category(node.template_id)
            summary["compute_tier"] = node.compute_tier
            nodes.append(summary)
            present_evidence_groups.add(node.evidence_group)
            present_templates.add(node.template_id)

        # Build edges from parent_ids
        for node in dag.topological_sort():
            for pid in node.parent_ids:
                try:
                    dag.get_node(pid)  # verify parent exists in this DAG
                    edges.append({"parent_id": pid, "child_id": node.id})
                except KeyError:
                    pass

        # Compute summary from leaf node
        leaves = dag.get_leaves()
        summary_data = {
            "node_count": dag.node_count,
            "edge_count": dag.edge_count,
        }
        if leaves:
            belief_result = dag.compute_combined_belief(leaves[-1].id)
            summary_data.update({
                "belief": belief_result["belief"],
                "plausibility": belief_result["plausibility"],
                "conflict_k": belief_result["conflict_k"],
                "ignorance": belief_result["ignorance"],
                "hops": belief_result["hops"],
                "remediation_count": belief_result["remediation_count"],
            })

        # Phase 6: UI mapping fields on summary
        k = summary_data.get("conflict_k", 0.0)
        bel = summary_data.get("belief", 0.0)
        plaus = summary_data.get("plausibility", 0.0)
        m_not_h = 1.0 - plaus if plaus is not None else 0.0
        rem_count = summary_data.get("remediation_count", 0)

        conflict_det = belief_result.get("conflict_detail") if leaves else None
        summary_data["conflict_badge"] = conflict_badge(k, conflict_det)
        summary_data["disbelief"] = disbelief_indicator(m_not_h)
        summary_data["remediation"] = remediation_indicator(rem_count)
        summary_data["recommendations"] = compute_recommendations(
            present_evidence_groups, present_templates, current_belief=bel,
        )

        return {
            "session_id": session_id,
            "nodes": nodes,
            "edges": edges,
            "summary": summary_data,
        }

    def get_osdu_activity_data(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Get OSDU Activity sync data for a session, suitable for the OSDU tab."""
        if not self._verity_interceptor:
            return None

        dag = self._verity_interceptor.get_dag(session_id)
        if dag.node_count == 0:
            return None

        sync_adapter = self._verity_interceptor._sync_adapter
        sync_enabled = sync_adapter is not None

        # Get OSDU settings for deep link URL construction
        osdu_base_url = ""
        try:
            from .settings_store import get_settings_store
            osdu_base_url = get_settings_store().get_osdu_url()
        except Exception:
            pass

        # Categorize node types for filtering
        _TOOL_EVIDENCE_TEMPLATES = {
            "metadata_query", "seismic_extraction", "amplitude_analysis",
            "snr_computation", "coherence_check", "spatial_analysis",
            "spectral_decomposition", "rms_amplitude", "instantaneous_attributes",
            "log_extraction", "formation_pick", "well_seismic_tie",
        }
        _AI_VALIDATION_TEMPLATES = {"interpretation", "remediation"}
        _SCORING_TEMPLATES = {"validation", "confidence_score"}
        _OPERATOR_TEMPLATES = {"operator_query"}

        nodes = []
        for node in dag.topological_sort():
            osdu_record_id = None
            osdu_url = None
            sync_status = "pending"
            sync_error: Optional[str] = None

            if sync_adapter is not None:
                from .osdu_activity_sync import OSDUActivitySync
                if isinstance(sync_adapter, OSDUActivitySync):
                    osdu_record_id = sync_adapter.get_osdu_id(node.id)
                    if osdu_record_id:
                        sync_status = "synced"
                        if osdu_base_url:
                            osdu_url = f"{osdu_base_url}/api/storage/v2/records/{osdu_record_id}"
                    else:
                        failure = self._verity_interceptor.get_sync_failure(node.id)
                        if failure:
                            sync_status = "failed"
                            sync_error = failure
                        else:
                            sync_status = "pending"
            else:
                sync_status = "disabled"

            # Categorize
            if node.template_id in _OPERATOR_TEMPLATES:
                category = "operator"
            elif node.template_id in _AI_VALIDATION_TEMPLATES:
                category = "ai_validation"
            elif node.template_id in _SCORING_TEMPLATES:
                category = "scoring"
            else:
                category = "tool_evidence"

            # Provenance: What, Who, Inputs/Outputs, Why
            description = node.parameters.get("description", node.name)
            actor = node.parameters.get("actor", "unknown")
            trigger_query = node.parameters.get("trigger_query")

            input_refs_data = [r.to_dict() for r in node.input_refs]
            output_refs_data = [r.to_dict() for r in node.output_refs]

            # Build VERITY extension summary
            verity_ext = {
                "mass_function": node.mass.to_dict(),
                "belief": node.belief,
                "plausibility": node.plausibility,
                "conflict_k": node.conflict_k,
                "validation_tier": node.validation.overall_tier,
                "session_id": node.session_id,
                "evidence_group": node.evidence_group,
                "status": node.status,
            }

            # Validation rule details (for expandable display)
            validation_rules = []
            if node.validation.rules_evaluated:
                for r in node.validation.rules_evaluated:
                    validation_rules.append({
                        "rule_id": r.rule_id,
                        "passed": r.passed,
                        "message": r.message,
                        "tier": r.enforcement_tier,
                        "source": r.source,
                        "source_url": r.source_url,
                    })

            # Map parent IDs to OSDU IDs
            parent_osdu_ids = []
            if sync_adapter is not None and isinstance(sync_adapter, OSDUActivitySync):
                for pid in node.parent_ids:
                    osdu_pid = sync_adapter.get_osdu_id(pid)
                    if osdu_pid:
                        parent_osdu_ids.append(osdu_pid)

            nodes.append({
                "verity_id": node.id,
                "osdu_record_id": osdu_record_id,
                "sync_status": sync_status,
                "sync_error": sync_error,
                "name": node.name,
                "template_id": node.template_id,
                "osdu_url": osdu_url,
                "parent_osdu_ids": parent_osdu_ids,
                "verity_extension": verity_ext,
                # Provenance dimensions
                "category": category,
                "description": description,
                "actor": actor,
                "operator": node.parameters.get("operator"),
                "model_name": node.parameters.get("model_name"),
                "trigger_query": trigger_query,
                "input_refs": input_refs_data,
                "output_refs": output_refs_data,
                "compute_tier": node.compute_tier,
                "evidence_group": node.evidence_group,
                "timestamp": node.timestamp_start.isoformat() if node.timestamp_start else None,
                "validation_rules": validation_rules,
                "extracted_stats": node.parameters.get("_extracted_stats"),
            })

        return {
            "sync_enabled": sync_enabled,
            "osdu_base_url": osdu_base_url,
            "nodes": nodes,
        }

    async def validate_response_async(
        self,
        response_text: str,
        tool_outputs: Optional[Dict[str, Any]] = None,
        context: Optional[str] = None,
        session_id: str = "default",
    ) -> Dict[str, Any]:
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: self.validate_response(response_text, tool_outputs, context, session_id),
        )
        return result


# Singleton instance
_validation_wrapper: Optional[ValidationWrapper] = None


def get_validation_wrapper() -> ValidationWrapper:
    """Get singleton ValidationWrapper instance"""
    global _validation_wrapper
    if _validation_wrapper is None:
        _validation_wrapper = ValidationWrapper()
    return _validation_wrapper


def validate_claude_response(
    response_text: str,
    tool_outputs: Optional[Dict[str, Any]] = None,
    context: Optional[str] = None,
) -> Dict[str, Any]:
    """Convenience function to validate a Claude response."""
    wrapper = get_validation_wrapper()
    return wrapper.validate_response(response_text, tool_outputs, context)
