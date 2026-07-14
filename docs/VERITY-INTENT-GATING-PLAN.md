# VERITY Intent-Based Validation Gating — Implementation Plan

**Goal:** Stop running VERITY validation on data display / browsing responses. Only validate when Claude makes interpretive claims.

**Approach:** Option 1 (tool-type classification) + Option 2 (interpretive language detection). No LLM call. Zero added latency.

**Principle:** Conservative default — when uncertain, validate. False positives (unnecessary validation) are cheap; false negatives (unvalidated claims) are dangerous.

---

## Step 1 — Tool intent mapping

**File:** `verity/integration/chat_interceptor.py`

Add `_TOOL_INTENT` dict classifying every tool as `discovery` or `analysis`:

- **Discovery** (skip validation): `get_inline`, `extract_inline_image`, `get_survey_metadata`, `search_surveys`, `osdu_search_records`, `get_well_log`, `get_formation_tops`, etc. — tools that retrieve/display data without computing derived quantities.
- **Analysis** (trigger validation): `compute_snr`, `compute_coherence`, `compute_well_tie`, `compute_spectral_decomp`, `compute_amplitude_stats`, `detect_outliers`, etc. — tools that produce derived measurements used to support claims.
- **Default for unknown tools:** `analysis` (conservative).

Expose `get_tool_intent(tool_name: str) -> str` helper function.

**DAG recording is unchanged** — all tools still get recorded in the lineage DAG regardless of intent. This only affects whether the response validation fires.

## Step 2 — Interpretive language patterns

**File:** `mcp-ui-client/backend/app/validation_wrapper.py`

Replace the current `seismic_keywords` noun list with `_INTERPRETIVE_PATTERNS` — phrases that signal Claude is making a claim:

```
suggests, indicates, consistent with, evidence of, likely,
appears to be, interpreted as, correlates with, anomaly,
anomalous, fault, fracture, gas sand, hydrocarbon,
fluid contact, unconformity, pinch-out, good correlation,
poor correlation, high confidence, low confidence,
significant, characteristic of
```

These match **interpretive verbs and geological conclusions**, not data nouns like "survey" or "well".

## Step 3 — Rewrite `should_validate()`

**File:** `mcp-ui-client/backend/app/validation_wrapper.py`

New logic:

```
should_validate = has_analysis_tools OR has_interpretive_language
```

- `has_analysis_tools`: any tool in `tool_outputs` where `get_tool_intent(name) == "analysis"`
- `has_interpretive_language`: any phrase from `_INTERPRETIVE_PATTERNS` found in response text

This replaces the current keyword + `bool(tool_outputs)` gate.

## Step 4 — Tests (TDD — write first, then implement)

**File:** `mcp-ui-client/backend/tests/test_chat_validation.py`

New test cases:

| Test | Tools | Response text | Expected |
|------|-------|---------------|----------|
| `test_discovery_only_skips_validation` | `get_survey_metadata` | "Here are 3 available surveys" | `False` |
| `test_analysis_tool_triggers_validation` | `compute_snr` | "SNR is 25 dB" | `True` |
| `test_interpretive_language_triggers_validation` | none | "This suggests a fault at inline 300" | `True` |
| `test_discovery_plus_interpretation_triggers` | `extract_inline_image` | "This indicates a bright spot" | `True` |
| `test_unknown_tool_defaults_to_analysis` | `some_future_tool` | "Results shown above" | `True` |
| `test_pure_display_no_tools_skips` | none | "Here is the well header for TNO-1" | `False` |

## Files touched

| File | Change |
|------|--------|
| `verity/integration/chat_interceptor.py` | Add `_TOOL_INTENT` dict + `get_tool_intent()` helper |
| `mcp-ui-client/backend/app/validation_wrapper.py` | Rewrite `should_validate()`, add `_INTERPRETIVE_PATTERNS` |
| `mcp-ui-client/backend/tests/test_chat_validation.py` | Add 6 new tests |

## NOT changed

- `chat.py` — no changes to the chat endpoint flow
- DAG building — all tools still recorded in lineage
- Enforcement / remediation — unchanged
- Frontend — unchanged
- Mass function computation — unchanged

## Expected impact

- Browsing/discovery responses: **~200ms faster** (skip validation pipeline + rule engine)
- No meaningless confidence scores on "here are your surveys" responses
- Analysis/interpretation responses: **unchanged behavior**
