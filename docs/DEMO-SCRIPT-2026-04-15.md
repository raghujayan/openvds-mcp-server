# GeoAgent Demo Script — Subset of work involved in prospect evaluation at Wells F-11 B & F-11 T2

**Date:** April 15, 2026
**Duration:** ~10 minutes
**Dataset:** Volve field (North Sea), OSDU Azure ADME

**Tagline:** Verifiable Agentic AI for Subsurface

---

## Pre-Demo Checklist

1. Restart the stack: `./start-all.sh`
2. Open GeoAgent UI in browser
3. Create a new conversation (click + in sidebar)
4. Open the **VERITY panel** (Shield icon in header) before Turn 3 so the audience sees it populate live
5. Have this script open on a second screen — copy/paste each prompt, don't type live



"The industry is moving fast toward AI-driven interpretation — every operator wants it, every board is asking about it. But the hard question isn't whether AI can interpret subsurface data. It can.

The question is: can you trust it? Can you audit it? Can you hand that interpretation to a regulator, a partner, or a peer reviewer and show exactly where every claim came from?

That's what we built. GeoAgent is a verifiable agentic AI platform for subsurface. It connects to your OSDU data platform, runs real computation on real data, and every claim earns its confidence through tool-backed evidence — not the model saying 'I think so.'

And critically — this is an extensible platform. Your proprietary workflows, your rock physics models, your company's IP — they plug in as compute agents. The validation framework wraps around them the same way. So you're not replacing your geoscientists' expertise. You're giving it a trust layer and an audit trail.

Let me show you. Five prompts on the Volve field, live. Watch the confidence panel on the right — it starts at zero and only climbs when evidence is earned.

---

## Turn 1 — Well Discovery (NLPO + fast response, no VERITY)

**Copy/paste this prompt:**

```
  List the available wells. Then show me details and formation tops for well 15/9-F-11 B
```

**What happens:**
- Claude calls `osdu_list_wells` (no filter) → lists all Volve wells
- Claude calls `osdu_get_well_info` for F-11 B → well header, coordinates, formation tops

**What to say:**

> "Natural language to the OSDU data platform. No API knowledge needed. Notice there's no VERITY validation overhead — this is pure data discovery, so the system skips validation entirely. Fast response."

**Expected output:**
- Well list (F-1, F-1 A, F-1 B, F-1 C, F-11, F-11 A, F-11 B, F-11 T2, F-12, F-15 D)
- F-11 B details: coordinates (~1.886E, 58.441N), KB elevation, formation tops (Utsira, Hordaland, Balder, Sele, Lista, Ty, Draupne, Hugin with MD depths)

**Audience takeaway:** NLPO — talk to your data platform in plain English.

---

## Turn 2 — Seismic Display (agentic tool selection, no VERITY)

**Copy/paste this prompt:**

```
Extract an inline image at the well location from the VolveCompressedWithCRS survey. Show the formation tops on the section
```

**What happens:** 40 sec

- Claude figures out the inline number from the well coordinates + survey metadata
- Calls `extract_inline_image` → seismic section displayed inline
- Still no VERITY — this is a display operation

**What to say:**
> "The agent figured out which inline to extract from the well coordinates. We didn't tell it a line number — it worked that out from the data. And again, no validation overhead because we're just looking at data, not making claims about it."

**Expected output:**
- Seismic inline image through or near well F-11 B
- Brief factual description (inline number, survey name, sample range)
- No geological interpretation (our prompt fix prevents this)

**Audience takeaway:** Agentic — the AI picks the right tools and parameters autonomously.

---

## Turn 3 — Quantitative Analysis (VERITY activates)

**Copy/paste this prompt:** 35

```
  Now I need quantitative seismic analysis around the Hugin interval. Call extract_window on survey sd://opendes/anothersandbox/VolveCompressedWithCRS with inline_range [10145, 10155], crossline_range [2270, 2280], sample_range [625, 675]. Also call compute_snr with signal_inline_range [10145, 10155], signal_crossline_range [2270, 2280], signal_sample_range [625, 675], noise_sample_range [25, 75]
```

