"""Tests for validation rule enable/disable backend plumbing.

Covers:
- SettingsStore rule override roundtrip (set / get / reset)
- RuleEngine filtering by enabled_provider
- GET/PUT/reset /api/settings/validation-rules endpoints
"""

import os
import sys
import pytest
from fastapi.testclient import TestClient

_BACKEND_PATH = os.path.join(os.path.dirname(__file__), '..')
sys.path.insert(0, os.path.abspath(_BACKEND_PATH))


@pytest.fixture
def client():
    from app.main import app
    return TestClient(app)


class TestSettingsStoreRuleOverrides:
    def test_empty_by_default(self):
        from app.settings_store import get_settings_store
        store = get_settings_store()
        store.reset_rule_overrides()
        assert store.get_rule_overrides() == {}

    def test_roundtrip_set_and_get(self):
        from app.settings_store import get_settings_store
        store = get_settings_store()
        store.reset_rule_overrides()
        store.set_rule_overrides({"VR-C01": False, "VR-W03": False})
        got = store.get_rule_overrides()
        assert got == {"VR-C01": False, "VR-W03": False}
        store.reset_rule_overrides()

    def test_partial_update_preserves_existing(self):
        from app.settings_store import get_settings_store
        store = get_settings_store()
        store.reset_rule_overrides()
        store.set_rule_overrides({"VR-C01": False})
        store.set_rule_overrides({"VR-W03": True})
        got = store.get_rule_overrides()
        assert got == {"VR-C01": False, "VR-W03": True}
        store.reset_rule_overrides()

    def test_reset_clears_overrides(self):
        from app.settings_store import get_settings_store
        store = get_settings_store()
        store.set_rule_overrides({"VR-C01": False})
        store.reset_rule_overrides()
        assert store.get_rule_overrides() == {}


class TestRuleEngineRespectsProvider:
    def test_default_behavior_runs_all_default_enabled(self):
        from verity.core.rule_engine import RuleEngine
        engine = RuleEngine()
        result = engine.evaluate("simple", {"tool_calls_made": []})
        # 9 MVP rules + VR-W21 (well-tie substitution) = 10 default-enabled
        assert len(result.rules_evaluated) == 10

    def test_provider_can_disable_rule(self):
        from verity.core.rule_engine import RuleEngine
        engine = RuleEngine(enabled_provider=lambda: {"VR-C01": False})
        result = engine.evaluate("simple", {"tool_calls_made": []})
        rule_ids = [r.rule_id for r in result.rules_evaluated]
        assert "VR-C01" not in rule_ids
        assert len(result.rules_evaluated) == 9

    def test_provider_called_every_evaluation(self):
        """Overrides are hot-reloaded — changing mid-session takes effect."""
        from verity.core.rule_engine import RuleEngine
        state = {"disabled": set()}
        engine = RuleEngine(
            enabled_provider=lambda: {rid: False for rid in state["disabled"]},
        )

        result1 = engine.evaluate("x", {"tool_calls_made": []})
        assert len(result1.rules_evaluated) == 10

        state["disabled"] = {"VR-W01", "VR-W02"}
        result2 = engine.evaluate("x", {"tool_calls_made": []})
        assert len(result2.rules_evaluated) == 8


