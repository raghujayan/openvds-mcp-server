# VERITY Lineage — How Evidence Support Works

This document explains how GeoAgent produces an **Evidence Support** score for each geological interpretation it delivers. Each section has a technical explanation followed by a plain-language summary.

## What is Evidence Support?

**Evidence Support is not a probability that the interpretation is true** — that would require ground truth we don't have. It is the degree to which the **measured data backs the claim the AI made**.

Two independent things are graded and fused into the final number:

1. **Evidence quality** — how strong the raw tool outputs are. Amplitude anomaly above background, signal-to-noise ratio, well-tie correlation, null-trace ratio, and similar numeric quantities feed deterministic **mass functions** that convert each number into a belief/doubt/uncertainty triple. These functions run outside the LLM — Claude triggers the tools but never sees or influences the score.
2. **Interpretation fidelity** — whether the AI's written claim stays within what those numbers permit. A rule engine reads the interpretation text and checks it against the tool values. If Claude overstates what the data shows, extra doubt is injected.

The two scores fuse via Dempster-Shafer combination. The result answers:

> *"Given the measured data and the way the AI described it, how well-grounded is this interpretation?"*

### Not circular — and why this matters

It can sound circular: *"Claude's interpretation is based on the tool outputs, and you're grading the interpretation against the tool outputs?"* The subtle distinction is that **"based on" is not the same as "faithful to."** The same tool output can be summarized faithfully or overstated. Consider `mean_amplitude=0.023, dynamic_range=42 dB, null_ratio=0.005, SNR=18`:

- *"Clean data with a strong amplitude anomaly indicating a gas-bearing sand"* — overstates.
- *"Acceptable data quality; amplitude is within one standard deviation of background"* — faithful.

Both claims "use" the tool output. Only the second is **supported by** it. VERITY grades the second case higher.

### What Each Tool's Mass Function Measures

The mass function is a deterministic map from a tool's numeric output to three values that sum to 1.0: Support (m_H), Doubt (m_not_H), and Uncertainty (m_Theta). No LLM is involved. Every tool answers a slightly different question:

| Tool | The mass measures... | Example |
|------|----------------------|---------|
| Seismic extraction | **Usability** — is the raw data clean? | null_ratio=0.005, 42 dB → Support 0.62 |
| SNR computation | **Data quality** — signal vs. noise? | 25 dB → Support 0.70 |
| Amplitude analysis | **Signal strength** — anomaly vs. background? | 3σ contrast → Support 0.60 |
| Coherence check | **Lateral consistency** — real structural break? | 0.5 drop over 10 traces → Support 0.55 |
| Well log | **Log usability** — non-null, confirmed? | 2% nulls, 3 confirming curves → Support 0.70 |
| Well-seismic tie | **Alignment validity** — synthetic matches real? | r=0.72, 4 ms shift → Support 0.63 |
| Interpretation | **(nothing — always Support 0)** | It's a validation *gate*, not evidence |

The universal pattern: **raw number → threshold bins → mass**. Claude cannot nudge these values.

### One-line summary (tooltip-ready)

> Evidence Support shows how well the measured data backs this interpretation. Two things are graded: whether the underlying tool outputs cross quality thresholds, and whether the interpretation's claims stay within what those numbers permit. If the AI overstates what the data shows, this number drops.

## Why This Matters

Traditional AI can "hallucinate" — confidently state things that aren't true. VERITY prevents this through structural guarantees:

1. **Only tools produce positive belief, and the math is outside the LLM.** The AI interpretation node cannot generate Support — only evidence from real data can. Mass functions are computed by deterministic code (`chat_interceptor` + `mass_functions.py`) applied to raw tool results. The LLM triggers the tools but never sees or influences the Evidence Support score.
2. **Validation can only reduce Evidence Support.** The rule engine adds doubt, never support.
3. **Conflict is surfaced, not hidden.** When sources disagree, the system tells you instead of picking a side.
4. **Ignorance is honest.** If there isn't enough data, the system says so (high uncertainty) instead of filling in the blanks.

