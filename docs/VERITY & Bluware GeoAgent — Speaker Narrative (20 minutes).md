Here's the full narrative as plain text — copy everything below into any editor and print to PDF from there.

------

# VERITY & Bluware GeoAgent — Speaker Narrative (20 minutes)

## How to use this script

Each slide has a target time, an **OPEN** cue for when it first appears, the **narrative** to deliver, and a **TRANSITION** cue into the next slide. Italic lines are stage directions. Pacing assumes ~140 words per minute.

## Timing budget

| Segment                       | Slides | Target | Running |
| ----------------------------- | ------ | ------ | ------- |
| 1. Hook & Agenda              | 1–2    | 2:00   | 2:00    |
| 2. The Governance Gap         | 3–4    | 3:00   | 5:00    |
| 3. The VERITY Framework       | 5–6    | 3:00   | 8:00    |
| 4. OSDU Integration           | 7–9    | 3:30   | 11:30   |
| 5. Inspector & Traceability   | 10–11  | 2:30   | 14:00   |
| 6. Code of Practice + Example | 12–13  | 2:30   | 16:30   |
| 7. Live Demo Video            | 14     | 2:00   | 18:30   |
| 8. Wrap & Close               | 15–16  | 1:30   | 20:00   |

------

## SLIDE 1 · 0:00 – 0:45 — Governing AI Agents in OSDU

**OPEN:** *Stand at the lectern. Let the title hold for a beat before speaking.*

Good morning. Thank you for being here. Over the next twenty minutes I want to answer one question: how do we put an AI agent in front of a geoscientist — let it touch real seismic, real well logs, real interpretations — and produce outputs a regulator would accept?

Because right now, the honest answer from most AI systems is: you can't. Not safely. Not yet. And that gap is the thing we're here to close.

My name is — *[introduce yourself and your role]* — and this is joint work between Bluware and the VERITY project.

**TRANSITION:** Click to the Agenda slide.

------

## SLIDE 2 · 0:45 – 1:30 — Agenda — Six Moves

**OPEN:** *Walk the audience through the card grid left-to-right, top-to-bottom.*

Here's how we'll get there. Six moves.

**One** — the problem. Why you can't trust an unbounded AI agent with geoscience, and the real dollar cost of getting it wrong.

**Two** — the framework. Bluware GeoAgent wired with VERITY. How trust is engineered into every tool call.

**Three** — the OSDU integration. Activity templates, lineage primitives, and how agent work becomes a first-class citizen alongside traditional applications.

**Four** — see it. The VERITY Inspector.

**Five** — defensibility. A Code of Practice, and a worked reservoir-evaluation example.

**Six** — what this means for your team, your platform, and your organization.

**TRANSITION:** "Let's start with why this matters." Click.

------

## SLIDE 3 · 1:30 – 3:00 — Why This Matters

**OPEN:** *Pause briefly before the first hard number.*

Exploration drilling is expensive. An exploratory well at seventeen thousand feet can run thirty-five to sixty-four million dollars. When that well comes up dry because an interpretation was wrong — because someone misread an amplitude anomaly, or a fault that wasn't there, or a formation boundary the data didn't actually support — that's a twenty to fifty million dollar write-off on a single decision.

Now imagine that decision wasn't made by a geoscientist. Imagine it was made, or heavily influenced, by an AI that confidently hallucinated. No trail. No receipts. Just a confident answer.

That's the governance problem. And it's not theoretical — it's the reason most operators today simply refuse to put AI agents on the critical path of subsurface interpretation. Not because they doubt the AI can be useful. Because they doubt they can defend the answer.

**TRANSITION:** "So what exactly is the gap?" Click.

------

## SLIDE 4 · 3:00 – 5:00 — The Governance Gap

**OPEN:** *Point to each of the five card pairs in turn. Don't read every word — land the headers.*

Here are five specific ways ungoverned AI breaks in a geoscience workflow.

**Conflicting data gets silently buried.** A seismic interpretation says fault. A well log says no fault. A pure LLM will confidently pick one. It won't tell you the sources disagreed.

**No accountability trail.** You can't ask an LLM "why did you say that?" and get a reproducible answer. Which means you can't audit it, and you can't show a regulator how you got here.

