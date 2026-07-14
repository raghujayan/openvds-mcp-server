# VERITY OSDU Discovery Demo — Postman Collection

Demonstrates that VERITY's provenance lives in OSDU as standard `work-product-component--Activity:1.2.0` records, queryable with native OSDU Search — **no custom schema registration required**.

## Why this works without schema registration

OSDU Search indexes the built-in `data.*` fields out of the box, including:
- `data.Source`
- `data.ActivityTemplateID`
- `data.ParentActivityID`
- `data.Parameters[].StringParameter`

The `OSDUActivitySync.build_osdu_record()` helper in the backend duplicates key VERITY signals into `data.Parameters[]` with `VERITY_*` title prefixes. That's what makes them queryable. The full VERITY state (mass function, belief, plausibility) stays in `data.ExtensionProperties.VERITY` — Postman request #5 shows the full payload.

If you later need typed range queries like `belief:[0.5 TO 1.0]`, register the extension schema per ADR-005 in `OSDU_INTEGRATION_ARCHITECTURE.md`.

## Setup (one-time)

1. Import `VERITY-OSDU-Discovery.postman_collection.json` into Postman.
2. Open the collection's **Variables** tab and fill in:
   - `client_id` — Azure AD app registration's client ID
   - `client_secret` — matching client secret
   - `osdu_base_url`, `data_partition`, `token_url` — defaults target Bluware ADME; change if demoing on a different tenant
3. Open the **Authorization** tab → click **Get New Access Token** → **Use Token**. Postman caches it for the session.

## Before the demo

1. Start GeoAgent (`./start-all.sh`) and run an interpretation in the app.
2. Open the **OSDU Activity** tab, copy one `verity_id`'s **OSDU record ID** into the `activity_id` collection variable.
3. Copy the session ID (the conversation's ID in the URL) into `session_id`.

## Running the demo

Run the requests in order — each takes 2–3 seconds and the response is clean JSON you can read aloud:

| # | Request | What it shows |
|---|---------|---------------|
| 1 | **List all VERITY records** | "Every Activity GeoAgent has ever written to OSDU is here — not in our database, in the energy-industry standard platform." |
| 2 | **Records by session** | "Every step of this interpretation — extraction, analysis, validation, remediation — is a separate Activity record. Paste the session ID and OSDU returns the full chain." |
| 3 | **Children of a record** | "OSDU's native `ParentActivityID` field gives us forward lineage traversal. Pick any record and ask OSDU what came from it." |
| 4 | **Critical validation failures** | "Compliance query: show me every time an interpretation hit a CRITICAL validation rule. One HTTP call to OSDU — no proprietary API." |
| 5 | **Fetch full record** | "And here's the full record — `data.ExtensionProperties.VERITY` carries the Dempster-Shafer mass function, belief, plausibility, conflict K. Durable, auditable, portable." |

## Fallback plan

If ADME auth or network flakes on stage:
- Run `curl` from a terminal with a pre-cached token (`osdu-auth.sh` in the dev scripts).
- Show a recorded screen capture of a prior run.
- Live-tail the backend log — every sync prints `Synced VERITY <id> → OSDU <id>`.
