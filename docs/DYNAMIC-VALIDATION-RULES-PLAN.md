# Plan: Dynamic / User-Authored Validation Rules

## Goal

Let operators author VERITY validation rules at runtime — via UI or JSON — without editing `rule_engine.py` or redeploying the stack. New rules appear in the "What the validator flagged" panel and the Rules settings tab alongside the 30 built-in rules.

## Current State (2026-04-17)

- **30 built-in rules** (9 MVP + 20 expanded-library + VR-W21 well-tie substitution) live in `verity/core/rule_engine.py::_MVP_RULES`.
- Each rule is `(ValidationRule, Callable)` — metadata + Python eval function.
- `RuleEngine` reads a per-rule `enabled` override from settings at evaluation time; toggles hot-reload mid-session.
- Adding a new rule today requires: write a Python function, append a tuple, restart backend.

## Scope Decision — What Goes Declarative, What Stays Coded

A pragmatic split. The honest answer is *most rules are simple enough to be declarative.*

### Declarative-expressible (~80% of real rules)

These are built from 4 composable primitives:

| Primitive | Purpose |
|-----------|---------|
| `trigger_pattern` | Regex that, if matched in response text, fires the rule check |
| `require_tool_called` | Rule fails if matched text exists AND listed tool wasn't invoked in this session |
| `forbidden_phrases` | Rule fails if matched text exists AND any of these phrases appear |
| `require_any_phrase` | Rule fails if matched text exists AND none of these phrases appear (e.g., "cite units") |

**Covers:**
- All of VR-C01..C04 (provenance + quantitative-support checks)
- All of VR-W01..W05 (hedging, units, CRS, polarity, multi-source)
- Most of the 20 expanded-library rules (migration disclosure, PRMS terminology, etc.)
- Operator-authored compliance rules (new company policy, regional regulator requirement)

### Must-stay-coded (~20%)

Rules needing complex Python logic that's painful to express declaratively:

- Numeric threshold logic with conditional branches (*"if SNR > 25 dB AND correlation < 0.4 then ..."*)
- Cross-tool joins (*"check inversion wavelet frequency against seismic data bandwidth"*)
- External data lookups (*"formation name must match AAPG Lexicon service for this basin"*)
- Stratigraphic whitelist cross-reference (VR-W07)
- Anything touching numeric tool outputs via arithmetic

These stay in `rule_engine.py`; operators can't edit them via UI.

### Hybrid: the two stacks coexist

```
RuleEngine.evaluate(text, ctx)
  │
  ├─ run coded rules from _MVP_RULES        (30 rules, hot-reloadable via enabled flag)
  │
  └─ run declarative rules from settings    (N rules, authored via UI/JSON)
       └─ each runs through DeclarativeRuleEvaluator(spec, text, ctx)
  │
  └─ emit merged ValidationResult
```

Both stacks appear identical in the "What the validator flagged" panel. Only coded rules carry the hard-coded citation; declarative rules show the operator-provided citation string.

---

## Data Model — Declarative Rule Spec

```json
{
  "rule_id": "VR-CUSTOM-01",
  "name": "No speculative depth claims without measurement",
  "category": "Custom",
  "tier": "WARNING",

  "trigger_pattern": "\\b(estimated|approximate)\\s+depth\\b",
  "require_tool_called": null,
  "forbidden_phrases": ["about", "roughly", "kind of"],
  "require_any_phrase": null,
  "check_trigger_query_too": false,

  "message_on_fail": "Depth claimed qualitatively without measurement tool",
  "source": "Operator policy — internal drilling committee 2026-Q1",
  "source_url": null,

  "enabled": true,
  "default_enabled": true,
  "created_at": "2026-04-17T14:32:00Z",
  "created_by": "raghu.jayan@bluware.com"
}
```

### Semantics

- `trigger_pattern` — required. Case-insensitive by default. If no match, rule passes.
- If match found:
  - `require_tool_called` — if set to tool name, rule fails unless that tool appears in `ctx["tool_calls_made"]`.
  - `forbidden_phrases` — if any present in text, rule fails.
  - `require_any_phrase` — if none present, rule fails.
  - `check_trigger_query_too` — if true, also scan `ctx["trigger_query"]` for matches (like VR-W21).
- All four secondary checks are optional; any combination is allowed.
- If all passes, rule passes.

### Persistence

Append to `GeoAgentSettings.validation_rules_custom: List[Dict]` in `geoagent-settings.json`. Coded rule overrides still live in `validation_rules: Dict[rule_id, bool]`.

---

## Stage-Wise Plan

Five stages. Each is independently shippable and testable. Stages 1–3 are backend + API; Stages 4–5 add UX.

### Stage 1 — Declarative Evaluator + Registry (backend only, ~4 hrs)

**Goal:** declarative rules work end-to-end when a JSON spec is in settings, even without a UI.