**Units and coordinates silently drift.** Feet versus meters. Measured depth versus true vertical depth. A bounding box that doesn't match the survey. An LLM can produce grammatically perfect output with all of those errors embedded.

**Hallucinated facts sound identical to real ones.** "The Ness formation shows strong amplitude character in this interval." Beautiful sentence. Did the AI actually measure that? Or did it just sound right?

**And the twenty-to-fifty million dollar result** — dry holes from hallucinated interpretations.

**Every one of these problems has the same root cause:** the AI's output is not structurally tied to the measurements. The math that would tell you "the AI is overstating this" isn't running. That's what VERITY fixes.

**TRANSITION:** "Let me show you what we built." Click.

------

## SLIDE 5 · 5:00 – 6:30 — Bluware GeoAgent + VERITY Framework

**OPEN:** *Introduce the two components side-by-side. The audience needs to know this is real code, shipping.*

Two components. **Bluware GeoAgent** is the agent itself — it takes a geoscientist's question, plans a sequence of tool calls against real OSDU data, and produces an interpretation. It's an agent the way agents are built today: LLM in the loop, MCP tools, function calls.

**VERITY** is the trust layer wrapped around it. Every tool call passes through VERITY. Every result gets scored by deterministic code that has no AI in it. Every interpretation the AI writes gets checked by a rule engine. And every single one of those steps produces a permanent record you can inspect.

The important thing is that these two layers are **separated**. GeoAgent does what agents do. VERITY does what agents can't be trusted to do themselves — grade their own work.

**TRANSITION:** "Here's how trust actually gets inserted." Click.

------

## SLIDE 6 · 6:30 – 8:00 — How VERITY Inserts Trust into Agentic Workflows

**OPEN:** *Walk the three cards left to right. Land the callout at the end.*

Three mechanisms.

**Card one — data-grounded trust.** Tools extract real data from OSDU. Every tool result is scored by deterministic math — support, doubt, uncertainty — running entirely outside the LLM. A rule engine then fact-checks the AI's interpretation against those tool outputs. If the AI overstates what the data actually shows, the Evidence Support score drops. **The AI can only lose points.** It can't talk its way to a higher score.

**Card two — honest about uncertainty.** Every result shows three numbers that sum to one hundred percent: support, doubt, and uncertainty. When the data is thin, the system reports high uncertainty rather than filling the gap with confident-sounding prose. When sources conflict, the system flags the conflict — it doesn't pick a side.

**Card three — OSDU lineage capture.** Every tool call, every interpretation, every score becomes an OSDU Activity record. Parent-child links connect them into a full provenance chain. Any auditor or peer can trace any result back to the raw tool outputs that produced it.

**TRANSITION (callout):** "The AI cannot talk its way to a high Evidence Support score. Trust comes from data, not eloquence." Click.

------



What you're about to watch is a live prospect evaluation on the Volve field. The question being asked — in plain English, across six turns — is: does the Hugin Formation present a viable reservoir interval at the F-11 B location, and how confident can we be in that conclusion? Watch the VERITY panel on the right. It starts at zero. It only climbs when evidence is earned.



## SLIDE 7 · 8:00 – 9:30 — OSDU Activity Model — The Lineage Primitives

**OPEN:** *Point to the left card, then the right card, then the bottom callout.*

Before I show you the sixteen templates, let me ground this in how OSDU itself models provenance. OSDU defines two separate primitives.

**ActivityTemplate** is master data. It's a reusable definition of a workflow step — what parameters the step expects, what kinds they are, how the step is classified. You author it once and reuse it across every run.

**Activity** — the actual name in the schema, not "Activity Instance" — is a work-product-component. It's the transactional record of one specific execution. It captures the parameters that were actually used, the actor, the timestamps, the inputs consumed, and the outputs produced.

Template and Activity sit in **different tiers** of the OSDU data classification. Template is scaffolding. Activity is the immutable record. The Activity references its Template, but they're not mirror images.

**And here's the lineage point** — downstream Work Products like a WellLog or a SampleAnalyses result carry LineageAssertions. Each assertion points at an Activity record ID. It is the Activity record that appears in the lineage graph. Not the Template. The Template shapes how we interpret the Activity; the Activity itself is the lineage primitive.

**TRANSITION:** "So what does VERITY put into that structure?" Click.

------

## SLIDE 8 · 9:30 – 10:45 — 16 VERITY Activity Templates