class TestWellTieSubstitutionRule:
    """VR-W21 surfaces when a tie uses logs from a neighbor well."""

    def test_passes_when_no_tie_claim(self):
        from verity.core.rule_engine import _eval_vr_w21
        passed, msg = _eval_vr_w21("Amplitude anomaly at the Hugin reservoir.", {})
        assert passed is True

    def test_passes_when_tie_without_named_source_or_substitution(self):
        """Tie text without naming a log source or substitution terms passes."""
        from verity.core.rule_engine import _eval_vr_w21
        passed, _ = _eval_vr_w21(
            "Well-seismic tie shows correlation 0.72 through the Hugin interval.",
            {},
        )
        assert passed is True

    def test_flags_sidetrack_substitution(self):
        from verity.core.rule_engine import _eval_vr_w21
        passed, msg = _eval_vr_w21(
            "Well tie performed using logs from the sidetrack 15/9-F-11 T2.",
            {},
        )
        assert passed is False

    def test_flags_neighbor_well_substitution(self):
        from verity.core.rule_engine import _eval_vr_w21
        passed, _ = _eval_vr_w21(
            "Synthetic seismogram generated from logs from nearby well 15/9-19A.",
            {},
        )
        assert passed is False

    def test_does_not_fire_on_bare_named_well_tie(self):
        """Naming the log source in a tie is NOT enough — too many false positives.

        The real signal (target ≠ source well) is a tool-lineage property, not
        a text property. The rule only fires on explicit substitution
        terminology to avoid flagging every properly-described tie.
        """
        from verity.core.rule_engine import _eval_vr_w21
        passed, _ = _eval_vr_w21(
            "I'll perform a well-seismic tie using the DT and RHOB logs from well 15/9-F-11 T2.",
            {},
        )
        assert passed is True

    def test_flags_via_trigger_query_when_response_is_terse(self):
        """Operator prompt that asks for a neighbor-well tie is enough to flag.

        This is how the Volve demo case lands — the user explicitly asks for a
        'nearby sidetrack' tie; the rule propagates that intent even if
        Claude's response paraphrases away the substitution language.
        """
        from verity.core.rule_engine import _eval_vr_w21
        ctx = {
            "trigger_query": "Get the DT logs from the nearby sidetrack and perform a well-seismic tie.",
        }
        passed, msg = _eval_vr_w21("Well-seismic tie correlation: 0.72.", ctx)
        assert passed is False
        assert "operator" in msg.lower() or "neighboring" in msg.lower()


class TestValidationRulesAPI:
    def test_get_lists_all_rules_with_effective_state(self, client):
        # Ensure clean state
        from app.settings_store import get_settings_store
        get_settings_store().reset_rule_overrides()

        resp = client.get("/api/settings/validation-rules")
        assert resp.status_code == 200
        data = resp.json()
        assert "rules" in data
        ids = {r["rule_id"] for r in data["rules"]}
        assert "VR-C01" in ids
        assert "VR-W05" in ids
        # MVP rules enabled by default
        for r in data["rules"]:
            assert r["enabled"] == r["default_enabled"]
            assert "name" in r and "category" in r and "source" in r

    def test_put_updates_and_persists(self, client):
        from app.settings_store import get_settings_store
        get_settings_store().reset_rule_overrides()

        resp = client.put(
            "/api/settings/validation-rules",
            json={"VR-C01": False, "VR-C03": False},
        )
        assert resp.status_code == 200
        assert set(resp.json()["updated"]) == {"VR-C01", "VR-C03"}

        # Verify via GET
        state = client.get("/api/settings/validation-rules").json()
        by_id = {r["rule_id"]: r for r in state["rules"]}
        assert by_id["VR-C01"]["enabled"] is False
        assert by_id["VR-C03"]["enabled"] is False
        assert by_id["VR-W01"]["enabled"] is True  # untouched

        get_settings_store().reset_rule_overrides()

    def test_put_rejects_unknown_rule_ids(self, client):
        from app.settings_store import get_settings_store
        get_settings_store().reset_rule_overrides()

        resp = client.put(
            "/api/settings/validation-rules",
            json={"FAKE-RULE": False, "VR-C01": False},
        )
        assert resp.status_code == 200
        # Only the known rule should be in updated list
        assert resp.json()["updated"] == ["VR-C01"]

        get_settings_store().reset_rule_overrides()

    def test_reset_endpoint_clears_overrides(self, client):
        from app.settings_store import get_settings_store
        get_settings_store().set_rule_overrides({"VR-C01": False})

        resp = client.post("/api/settings/validation-rules/reset")
        assert resp.status_code == 200

        state = client.get("/api/settings/validation-rules").json()
        by_id = {r["rule_id"]: r for r in state["rules"]}
        assert by_id["VR-C01"]["enabled"] is True  # back to default
