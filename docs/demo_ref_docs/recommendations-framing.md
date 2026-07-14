# "What's Missing" Recommendations — Narrative Framing

Reference doc for the demo script and slide deck. How to talk about the
per-action impact percentages (`+18% high`, `+15% high`, `+12% moderate`…)
that appear next to each recommendation in the VERITY panel's "What's
Missing" card.

Terminology follows the rest of the pitch: **Evidence theory**, **Evidence
Score**, **Evidence function**, **Evidence node**. No "DS" or "mass function"
in customer-facing copy.

---

## Where the numbers come from today

All values live in `verity/core/ui_mapping.py`:

- **`_ACTIONABLE_GROUPS`** — missing-evidence-group suggestions. Fires when
  an evidence group isn't yet in the DAG.
- **`_STRENGTHENING_RECS`** — "group is present but belief is still
  moderate" suggestions. Fires when the group IS in the DAG but
  `current_belief < max_belief` and the required templates are present.

Each recommendation carries a hand-curated `expected_boost` (the "+18%" you
see) and an `impact` label (`high` / `moderate` / `low`). They are authored
constants, not derived from session data.

---

## Current-state narrative

### Short version (on camera, ~2–3 sentences)

> The Evidence Score itself is fully computed — Evidence theory combining
> every tool-backed node through the DAG. The recommendations panel is
> **expert-curated guidance** right now: domain-calibrated impact estimates
> telling you which missing evidence would move the needle most. The
> numbers are directionally correct, not point forecasts.

### Key talking points if pressed

1. **The rigorous bit is the score, not the advice.** Evidence Score (e.g.
   71% belief, 89% plausibility) is math — Evidence functions mapping tool
   outputs to support / doubt / ignorance, Evidence theory combining across
   the DAG, correlated-source discounting, chain decay. Every node is
   reproducible from first principles.
2. **Recommendations are a curated guidance layer.** The impact % next to
   each suggestion ("+18% high") is an expert estimate of how much that
   action typically moves Evidence Score in a Volve-class workflow. It is
   not a forecast from the session data.
3. **Why the separation matters.** We refuse to mix computed and estimated
   numbers in the same audit trail. The score you'd hand a regulator is
   computed. The guidance you use to decide next steps is labeled as
   guidance.

### Why the current numbers read as they do

Educated, defensible heuristics:

- **+18% AVO attributes**: AVO gives fluid + lithology discrimination —
  genuinely independent from post-stack amplitude, so the boost is large.
- **+15% tie quality**: a well tie at r = 0.37 vs r = 0.80 is a meaningful
  shift in the Evidence function, hence 15%.
- **+12% nearby wells**: lateral consistency proves the feature isn't a
  one-well artifact — moderate new information.
- **+10% for the rest**: marginal additions to an already-covered group.

The point to make on camera: these are **orders of magnitude, directionally
correct**. Not claims about the exact belief delta for this specific session.

---

## Future-state narrative

### Short version

> In the next release, those recommendation percentages become
> **session-specific computed deltas** — we replay the DAG with each
> candidate action added as a simulated evidence node, run the actual
> Evidence engine, and measure the real belief jump. Same math as the main
> score, applied forward-looking.

### The technical arc, punchy

- **Today**: `+18%` is a hand-curated domain estimate. Same for every
  session.
- **v2**: `+18%` becomes `+14.2% ± 2.8%`, computed for *this* session, based
  on the actual DAG structure and current Evidence functions.
  Session-aware, ranged, reproducible.
- **v3**: Each recommendation's delta is itself an Activity record in AWS
  EDI. The forecast is auditable too.

### How the v2 calibration actually works

1. **Build a counterfactual DAG** per candidate action — copy the current
   session's DAG, add a simulated evidence node representing the proposed
   tool call (e.g., `well_seismic_tie` with a typical correlation
   distribution, 60–85 %).
2. **Run the Evidence engine forward** over the counterfactual DAG — same
   Evidence functions, same combination rule, same chain decay.
3. **Measure the delta**: `new_belief − current_belief = expected_boost`.
   The spread across the input distribution gives you the confidence
   interval.
4. **Cache by DAG signature**, so re-opening the same session doesn't
   recompute.
5. **Surface in the panel** exactly where today's heuristics live — same
   `compute_recommendations()` call site, different data source behind it.

Per-action cost: roughly 100–500 ms of Evidence-engine math per candidate.
Cacheable. Runs server-side alongside the lineage fetch. No new infra.

---

## Slide deck framing

### Exec summary slide

> **Evidence Score** — computed from tool-backed evidence through Evidence
> theory.
>
> **Recommendations** — expert-curated heuristics today → session-computed
> forecasts in v2.
>
> Same underlying math, progressively applied.

### Technical audience slide

- **Trust layer** (score): production-rigorous today.
- **Coaching layer** (recommendations): v1 heuristic, v2 replay-calibrated,
  v3 lineage-traced.
- Clear separation — we don't conflate "what is" with "what would be".

---

## On-camera phrasing cheat sheet

### If someone asks during the demo

> "Those percentages on the right are expert-curated for now — domain-
> calibrated impact guidance. The number you care about is the Evidence
> Score at the top; that one's computed from first principles."

### Pre-empt in narration

> "Two layers here: the Evidence Score — computed, auditable, every claim
> reproducible. And the What's Missing panel — curated guidance on what
> would strengthen this interpretation. v2 will compute those deltas too."

### If someone asks "what's next?"

> "Session-computed deltas for recommendations, using the same Evidence
> engine that produces the main score. Counterfactual replay of the DAG
> with each candidate action added as a simulated evidence node."

---

## Why this framing lands

- **Doesn't overclaim.** Any geoscientist looking at "+18%" will
  immediately ask "how?" Having an honest answer — "today it's expert
  judgment, v2 it's computed" — earns credibility. Dodging or faking rigor
  loses it.
- **Positions as deliberate roadmap, not gap.** "We chose to ship the
  score rigorous and the guidance heuristic first" reads as product
  maturity, not cutting corners.
- **Shows the architecture is already there.** The v2 upgrade is purely
  additive — slots into `compute_recommendations()` without restructuring
  anything. The system was designed for this.
- **Gives a concrete v2 ask.** When someone asks "what's next?", you have
  specifics: session-computed deltas via counterfactual replay.