**OPEN:** *Walk the four columns left to right as one ordered pipeline.*

Sixteen templates, organized as a pipeline. Read left to right.

**Step one, Access.** Six templates for pulling seismic data and computing basic attributes: metadata_query, seismic_extraction, amplitude_analysis, spatial_analysis, coherence_check, snr_computation.

**Step two, Attributes.** Three templates for richer signal characterization: spectral decomposition, RMS amplitude in a time window, and instantaneous attributes from the Hilbert transform.

**Step three, Wells.** Three templates in the well-log domain: log extraction and QC, well-seismic tie by cross-correlation, and formation top identification.

**Step four, Interpret and Validate.** Four templates that form the anti-hallucination pipeline: the LLM interpretation (which is a validation gate, not an evidence source), the deterministic rule engine, the auto-remediation retry, and the final Dempster-Shafer combination that produces the Evidence Support score.

**The orange band below** — VERITY extends stock OSDU Activity 1.2.0 with four fields the standard doesn't carry. The mass function name that binds each template to a deterministic belief function. The evidence group for correlated-source discounting. The compute tier for local, cloud, or HPC routing. And the validation-gate semantics that encode the anti-hallucination pipeline as first-class Activity nodes. These extensions are additive — every VERITY Activity record is still a valid OSDU Activity WPC.

**TRANSITION:** "Here's how GeoAgent actually uses all of this." Click.

------

## SLIDE 9 · 10:45 – 11:45 — How Bluware GeoAgent Leverages the Activity Model

**OPEN:** *Four rows, walk them quickly.*

Four points, fast.

**One**: every agent action becomes an Activity record. Not a log entry, not a transcript line — a first-class OSDU work-product-component.

**Two**: each tool call references an ActivityTemplate that declares its expected inputs and outputs. Examples here are the real snake_case IDs from the codebase. Four of sixteen.

**Three**: lineage is automatic — but here's the technical nuance. Activities don't chain peer-to-peer. Downstream Work Products carry LineageAssertions pointing at the Activity records. Once synced to OSDU, the full chain is navigable.

**Four**: agent work becomes a first-class citizen. When GeoAgent's outputs land in OSDU, they carry the same provenance structure as anything produced by a traditional desktop interpretation tool. There's no "AI asterisk". An auditor cannot tell the difference.

**TRANSITION:** "Now let me show you what this looks like." Click.

------

## SLIDE 10 · 11:45 – 12:45 — From Click to Provenance — The VERITY Inspector

**OPEN:** *Point at each numbered panel in reading order, one beat each.*

This is the VERITY Inspector. Four panels show the round trip from a user click to full OSDU provenance.

**Panel one** — the lineage DAG. Every tool call is a node. Edges show how evidence flows into the final score.

**Panel two** — click any node. The interpretation Activity, fully inspected: the score, the parameters, the AI's actual response.

**Panel three** — a tool's mass function. Compute_SNR takes signal-to-noise in decibels and returns three numbers: support, doubt, uncertainty. Deterministic. No LLM involved.

**Panel four** — the OSDU record. The same node, serialized as an osdu work-product-component Activity 1.2.0. Ready to sync.

**Callout:** Every score in the DAG traces to a deterministic mass function and an OSDU Activity record. No black box.

**TRANSITION:** "Traceability in practice." Click.

------

## SLIDE 11 · 12:45 – 13:45 — Traceability in Practice

**OPEN:** *Brief. This slide is a bridge.*

I'll keep this short because the demo is coming. Three things to notice.

**First** — every score has a paper trail. When the Evidence Support bar reads sixty-two percent, you can click it and see the exact tool outputs, with the exact threshold bins, that produced that number.

**Second** — the paper trail is queryable. Not a log file. Not a JSON dump. OSDU records, with standard LineageAssertions, navigable by any OSDU-compliant tool.

**Third** — this survives the session. When GeoAgent is done and the user closes the browser, the evidence chain doesn't disappear. It's in OSDU. A colleague a week later can inspect exactly how a particular answer was produced.

**TRANSITION:** "Now let me show you the rule engine that makes this defensible." Click.

------

## SLIDE 12 · 13:45 – 15:00 — Code of Practice — Validation as First-Class Lineage

**OPEN:** *Walk the table rows by category, not rule-by-rule.*

