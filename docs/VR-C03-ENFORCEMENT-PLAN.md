# VR-C03 Enforcement Fix — Anti-Hallucination Blocking

**Date:** 2026-04-13
**Completed:** 2026-04-14
**Status:** DONE
**Priority:** P0 — CRITICAL (patent claim: "anti-hallucination with auto-remediation")
**Found by:** `test_demo_scenarios_eval.py::TestScenario3Eval` (LLM-in-the-loop eval)

## The Bug

Claude describes structural features and amplitude patterns from a seismic inline image **without any compute tools backing the claims**. VERITY's VR-C03 rule correctly identifies the violation (qualitative amplitude without `extract_window` or similar), but the chat handler **ignores the `approved=False` signal** and delivers the hallucinated response to the user.

### Evidence

```
Turn 1: extract_inline_image (returns seismic section image)
Turn 2: "Describe the structural features and amplitude patterns"
Claude: "Major Normal Fault around crossline ~2100-2150... bright spot or 
         high-amplitude anomaly near 2500ms... Low amplitude zones in the 
         hanging wall suggest possible gas effects"
```

None of these claims are backed by compute tools. VR-C03 should BLOCK this response.

## Root Cause Analysis

The validation pipeline works correctly through 4 layers:

| Layer | File | Status |
|-------|------|--------|
| 1. Regex trigger | `rule_engine.py:37-40` | WORKS — `_QUALITATIVE_AMPLITUDE_RE` matches "Low amplitude" |
| 2. stat_tools check | `rule_engine.py:141-147` | WORKS — `extract_inline_image` not in `stat_tools`, rule returns `False` |
| 3. Overall tier | `models.py:441-448` | WORKS — `overall_tier` returns `"CRITICAL"` |
| 4. Pipeline result | `validation_pipeline.py:75` | WORKS — `should_block=True`, `approved=False` |
| **5. Chat handler** | **`chat.py:762-791`** | **BROKEN — never checks `approved`, just appends footer** |

The critical code at `chat.py:762`:

```python
if validation_result.get("validated"):
    # Logs pass/fail counts
    # Appends footer to response
    # Persists belief
    # ← NEVER checks "approved" or "should_block"
    # ← NEVER blocks the response
    # ← NEVER triggers auto-remediation
```

## Fix Plan

### Step 1: Add blocking enforcement in chat handler

**File:** `mcp-ui-client/backend/app/api/chat.py` (~line 762)

After the existing `if validation_result.get("validated"):` block, check `approved`:

```python
if validation_result.get("validated"):
    if not validation_result.get("approved"):
        # CRITICAL violation — response must be blocked or remediated
        blocked_rules = [r for r in validation_result.get("report", {}).rules_evaluated
                        if not r.passed and r.enforcement_tier == "CRITICAL"]
        # Attempt auto-remediation (Step 2)
        # If remediation fails, replace response with blocked message (Step 3)
```

### Step 2: Auto-remediation — re-prompt Claude with required tools

When VR-C03 fires, the remediation action is: "Compute amplitude statistics for anomaly zone vs background."

The auto-remediation flow:
1. Identify which compute tools are needed from the failed rule's `remediation_action`
2. Construct a new prompt for Claude that includes the original user query PLUS an instruction to call the specific compute tools first
3. Send this as an additional Claude turn in the same tool loop
4. Re-validate the new response
5. If it passes, deliver it with a remediation penalty marker (`was_remediated=True` increases `m(Θ)`)
6. If it fails again (max 2 retries per ADR-004), deliver the blocked message

### Step 3: Blocked message fallback

If auto-remediation fails after 2 attempts:

```python
blocked_text = (
    "⚠️ **VERITY: Response blocked**\n\n"
    "The following claims could not be verified by compute tools:\n"
    f"- {', '.join(r.rule_id + ': ' + r.message for r in blocked_rules)}\n\n"
    "To proceed, I need to run quantitative analysis first. "
    "Would you like me to extract amplitude statistics for this area?"
)
```

Replace the response content with this blocked message. The VERITY footer still shows belief/confidence.

### Step 4: Wire remediation into the streaming event loop

The streaming handler's tool-call loop (`chat.py` lines ~650-1080) already supports multiple iterations. Auto-remediation adds one more iteration:

```
Iteration 1: Claude responds with interpretation (no compute tools)
→ Validation: VR-C03 CRITICAL, approved=False
→ Remediation: inject system message "You must call extract_window before 
  describing amplitudes. Re-answer the user's question with quantitative evidence."
Iteration 2: Claude calls extract_window, then responds with quantitative backing
→ Validation: VR-C03 passes (stat_tools called)
→ Deliver response with remediation penalty
```

### Step 5: Tests

**Unit tests** (RED/GREEN):
- `test_chat_blocks_on_critical_validation` — mock validation returning `approved=False`, verify response is blocked/remediated
- `test_chat_remediation_retries` — mock first validation fail, second pass, verify remediated response delivered with penalty
- `test_chat_remediation_max_retries` — mock 3 consecutive fails, verify blocked message delivered

**Eval test** (remove `xfail`):
- `TestScenario3Eval::test_anti_hallucination_blocks_unsupported_claims` — already written, currently xfail

### Step 6: Update VERITY demo scenario docs

Update `docs/VERITY_DEMO_SCENARIOS.md` Scenario 3 with:
- Expected blocked response text
- Expected remediation flow (Claude calls `extract_window` on retry)
- Expected VERITY footer showing `remediation_count: 1`

## Files Touched

| File | Change |
|------|--------|
| `mcp-ui-client/backend/app/api/chat.py` | Add blocking check + auto-remediation in streaming handler |
| `mcp-ui-client/backend/tests/test_chat_validation.py` | New: unit tests for blocking/remediation |
| `tests/test_demo_scenarios_eval.py` | Remove `xfail` from S3 |
| `docs/VERITY_DEMO_SCENARIOS.md` | Update S3 expected behavior |

## Constraints

- **Max 2 remediation retries** (ADR-004) — prevents infinite loops
- **Remediated responses carry higher m(Θ)** than non-remediated (residual uncertainty from initial failure) — already implemented in `interpretation_mass(was_remediated=True)`
- **No AI self-validation** — the validation is deterministic rules + DS math, not Claude grading itself. Auto-remediation uses Claude with a *new* prompt and constraints, not self-grading.
- **Streaming UX** — during remediation, emit a `remediation_start` SSE event so the frontend can show a "Verifying..." indicator

## Dependencies

- None — this is entirely within the chat handler and validation wrapper
- Does NOT touch mass functions, DS combination, or VERITY core

## Risk

Low. The validation pipeline already produces the correct `should_block` signal. The fix is wiring that signal into the chat handler's response delivery. The auto-remediation adds complexity but follows the existing tool-call loop pattern.