**What happens:**
- Claude calls `extract_window` → amplitude statistics for Hugin interval
- Claude calls `compute_snr` → signal-to-noise ratio in dB
- VERITY activates (analysis tools detected)
- Lineage DAG builds: metadata → extraction → amplitude analysis + SNR computation
- Confidence jumps from ~20% to ~55-65%

**What to say:**
> "Now we're making quantitative claims — and watch the VERITY panel. The moment analysis tools fire, the validation engine activates. Each tool call becomes an evidence node in the lineage DAG. The confidence score is Dempster-Shafer math — not a prompt asking the AI 'how confident are you?'"

**Point out in the VERITY panel:**
- Evidence nodes appearing with belief scores
- Combined confidence climbing
- Evidence groups (seismic_view, seismic_attribute)
- The ignorance percentage — "That tells you how much more data would help"

**Audience takeaway:** Verifiable — every claim backed by tool-computed evidence, with real math.

---

## Turn 4 — Well Calibration + Well-Seismic Tie (cross-domain evidence, confidence climbs)

**Copy/paste this prompt:** 30

```
F-11 B doesn't have sonic logs. Get the DT and RHOB logs from the nearby sidetrack 15/9-F-11 T2 and perform a well-seismic tie through the Hugin interval.
```

**What happens:**
- Claude calls `osdu_get_well_logs` for F-11 T2 → DT + RHOB curves from OSDU Well DDMS
- Claude calls `osdu_get_well_checkshots` for F-11 T2 → 107 MD/TWT pairs
- Claude calls `compute_well_tie` → synthetic seismogram correlated with real trace
- New evidence from independent `well_tie` group → legitimate confidence boost
- Confidence climbs from ~55% to ~70-75%

**What to say:**
> "Notice the agent's reasoning — F-11 B doesn't have sonic logs, so it uses the nearby sidetrack F-11 T2, which has both DT and checkshot data. This is exactly what a geoscientist would do. And because the tie uses F-11 T2's own sonic — not borrowed from another well — the correlation is legitimate. Watch the confidence jump. Dempster-Shafer weights independent evidence groups higher than correlated ones — the well tie is independent from the seismic attributes, so it has disproportionate impact."

**If VERITY blocks or remediates a claim:**
> "See that? Claude tried to make a claim without sufficient tool evidence. VERITY caught it and either blocked it or asked Claude to retry with the right tools. The hallucination didn't reach the user."

**Audience takeaway:** Agentic reasoning across wells + independent evidence matters. The math knows the difference.

---

## Turn 5 — Formation Top Confirmation (cross-validation, confidence climbs)

**Copy/paste this prompt:** 35

```
Confirm the formation tops for 15/9-F-11 B against the GR, RHOB, and DT log curves from F-11 T2.
```

**What happens:**
- Claude calls `confirm_formation_tops` → multi-curve gradient analysis at each of 33 formation top depths
- For each pick, checks whether GR, RHOB, and DT show character changes (gradient spikes)
- Returns `num_confirming_curves` per top (0-3)
- VERITY `formation_pick` mass function fires with real curve confirmation
- Confidence climbs from ~53% to ~65-70%

**What to say:**
> "Until now, the formation tops were just data from OSDU — names and depths. Now the system is validating those picks against actual log curves. If the GR, density, and sonic all show a character change at the pick depth, that's strong confirmation. If nothing changes — the pick might be wrong. This is what a petrophysicist does manually. We're automating it and feeding the result into the confidence math."

**Point out in the VERITY panel:**
- The formation_pick node now has real belief (not 0%)
- The confidence bar jumps
- The "What's Missing" panel updates — formation top confirmation is no longer listed

**Audience takeaway:** Cross-domain validation — well picks verified against log curves, not just accepted from the database.

---

## Turn 6 — Export Report (the closer)

**Click the Export PDF button (download icon in header toolbar)**

1. Optionally edit the report title (e.g., "F-11 B / F-11 T2 Hugin Prospect Evaluation")
2. Keep all sections checked
3. Click "Export PDF"
4. Open the downloaded PDF and show the audience