A Code of Practice is a customizable deterministic rule set that encodes geophysical constraints. VERITY implements this as twenty rules across seven categories. Every rule that fires becomes part of the Activity lineage.

**Provenance rules** check that numerical values actually came from tools, not from the AI's imagination. **Geological naming rules** check that formation names came from well data. **Data consistency** demands quantitative backing for amplitude claims. **Interpretation logic** requires a tool call behind quality claims like SNR.

**Units must be declared. Coordinates must sit within survey bounds. Vintage alignment** — datasets across time must match.

**Every rule failure is recorded** as part of the Activity lineage record — rule_id, passed/failed, the message, the enforcement tier, and the source. Plus category-specific context. This is what makes the output defensible to a regulator or a peer reviewer. Not "the AI said so" — "the AI said so, and here are the twenty rules it passed, with the exact tool values it cited."

**TRANSITION:** "Let's see this on a real geoscience question." Click.

------

## SLIDE 13 · 15:00 – 16:30 — Reservoir-Interval Evaluation — with Earned Confidence

**OPEN:** *Walk the audience through the worked example without dwelling on the numbers.*

Here's the machinery on a real question: evaluate a reservoir interval at a specific well location and report the confidence.

GeoAgent calls six tools. Survey metadata. Well info. Formation tops. Seismic extraction for the inline and crossline passing through the well. Amplitude analysis. Well-seismic tie.

Each tool result produces a mass function — support, doubt, uncertainty. The amplitude is a three-sigma contrast. The SNR is eighteen decibels. The tie correlates at zero-point-seven-two. These are numbers from the data, not descriptions from the AI.

GeoAgent writes an interpretation. The rule engine checks it against the tool outputs. Seven of nine rules pass — the AI used the tool values correctly but forgot to qualify one confidence claim with a numeric band. That costs eleven percent doubt at the interpretation gate.

The final Evidence Support score, after Dempster-Shafer combination: roughly fifty-five percent. Plausibility eighty-two percent. That twenty-seven point gap is the value of gathering more data. The geoscientist knows exactly what the AI believes, how much it doesn't know, and where running additional tools would help most.

**TRANSITION:** "And now — the live walkthrough." Click.

------

## SLIDE 14 · 16:30 – 18:30 — VERITY Inspector — Live Walkthrough

**OPEN:** *Start the video. Speak over the first few seconds; then let it run.*

I'll let the Inspector do the talking. As the video plays, watch for four things.

A geoscience question going in. A click on a single node that opens the Activity record. The mass function that produced the score, visible in the inspector. And the same node rendered as the OSDU Activity 1.2.0 work-product-component — the record that will sync and live in the platform as an auditable artifact.

*— play video, narrate sparingly —*

What you just saw is the complete round trip. Click, inspect, OSDU record. Every number on screen is traceable to a deterministic mass function. No black box.

**TRANSITION:** "Let's bring it home." Click.

------

## SLIDE 15 · 18:30 – 19:30 — From Hallucinated Interpretations to Auditable Lineage

**OPEN:** *Walk the chevron strip, then hit the three takeaway cards briskly, then land the thesis bar.*

The arc, in four steps.

**The problem** — twenty to fifty million dollar dry holes from hallucinated interpretations. **The mechanism** — deterministic mass functions plus a rule-engine validation gate, running outside the LLM. **The integration** — sixteen VERITY templates extending OSDU Activity 1.2.0, additively. **The outcome** — every score is inspectable, reproducible, and audit-synced.

**Who wins.** The geoscientist gets an answer they can defend, with every tool value visible. The data platform team gets zero schema migration — VERITY extends Activity 1.2.0 additively and uses standard LineageAssertions. The organization gets regulatory-ready provenance, peer-reviewable decisions, and conflict surfaced rather than hidden.

**TRANSITION — land the thesis bar:** "VERITY doesn't ask you to trust the AI. It gives you the receipts. Deterministic math. OSDU-native lineage. No black box." Pause. Click.

------

## SLIDE 16 · 19:30 – 20:00 — Thank You

**OPEN:** *Pause. Hold eye contact with the room.*

Thank you. I'm happy to take questions.

— end —

------

That's the full script. Paste it into Word, Pages, Notes, or any editor and print to PDF for your talk. Good luck.