> **In plain English:** The AI cannot talk its way to a high Evidence Support score. Support comes from data. The AI can only lose points (by failing validation), never gain them by sounding convincing. If the data is insufficient, the system says "I don't know enough" rather than guessing.

---

## The Big Picture

When a geoscientist asks GeoAgent a question like "What does the seismic data show near well 15/9-F-11 B?", GeoAgent doesn't just answer — it builds a **chain of evidence** by calling tools, collecting data, and then combining everything into an Evidence Support score.

This chain is called the **lineage DAG** (Directed Acyclic Graph). Every piece of evidence becomes a node. Edges connect nodes to their dependencies. The final Evidence Support number comes from mathematically combining all nodes, not from the AI "feeling" confident.

> **In plain English:** Think of it like a court case. The AI is the lawyer presenting an argument. Each piece of evidence (seismic image, well log, formation data) is an exhibit. Evidence Support is the jury's verdict — computed from the exhibits, not from how convincing the lawyer sounds.

---

## The Flow

```
User asks a question
    |
    v
GeoAgent calls tools to gather data
    |
    v
Each tool result becomes an evidence node (with its own mass function)
    |
    v
AI writes its interpretation
    |
    v
Validation rules check the interpretation
    |
    v
All evidence is combined using Dempster-Shafer math
    |
    v
Final Evidence Support score is produced
```

**Concretely, a typical session produces these nodes in order:**