- New module `verity/core/declarative_rule.py`:
  - `DeclarativeRuleSpec` pydantic model validating the JSON schema.
  - `evaluate_declarative(spec, text, ctx) -> (passed: bool, message: str)`.
  - Compile regex at load time; reject invalid regex.
- Extend `SettingsStore` with `get/set/delete_custom_rules()`.
- Extend `RuleEngine.evaluate()` to:
  - Load declarative specs from the same `enabled_provider` used for coded rules, or a parallel provider.
  - Run them after coded rules.
  - Merge into `ValidationResult.rules_evaluated`.
- Tests: 8 unit tests covering each primitive and combinations.
- **Exit criteria:** writing a JSON file + restarting produces a new rule that shows up in `/api/settings/validation-rules` with `source="declarative"` hint, and fires in the panel on the next prompt.

### Stage 2 — API Endpoints for Custom Rules (~2 hrs)

**Goal:** operators can create / update / delete custom rules via REST without touching the file.

- `GET /api/settings/validation-rules/custom` — list all custom rules with full spec.
- `POST /api/settings/validation-rules/custom` — create. Returns 400 on invalid regex or conflicting `rule_id`.
- `PUT /api/settings/validation-rules/custom/{rule_id}` — update. Regex recompiled + validated.
- `DELETE /api/settings/validation-rules/custom/{rule_id}` — remove.
- `POST /api/settings/validation-rules/custom/test` — ad-hoc evaluation: accepts a spec + sample text + sample trigger query, returns `(passed, message)` without persisting. For UI "test this rule" button.
- Tests: 6 integration tests for each endpoint.
- **Exit criteria:** curl-driven round-trip works; GET `/validation-rules` lists built-in + custom in one unified response.

### Stage 3 — UI: Create / Edit Custom Rules (~4 hrs)

**Goal:** non-coders can author rules from the Settings modal.

- New section in Rules tab: **"Custom Rules"** below the built-in categories.
- **Create Rule** button opens a modal form:
  - Rule ID (auto-suggested: `VR-CUSTOM-01`, `VR-CUSTOM-02`, ...)
  - Name, category, tier (dropdown: CRITICAL / WARNING)
  - Trigger pattern (regex) with live-compile indicator (green/red dot)
  - Forbidden phrases (comma-separated)
  - Require any phrase (comma-separated)
  - Require tool called (dropdown of known tool names)
  - Check trigger query too (checkbox)
  - Source + source URL
  - **Test pane**: sample response text + sample prompt; hitting Test calls `/custom/test` and shows pass/fail + message inline.
- Custom rules show a pencil icon for edit, trash for delete. Coded rules don't.
- "Custom" badge on custom-rule rows in the list view.
- Live-updating after save (same pattern as the existing toggle flow).
- **Exit criteria:** a user can author, test, and activate a rule without restarting or editing files; the rule fires on the next prompt.

### Stage 4 — Safety Rails (~2 hrs)

**Goal:** custom rules can't break the stack or silently cost money.

- **Regex timeout guard**: wrap each regex evaluation in a 100ms timeout. Rules that exceed it are auto-disabled with an error surfaced in the UI ("Rule VR-CUSTOM-03 timed out — disabled").
- **ReDoS detection**: at save time, static-analyze the regex for catastrophic backtracking patterns (nested quantifiers, alternation-with-quantifier). Reject with "this pattern may cause slowdowns" unless the user confirms.
- **Rule count cap**: max 50 custom rules per tenant; UI warns at 40.
- **Duplicate rule_id protection**: can't name a custom rule with an existing coded-rule ID.
- Tests: malicious regex samples verify timeout kicks in.
- **Exit criteria:** pasting a known-bad regex (e.g. `(a+)+$` against `aaaaaaaaaaaaaaaa...!`) gets rejected at save time, not at evaluation time.

### Stage 5 — Export / Import / Library (~3 hrs)

**Goal:** operators can share rule sets across instances, and we ship a starter library of declarative rules.

- **Export**: `GET /api/settings/validation-rules/export` returns a JSON bundle of all custom rules. UI: "Export custom rules" button downloads file.
- **Import**: `POST /api/settings/validation-rules/import` accepts the bundle. Conflict resolution: skip / overwrite / rename. UI: drag-drop JSON onto the Rules tab.
- **Starter library** (`docs/rule-library/` as JSON files): 5–10 operator-authored-style examples covering common policy patterns (PRMS terms, depth units, CRS citations, reserve language, multi-source requirements). Importable as a single bundle.
- **Exit criteria:** you can export your rule set from a dev instance, import it on production, and customer B can grab your starter bundle and extend.

---

## Architecture Notes

### Where declarative rules run

Appended to `_MVP_RULES` at evaluation time (not module load). This ensures the latest saved specs apply without a restart.