**What to say:**
> "One click — professional interpretation report. Every claim in this document has a provenance chain. The seismic images are embedded. The confidence scores are computed, not estimated. And critically — no AI touched this report during generation. It's a template-driven assembly of the validated session. What Claude said in the chat, verbatim, with the evidence chain attached. This is what you'd hand to a partner, a regulator, or a peer reviewer."

**Walk through the PDF sections:**
1. **Cover page** — title, date, confidence badge (Belief/Plausibility)
2. **Executive Summary** — evidence sources, DS scores, conflict level, recommendations
3. **Interpretation Record** — verbatim Q&A with embedded seismic images
4. **Evidence Chain** — DAG visualization + evidence table with per-node scores
5. **Data Provenance** — model name, session ID, token usage

**Audience takeaway:** Auditable, reproducible, regulatory-ready.

---

## Backup: If Something Goes Wrong

| Problem | Recovery |
|---------|----------|
| Well list returns 0 | "List all available wells" (no filter) |
| Inline extraction fails | Give explicit inline: "Extract inline 10150 from sd://opendes/converter/VolveCompressedWithCRS" |
| VERITY doesn't activate on Turn 3 | Check VERITY panel is open. The analysis tools should trigger it. |
| Claude adds interpretation on Turn 2 | VERITY should block it — use this as a demo moment: "See? The system caught an unverified claim." |
| Export button greyed out | Need an active conversation selected |
| Images missing from PDF | Images from new conversations (after today's fix) will be persisted. Old conversations won't have them. |

---

## Key Numbers to Have Ready

| Metric | Value | Source |
|--------|-------|--------|
| Volve wells in OSDU | ~10 (F-1 through F-15 D) | osdu_list_wells |
| Hugin Fm depth (F-11 B) | ~3467-3539m MD | Formation tops |
| Hugin TWT | ~2500-2700ms | Sample 625-675 at 4ms |
| F-11 T2 DT range | 2576-4522m MD | Well DDMS |
| F-11 T2 checkshots | 107 points | Well DDMS |
| Expected SNR | 15-30 dB | compute_snr |
| Expected final confidence | 70-75% | DS combination |
| Expected ignorance | 20-30% | 1 - belief - disbelief |

---

## One-Liner USPs (weave into conversation)

- "Every claim has proof — no hallucinated interpretations reach the user"
- "Uncertainty is a feature — ignorance gaps tell you where to acquire data"
- "Trust the pipeline, not the model — deterministic validation, not AI self-grading"
- "Claims must earn delivery — no tool evidence, no confidence score"



the geological assessment of the Hugin Formation reservoir at the F-11 B / F-11 T2 well location.                                                                                                                                       It's not confidence about any single claim. It's the Dempster-Shafer combined belief across all evidence nodes in the    DAG that the 

subsurface interpretation delivered in the chat is supported by tool-computed evidence

. In this demo    session, that interpretation includes:                                                                                                                                                                                                      1. 

The Hugin Formation is present

 at the stated depths (supported by formation tops)    2. 

The seismic data quality is adequate

 at this location (supported by SNR = 17.9 dB)           3. 

The seismic character is as described

 (supported by amplitude statistics)    4. 

The well logs and seismic are consistent 

(supported — weakly — by the well tie at r=0.37)                                                  So "53% belief, 70% plausibility" means:                                                                                                                                                                                 - 

53%

: The evidence positively supports the interpretation                                                                  - 

70%

: The upper bound if you resolve remaining uncertainty in the interpretation's favor    - 

The 17% gap

 (plausibility minus belief) is ignorance — things that 

could

 support or refute but haven't been measured      yet                                                                                      - 

Conflict 0.22

: Some evidence partially disagrees (the weak well tie vs the good SNR)                                                                                                                                                      The key VERITY insight: this is 

not

 Claude saying "I'm 53% confident." It's the deterministic pipeline saying "53% of    the evidence mass supports the claims Claude made, given the tools that were actually run." Claude's opinion is    irrelevant — only tool-computed values contribute.