1. Survey Metadata Retrieval (search OSDU for the survey)
2. Well Info Retrieval (get well coordinates, formation tops)
3. Formation Top Identification (secondary node from well data)
4. Seismic Extraction (pull inline/crossline images from VDS)
5. Geological Interpretation (AI's response, checked by rules)
6. Rule Engine Evaluation (deterministic pass/fail checks)
7. Evidence Combination + Final Scoring (mathematical combination)

> **In plain English:** The system gathers receipts first, writes its answer second, and grades itself third. The final score comes from the receipts, not the answer.

---

## Node Types

### 1. Tool Evidence Nodes

These are the foundation — real data retrieved from real systems. This is where Evidence Support comes from.

| Node | What it does | Where data comes from |
|------|-------------|----------------------|
| Survey Metadata Retrieval | Finds the seismic survey in OSDU | OSDU Search API |
| Well Info Retrieval | Gets well coordinates, logs, formation tops | OSDU Well DDMS |
| Inline/Crossline Extract | Pulls a seismic section image from VDS | OpenVDS / SDMS |
| SNR Computation | Measures signal-to-noise ratio | Compute agent on VDS data |
| Amplitude Analysis | Analyzes amplitude statistics | Compute agent on VDS data |

Each tool evidence node computes its own **mass function** from what it measures. These fall into two categories:

**Data quality tools** — "Is this data trustworthy?"
- Seismic Extraction: dynamic range + null trace ratio → is the seismic data clean?
- SNR Computation: signal-to-noise ratio → is there real signal or just noise?
- Log Curve Quality: null ratio + value range + sampling interval → is the well log usable?

**Geological evidence tools** — "Does the data actually support the interpretation?"
- Amplitude Analysis: contrast ratio (anomaly vs background) → is there a real amplitude anomaly, or just noise?
- Lateral Continuity: continuity ratio + amplitude correlation → does the feature persist across adjacent lines, or is it a one-off artifact?
- Coherence: coherence drop + trace count → is there a real structural break (fault), or a data artifact?
- Well-Seismic Tie: cross-correlation + time shift → does the well data match the seismic, confirming both are seeing the same geology?
- Formation Top Identification: number of confirming log curves + pick method → are the formation boundaries confirmed by independent measurements?

This distinction matters. A tool can report excellent data quality (clean signal, no nulls) while simultaneously showing weak geological evidence (low contrast, no anomaly). The system captures both dimensions honestly.

> **In plain English:** Some tools ask "is the camera working?" (data quality), others ask "does the photo show what we think it shows?" (geological evidence). You need both. A perfect photo of nothing interesting is high quality but low evidence. A blurry photo that clearly shows a fault is low quality but high evidence. VERITY tracks both separately.

#### Real Examples: Data Quality Mass Functions

These are computed from the actual code with default thresholds. All values sum to 1.0.

**Seismic Extraction** — measures dynamic range (signal richness) and null trace ratio (data completeness):

| Scenario | Inputs | Support | Doubt | Uncertainty |
|----------|--------|---------|-------|-------------|
| Excellent data | 45 dB range, 2% nulls | 0.617 | 0.006 | 0.377 |
| Good data | 30 dB range, 5% nulls | 0.465 | 0.015 | 0.520 |
| Poor data | 10 dB range, 30% nulls | 0.147 | 0.090 | 0.763 |

> The 30% null traces case is telling: the data exists but nearly a third of it is missing. Support drops to 15%, doubt rises, and uncertainty dominates — the system honestly says "this data isn't great, I can't say much."

**SNR (Signal-to-Noise Ratio)** — pure data quality, how much real signal vs random noise:

| Scenario | Input | Support | Doubt | Uncertainty |
|----------|-------|---------|-------|-------------|
| Excellent | 25 dB | 0.700 | 0.020 | 0.280 |
| Good | 12 dB | 0.550 | 0.050 | 0.400 |
| Poor | 3 dB | 0.150 | 0.350 | 0.500 |

> At 3 dB the signal barely rises above the noise — doubt (35%) exceeds support (15%). The data is actively unreliable, not just uninformative.

#### Real Examples: Geological Evidence Mass Functions

**Amplitude Analysis** — does the amplitude anomaly stand out from the background? Measured in standard deviations (sigma):

| Scenario | Contrast | Support | Doubt | Uncertainty |
|----------|----------|---------|-------|-------------|
| Strong anomaly | 4.0 sigma | 0.600 | 0.050 | 0.350 |
| Notable anomaly | 2.5 sigma | 0.450 | 0.100 | 0.450 |
| No anomaly | 0.5 sigma | 0.100 | 0.100 | 0.800 |

> No anomaly doesn't mean "wrong" — it means "nothing to see." Support and doubt are equally low (10% each), and uncertainty dominates (80%). The data is fine; there's just no geological signal to interpret.

**Coherence (Fault Detection)** — does the coherence drop across the zone indicate a real structural break?

| Scenario | Drop / Traces | Support | Doubt | Uncertainty |
|----------|---------------|---------|-------|-------------|
| Clear fault | 0.5 drop, 10 traces | 0.550 | 0.050 | 0.400 |
| Possible fault | 0.25 drop, 8 traces | 0.400 | 0.150 | 0.450 |
| No fault | 0.1 drop, 3 traces | 0.200 | 0.300 | 0.500 |

> A small coherence drop with few traces is weak evidence — doubt (30%) exceeds support (20%). The system says "probably not a fault" rather than guessing.

**Well-Seismic Tie** — does the well data match the seismic? Measured by cross-correlation and time shift:

| Scenario | Correlation / Shift | Support | Doubt | Uncertainty |
|----------|---------------------|---------|-------|-------------|
| Excellent tie | r=0.85, 3 ms | 0.630 | 0.020 | 0.350 |
| Moderate tie | r=0.55, 10 ms | 0.168 | 0.300 | 0.532 |
| Bad tie | r=-0.20, 25 ms | 0.021 | 0.700 | 0.279 |

> The bad tie case is dramatic: negative correlation means the well and seismic data contradict each other. Doubt is 70% — the system is actively warning that something is wrong. This is different from "no data" — it's "the data says no."

**Lateral Continuity** — does the reflector persist across adjacent seismic lines?

| Scenario | Ratio / Correlation | Support | Doubt | Uncertainty |
|----------|---------------------|---------|-------|-------------|
| Strong continuity | 0.9 ratio, 0.8 corr | 0.550 | 0.050 | 0.400 |
| Moderate | 0.6 ratio, 0.5 corr | 0.350 | 0.250 | 0.400 |
| Weak | 0.3 ratio, 0.2 corr | 0.150 | 0.450 | 0.400 |

**Formation Top Identification** — are the formation boundaries confirmed by independent log curves?

| Scenario | Curves / Method | Support | Doubt | Uncertainty |
|----------|-----------------|---------|-------|-------------|
| Manual pick, 3 curves confirm | 3, manual | 0.390 | 0.030 | 0.580 |
| Auto pick, 1 curve confirms | 1, auto | 0.205 | 0.100 | 0.695 |
| Auto pick, no confirmation | 0, auto | 0.088 | 0.050 | 0.862 |

> Unconfirmed auto-picks get only 9% support with 86% uncertainty — the system is honest that these picks exist in OSDU but haven't been independently verified.

### 2. Formation Top Identification (Secondary Node)

When `osdu_get_well_info` returns formation tops, VERITY automatically creates a secondary "Formation Top Identification" node. This node exists because formation tops are a distinct piece of evidence (geological markers) separate from the well metadata itself.

These tops haven't been cross-referenced against log curves yet, so the node starts with **low Evidence Support** — honest about what it knows.

> **In plain English:** The system found a list of geological layer boundaries in the database, but hasn't independently verified them against the actual well measurements yet. It notes them as evidence but flags that they're unconfirmed.

### 3. Geological Interpretation (Validation Gate)

This is the AI's response, checked by 9+ deterministic rules. The interpretation node is **not an evidence source** — it's a validation gate that sits between the tool evidence and the final score.

Remember: tool evidence nodes don't just extract raw values — they compute **mass functions from data quality and geological evidence metrics** (dynamic range, null trace ratio, SNR, amplitude contrast, coherence drop, etc.). This computation happens entirely **outside the LLM** — it's deterministic Python math applied to the raw tool results by the `chat_interceptor`. The LLM never sees the mass values and cannot influence them. By the time evidence reaches the interpretation node, it already carries real, quantified belief that no AI was involved in producing. The interpretation gate decides whether to let that belief through or reduce it.

Three possible outcomes:

- **All rules pass (m_h=0, m_not_h=0, m_theta=1.0):** Pure passthrough. The combined tool evidence flows through unchanged. The gate is transparent.
- **Some rules fail (m_h=0, m_not_h>0):** The gate generates **disbelief** proportional to failure severity: `m_not_h = failure_rate * max_disbelief`. This disbelief is then Dempster-combined with the upstream tool evidence, which **reduces the combined belief**. The more rules fail, the more the tool evidence gets penalized — because the AI's interpretation of that evidence is unreliable.
- **Remediated response:** If the AI's first attempt was blocked and a corrected response was generated, an additional disbelief boost is applied (`remediation_disbelief_boost`). Even a corrected answer carries residual uncertainty from the initial failure.

The key insight: the interpretation node's disbelief **reduces the belief that the tool evidence already established** — both the data quality scores and the geological evidence scores. It doesn't doubt the data or the measurements — it doubts whether the AI correctly used all of that evidence in its answer. Strong amplitude contrast plus good data quality plus a bad interpretation should score lower than the same evidence with a faithful interpretation.

Rules check things like: "Did the AI reference actual tool data?", "Are the coordinates consistent with the survey?", "Did it make claims without supporting evidence?"

#### Real Examples: Interpretation Gate Mass

The interpretation node always has Support=0 — it never generates positive belief. It only adds doubt when rules fail, using `m_not_h = failure_rate * max_disbelief` (default max_disbelief = 0.50):

| Scenario | Pass Rate | Support | Doubt | Uncertainty | Effect |
|----------|-----------|---------|-------|-------------|--------|
| All 9/9 rules pass | 100% | 0.000 | 0.000 | 1.000 | Pure passthrough — upstream evidence unchanged |
| 7/9 rules pass | 78% | 0.000 | 0.111 | 0.889 | Mild penalty — 11% doubt injected |
| 5/9 rules pass | 56% | 0.000 | 0.222 | 0.778 | Significant penalty — 22% doubt |
| 5/9 pass + remediated | 56% | 0.000 | 0.322 | 0.678 | Remediation adds +10% doubt on top |
| 0/9 rules pass | 0% | 0.000 | 0.500 | 0.500 | Maximum penalty — 50% doubt (capped) |

> When 7/9 rules pass (the most common real-world case), the gate injects 11% doubt. This means even with perfect tool evidence (say, 62% support from seismic extraction), the combined score after passing through this gate will be reduced — the AI's interpretation wasn't flawless, so the system docks some confidence.
>
> The remediation case is interesting: if the AI's first attempt was blocked and it tried again successfully (5/9 pass), doubt is 32% instead of 22%. The extra 10% reflects residual uncertainty — "you got it right the second time, but we're less sure because you got it wrong the first time."

> **In plain English:** The tools already answered two questions: "Is the data good?" and "Does the data show something geologically real?" Now the fact-checker asks a third question: "Did the AI actually use those answers correctly in its response?" If the AI ignored the tools, contradicted the measurements, or made claims the data doesn't support, the fact-checker reduces the score. Not because the data or measurements are wrong, but because the AI's use of them is unreliable. If the AI faithfully reported what the tools found, the fact-checker steps aside and the combined evidence score passes through.

#### What About LLM Non-Determinism?

A natural concern: the LLM is non-deterministic. The same question with the same tool results will produce differently-worded responses each time. So where is the consistency?

The answer is that **the evidence floor is deterministic, and only the interpretation penalty varies.**

Here's what happens across two runs with identical data:

| Step | Run A | Run B | Deterministic? |
|------|-------|-------|----------------|
| Seismic extraction mass | Support=0.617 | Support=0.617 | Yes — same data, same score |
| SNR mass | Support=0.700 | Support=0.700 | Yes |
| Combined tool evidence | ~62% belief | ~62% belief | Yes — same inputs to Dempster's rule |
| LLM writes response | "The inline shows a clear reflector at..." | "Examining the seismic section reveals..." | **No** — different wording |
| Validation rules check response | 9/9 pass | 7/9 pass (phrasing triggered a rule) | **No** — depends on text |
| Interpretation doubt | 0% (passthrough) | 11% | **No** — follows from above |
| Final combined belief | ~62% | ~55% | **No** — but bounded |

The tool evidence (62% belief) is identical every time. The only variability is in how much the interpretation gate docks from that floor. And this variability is meaningful — it's measuring something real: "did this particular response faithfully represent the evidence?" A response that carefully cites the tool data should score higher than one that makes loose claims, even with the same underlying evidence.

**The bounds are tight:**
- Best case: all rules pass → 0% doubt → tool evidence passes through fully
- Worst case: all rules fail → 50% doubt (capped) → tool evidence is significantly reduced but not zeroed
- Typical case: 7-8 of 9 rules pass → 5-11% doubt → small, bounded penalty

So the Evidence Support score for the same data will typically land in a narrow band (e.g., 55-62%), not swing wildly. The floor (tool evidence) is fixed; only the ceiling (interpretation quality) moves.

> **In plain English:** Imagine two students taking the same open-book exam with the same reference materials. One writes a precise answer citing specific pages; the other writes a vague answer that's mostly right but sloppy. They should get different grades — not because the textbook changed, but because they used it differently. The textbook's quality is constant. The grade varies based on how well each student used it. VERITY works the same way: the data score is fixed, the AI's use of it is what varies.

### 4. Rule Engine Evaluation (Passthrough)

Records which validation rules passed and failed. **Contributes no Evidence Support of its own** — it's purely a bookkeeping node that documents the rule results.

Mass: `Support=0.000, Doubt=0.000, Uncertainty=1.000`

> **In plain English:** This is the audit log. It doesn't have an opinion — it just records what the fact-checker found.

### 5. Evidence Combination + Final Scoring (Passthrough)

The leaf node of the DAG. Also contributes **no Evidence Support of its own**. Its job is to be the point where all ancestor evidence gets mathematically combined into the final Evidence Support score you see in the UI.

Mass: `Support=0.000, Doubt=0.000, Uncertainty=1.000`

> **In plain English:** This is the jury foreman tallying the votes. The foreman doesn't vote — they just add up everyone else's votes and announce the result.

---

## The Three Numbers: Support, Doubt, Uncertainty

Every node has a **mass function** with three values that always sum to 1.0:

| Value | Symbol | Meaning |
|-------|--------|---------|
| **Support** | m(H) | Evidence that the interpretation is correct |
| **Doubt** | m(not-H) | Evidence that the interpretation is wrong |
| **Uncertainty** | m(Theta) | "We don't know" — remaining ignorance |

Examples:

- `Support=0.72, Doubt=0.03, Uncertainty=0.25` — Strong evidence for, very little against, some unknowns
- `Support=0.00, Doubt=0.00, Uncertainty=1.00` — Passthrough node (total ignorance, no contribution)
- `Support=0.10, Doubt=0.00, Uncertainty=0.90` — Weak evidence, mostly "we don't know yet"

> **In plain English:** Imagine splitting a dollar three ways. Support is money betting "yes." Doubt is money betting "no." Uncertainty is money still on the table — nobody's claimed it yet. More data moves money from Uncertainty into Support or Doubt.

---

## How Evidence Combines: Dempster-Shafer

When multiple evidence nodes feed into a parent, their mass functions are **combined using Dempster's Rule of Combination**. This is not averaging — it's a formal mathematical operation that:

1. **Reinforces agreement** — two independent sources both supporting the same hypothesis strengthen each other
2. **Detects conflict** — if sources disagree, the conflict value (K) rises
3. **Preserves ignorance** — uncertainty doesn't become false confidence through combination

Key properties:
- Adding more agreeing evidence **increases** belief
- Adding conflicting evidence **increases** conflict K, which is surfaced as a warning
- Passthrough nodes (Uncertainty=1.0) are identity operations — they don't change the combined result

### Correlated Source Discounting

If two pieces of evidence come from the **same evidence group** (e.g., two seismic extractions from the same survey), they're discounted before combination. This prevents double-counting — two images from the same dataset aren't truly independent.

Evidence groups: `seismic_view`, `well_data`, `interpretation`, `attribute_analysis`, `spatial_analysis`

> **In plain English:** If two witnesses saw the same event from the same window, their testimony isn't twice as valuable as one witness. But if one saw it from the street and one from a satellite, that's genuinely independent confirmation.

---

## Conflict (K): When Sources Disagree

The conflict value K measures how much evidence sources contradict each other:

| K value | Badge | Meaning |
|---------|-------|---------|
| K < 0.15 | Sources agree | Evidence is consistent |
| 0.15 <= K < 0.35 | Sources partially disagree | Some tension — worth investigating |
| K >= 0.35 | Sources conflict | Significant disagreement — interpretation is suspended |

When K >= 0.35, the system flags the conflict and will not present the result as reliable.

> **In plain English:** If the seismic data says "there's a fault here" but the well data says "no fault," that's conflict. Low conflict means your evidence tells a consistent story. High conflict means something doesn't add up — stop and investigate before trusting the answer.

---

## Chain Decay: Distance Penalty

The further evidence is from the final scoring node (more "hops" in the DAG), the slightly less it contributes. This is **chain decay** — a 1% reduction per hop by default (configurable).

Formula: `decayed_belief = belief * alpha^hops` (default alpha = 0.99)

With 5 hops: belief is reduced by ~5%. With 10 hops: ~10%.

This is deliberately gentle. It models the intuition that evidence passing through many processing steps accumulates small uncertainties.

> **In plain English:** Like a game of telephone — the more people the message passes through, the slightly less reliable it becomes. But unlike telephone, the decay here is tiny (1% per step), because each step is a deterministic computation, not a human retelling.

---

## What the Evidence Support Bar Shows

The Evidence Support range bar in the UI shows two values:

- **Belief** (left edge): The minimum Evidence Support — what the evidence firmly supports
- **Plausibility** (right edge): The maximum Evidence Support — what's possible if all remaining uncertainty breaks favorably

The gap between them is the **ignorance** — the value of gathering more data.

```
|===BELIEF===|~~~~~IGNORANCE~~~~~|---DOUBT---|
0%                                          100%

Belief = 62%         Plausibility = 85%
         |~~ gap = room for more evidence ~~|
```

> **In plain English:** Belief is "what we can prove." Plausibility is "what might be true if we had more data." The gap between them tells you whether it's worth running more tools. A big gap means more data would help. A small gap means you've already gathered enough evidence to be decisive one way or the other.

---

## Thresholds vs. Rules: Two Dials You Control

Evidence Support reflects two independent judgements. Each has its own configuration surface in Settings:

|                   | **Thresholds**                                              | **Rules**                                                             |
|-------------------|-------------------------------------------------------------|-----------------------------------------------------------------------|
| What they grade   | The **data** — tool output quality                          | The **claim** — interpretation fidelity                               |
| Operate on        | Numeric tool results (SNR value, null ratio, correlation r) | Text of the AI's response + session context                            |
| Output            | Mass function `(m_H, m_¬H, m_Θ)` per tool node              | Pass/fail per rule → disbelief at the interpretation gate             |
| How you configure | Numeric ranges per category (e.g., SNR ≥ 25 dB → Support 0.70) | On/off per rule                                                       |
| Settings tab      | Thresholds                                                  | Rules                                                                 |
| Example tweak     | *"Raise the SNR-excellent threshold from 25 to 30 dB"*      | *"Enable VR-W18 so claims with 'likely' get flagged without a CI"*    |

### How they combine

```
Tool runs → raw numeric output
        |
        v
   [THRESHOLDS] decide mass function for this tool
        |
        v
   Per-tool mass (m_H, m_¬H, m_Θ)
        |
        v
   DS combination across tools (multi-evidence fusion)
        |
        v
   Combined evidence mass
        |
        v
   [RULES] evaluate interpretation text → failed rules
        |                              |
        |                              v
        |                      Interpretation gate adds
        |                      m_¬H = failure_rate x max_disbelief
        |                              |
        v                              v
   Dempster's rule fuses evidence mass + interpretation disbelief
        |
        v
   Final Evidence Support: belief, plausibility, conflict K
```

### They are independent

- **Tighter thresholds, same rules** → data needs to be *better* but Claude's interpretation is graded the same.
- **Same thresholds, more rules enabled** → data quality is judged the same, but Claude's interpretation is held to more checks.
- **Both tightened** → maximum scrutiny; Evidence Support drops faster when either the data or the claim falls short.

### Where they meet

They meet **only at Dempster's Rule of Combination**, which fuses two mass functions: (combined tool evidence) ⊕ (interpretation disbelief from rule failures). Before that point they never touch each other.

### Practical intuition

- Claude calls `compute_snr`, gets SNR = 18 dB. **Thresholds** decide whether 18 dB counts as good (→ Support 0.55) or mediocre (→ Support 0.30). That's purely about the data.
- Claude then writes *"excellent signal quality"* without citing the number. **Rules** check: was SNR computed? Did the text qualify with a value? If not, VR-C04 fails → Doubt is added at the interpretation gate.
- **Final Evidence Support** reflects both: the data's own mass plus the penalty from the rule failure.

> **In plain English:** Thresholds grade the data's strength. Rules grade the interpretation's faithfulness to that data. Evidence Support is the fusion of both — tighten either dial and the bar for a high score gets higher.

---

## OSDU Sync Status

Each node can be synced to OSDU/ADME as an Activity:1.2.0 record, creating an auditable provenance chain in the data platform:

| Status | Meaning |
|--------|---------|
| **Synced** | Written to OSDU as an Activity record with a permanent ID |
| **Pending** | Sync is queued or in progress |
| **Failed** | Sync attempted but failed (check credentials/connectivity) |
| **Disabled** | OSDU Activity Sync is turned off in Settings |

Synced records include parent-child links (`ParentActivityID`), so the full evidence chain is navigable in OSDU. This means any auditor can trace exactly how an Evidence Support score was produced — from raw tool calls through validation to the final number.

> **In plain English:** Every step gets filed as a permanent record in the data platform. Anyone can go back later and see exactly what data was used, what checks were run, and how the Evidence Support score was calculated. It's a full audit trail.

---

> 