```python
def evaluate(self, text: str, context: dict) -> ValidationResult:
    overrides = self._enabled_provider() or {}
    custom_specs = self._custom_provider() or []

    outcomes = []
    for rule, eval_fn in self._rules:
        # existing coded-rule path
        ...
    for spec in custom_specs:
        if not spec.enabled:
            continue
        passed, message = evaluate_declarative(spec, text, context)
        outcomes.append(RuleOutcome(
            rule_id=spec.rule_id,
            passed=passed,
            message=message,
            enforcement_tier=spec.tier,
            source=spec.source,
            source_url=spec.source_url,
        ))
    ...
```

### How they appear in the UI panel

Indistinguishable from coded rules in the "What the validator flagged" panel. The **"overridden"** and new **"custom"** badges appear only in the Rules settings tab — operators need to distinguish there, but end users reading the panel don't.

### Mass function impact

Declarative rule failures feed into the same `failure_rate → m_¬H` formula as coded rules (`failure_rate × max_disbelief` at the interpretation gate). No special-case math.

---

## Risks and Mitigations

| Risk | Mitigation |
|------|------------|
| Bad regex hangs the evaluator | Stage 4 — timeout + ReDoS static check |
| Rule spam (hundreds of noisy rules) | Stage 4 — 50-rule cap; UI warns at 40 |
| Operators author rules that shadow coded ones | API rejects duplicate `rule_id`; UI auto-suggests next `VR-CUSTOM-NN` |
| Loss of rule history when operator overwrites | Stage 5 — export for backup; consider SQLite history table in Stage 6 if demand warrants |
| Declarative rules miss nuance that coded rules have | Honest: they will. Solution: the 30 coded rules stay coded; declarative is for operator policy layer, not science |
| Custom rules in OSDU Activity records | All rule outcomes flow through the same `RuleOutcome.to_dict()` → lineage → OSDU sync path. Declarative rules persist to OSDU identically. |

---

## Open Questions to Think Through

These are the calls worth making before any code lands:

1. **Declarative schema: pydantic model or plain dict?** Pydantic gives validation for free but adds coupling. Plain dict + manual validation is more flexible. *Recommendation: pydantic.*

2. **Custom rule categories: free-form or whitelist?** Free-form = operators define their own ("Regional compliance"). Whitelist = UI stays consistent. *Recommendation: free-form but auto-suggest from existing categories.*

3. **Can custom rules block responses (CRITICAL tier)?** If yes, a buggy operator regex could reject every interpretation silently. *Recommendation: allow CRITICAL but require explicit confirmation in the UI when saving a CRITICAL custom rule.*

4. **Versioning / rollback?** Operators might want to undo a rule change. *Recommendation: defer to Stage 6; for now, export/import is the backup story.*

5. **Multi-tenancy?** When a real deployment has multiple operators, whose rules run? *Recommendation: out of scope for MVP; single-tenant per backend instance.*

6. **Should there be a "rule templates" gallery?** Easier than writing from scratch. *Recommendation: yes but not in stage 1–5 — ship starter library first (Stage 5), harvest demand from usage before investing in a gallery UI.*

7. **Rule versioning when specs change over time?** A rule with the same `rule_id` but different pattern produces different outcomes. Historical reports could become misleading. *Recommendation: include a `spec_hash` in `RuleOutcome`; report shows the spec at the time of the run.*

8. **Should we expose declarative rules over OSDU?** Custom rules are operator policy artifacts. They might deserve their own OSDU record kind. *Recommendation: out of scope for MVP; the rule outcomes are already in OSDU via Activity records.*

---

## Demo Narrative

*"A compliance officer at an operator finds a new regional regulation on Monday. They open GeoAgent Settings, add a custom rule: 'Any amplitude claim over X sigma must be confirmed by SNR computation'. They paste sample text, hit Test, see it fires correctly. They save. By lunchtime Tuesday every AI response is being validated against the new rule. No deploy. No dev cycle. No code review. The rule appears next to the 30 built-in rules in the panel, with the operator's own compliance citation. When they export the rule set, they can share it across sibling business units."*

---

## Out of Scope (Explicitly)

- Writing rules in Python via a sandboxed interpreter (security nightmare).
- Rules that consult external HTTP services during evaluation (latency + reliability).
- Multi-tenant rule spaces with per-user visibility.
- Rule A/B testing or shadow evaluation.
- ML-learned rules (auto-discovering patterns from past failures).

All of those are valid future directions but not part of this plan.

---

## Total Effort

| Stage | Estimate |
|-------|----------|
| 1 — Declarative evaluator + registry | 4 hrs |
| 2 — API endpoints | 2 hrs |
| 3 — UI form | 4 hrs |
| 4 — Safety rails | 2 hrs |
| 5 — Export / import / starter library | 3 hrs |
| **Total** | **~2 working days** |

Stages 1–3 alone deliver the demo-ready story. Stage 4 is required before any real operator touches it. Stage 5 is the "sell to multiple customers" lever.
