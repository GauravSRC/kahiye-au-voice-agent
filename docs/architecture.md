# Architecture and requirements matrix

The starting branch was main with no commits or tracked files. Its configured remote is GauravSRC/kahiye-au-voice-agent. The original Usecase 3_BharatVoice directory and editor settings stay local. The supplied Case_Study…docx, Test Cases.docx, workbook and four banking sources informed the implementation. A separate older detailed brief, proposal deck, AWS manual and organizer emails were absent. Submission details beyond the case study come from the project request.

## Trust and state

```mermaid
flowchart LR
 B[Vercel caller] <-->|WebRTC| L[LiveKit Cloud]
 O[Vercel operator] <-->|WebRTC| L
 L <--> W[LiveKit Agents worker]
 W <-->|Audio| S[Sarvam]
 W -->|Assigned bearer| A[Render FastAPI]
 B -->|Call bearer| A
 O -->|Operator bearer| A
 A --> G[Interpret and authorize]
 G --> M[Gemini adapter]
 G --> P[Bank policy and reviewed answers]
 P --> D[(Supabase private schema)]
```

A call creates its own random workspace, room and signed bearer. The browser stores tokens in memory and sends Authorization headers. Exact origin CORS and absence of ambient cookies avoid third-party cookie and form CSRF dependencies. Caller grants permit microphone publication and subscription in a single room. The worker registers outbound and exchanges its internal credential and matching dispatched room/call pair for a short-lived worker token. Its image contains only contracts and voice code. Verification and takeover routes check role. Only the accepting operator session can fetch its timeline. Anyone with the manually configured operator secret can sign in, so access is for a controlled demonstration.

The POST /events contract is in kahiye/contracts.py. It uses interaction, event and generation UUIDs, expected version, kind, language and finalized transcript. Proposal and checkpoint bind confirmation. The server serializes events with a PostgreSQL row lock, rejects extra fields and partials, redacts long digit runs before interpretation, and emits bounded speech templates with source or outcome references. Language detection uses script, vocabulary and language hint. LangGraph routes interpretation through authorization. The optional model handles unmatched intents using a restrictive schema. No model field can supply a customer ID, execute a change or create confirmation evidence. Approved KB text stays out of prompts. Hybrid mode combines BM25 and 768-dimensional Gemini Embedding 2 unit vectors in PostgreSQL JSON. Offline mode uses lexical retrieval. Reviewed paragraph anchors and structured rate qualifiers constrain rendering. Coverage is narrower than the full source library.

The worker uses the pinned standalone Sarvam stream inside an AgentServer job. A final transcript and an end-of-speech event for the active utterance are both required. They can arrive in either order. A new speech start stops the queued AudioSource and supersedes outstanding generation work. The worker checks its generation again before sending synthesized frames. The worker reports queue drain as timing only. Voice callers explicitly acknowledge the on-screen summary, then press Confirm for its current checkpoint. A new utterance, interruption or connection change invalidates that proposal. Text sessions acknowledge presentation after displaying the summary. Voice callers cannot submit worker events. Operator acceptance and cancellation use the same row lock. Voice acceptance enters connecting. Both browser sessions must report a published mic and a playing remote track on the same attempt before the API reports connected. These observations cannot prove the humans heard each other. Failure or lease expiry returns the request to the queue. Rejoining uses a fresh identity. Text acceptance has no audio state. Pending changes expire after 90 seconds or earlier authentication expiry. Actual provider disconnection ends the stream. The user can reconnect explicitly. See the [Sarvam endpointing contract](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming) and [LiveKit turn handling](https://docs.livekit.io/agents/logic/turns/).

Prepare stores the scope, internal resource, normalized field and value, source revision, state version, summary and expiry. The execution transaction checks them again, reads back the overlay, and appends an audit record. One proposal can commit once. A repeated identical event returns the stored receipt, while changed content is rejected. A server exception rolls back the transaction. After an uncertain transport result read GET /results/{proposal UUID} with the original bearer before doing anything else. The API models a local transactional bank, so no external bank can leave an independently pending debit. A post-commit cancellation preserves the receipt. The demonstration never reverses blocks.

Caller verification has a six-digit random simulated inbox, keyed verifier, 120-second lifetime, three attempts, five requests per call and five-second resend delay. Verification lasts at most five minutes. A new challenge resets identity, context, receipt and pending action. Maximum duration is 20 minutes for text, 10 for voice and three concurrent voice sessions. Rate limits are local to the API process. A sweep expires proposals and calls, removes expired overlays and requests live room deletion. Raw calls and full transcripts are excluded from the audit. Short masked clarification, routing and handoff context can persist while the call is active. Audio may reach STT before spoken digits can be recognized or redacted. Regex masking cannot catch every verbal form. Use synthetic identities exclusively. The private schema, revoked grants and triggers protect against application audit edits. Database owners can administer the records.

## Source interpretation

Customer_Master and Data Dictionary map CIF to a hashed internal customer, profile aliases to rows, account identifiers to separate owned products, and Last_5_Transactions to those accounts. Card IDs include dataset, customer, type and slot. IDs remain strings, amounts use integer paise, and missing values remain unknown. Native Excel dates, DD-Mon-YYYY and ISO date strings represent banking calendar dates. Query windows use IST. Audit timestamps use UTC. Equal transaction dates sort by descending source row as a deterministic tie-breaker. An aggregate is an exact sum of present paise fields with no interest assumption. Import hashes select immutable snapshots. Unchanged documents reuse existing chunks. DOCX paragraph numbers count top-level paragraphs including empty ones. Tables retain header and cell arrays. PDF page/table/row numbers start at one.

The organizer run found 100 customers, 177 accounts, 1,742 transactions, 67 aggregate FDs, 52 loans, 79 debit and 82 credit cards. All transactions joined. The 25 data issues were absent credit-card variants. No uncached formula, orphan or ambiguous date blocked the import. Acct Debit card Mapping describes a variant, with no individual link from a specific account to the customer's card. Customer_Master lacks salary flags, FD account numbers, per-FD lists, transaction timestamps, actual settlement, exact payouts, minimum dues and initial block status. Test Cases §§1–6 ask for some of these. Prefer clarification or assisted service when insufficient. The CASA+TD FD senior benefit section and Assets personal loan ¶12 contain indicative marketing figures. The rates PDF pp. 2–3 has dated tenure rows and loan caps. Use the latter for supported numeric answers. Current pricing remains unknown.

## Coverage

| Source | Implementation | Acceptance evidence | Status |
|---|---|---|---|
| Case study §§3–5, Test Cases §8 | knowledge.py, ingest.py, BSBDA and Royale eligibility, callable FD month ranges | Browser citation, injection and rate boundary tests, organizer benchmark | Local subset |
| Test Cases §§1–3, §7 | bank.py, session-bound savings, FD, EMI, loan and aggregate reads | test_categories, test_ownership_and_inbox, scenario groups | Local, source gaps above |
| Test Cases §§4–5, C, H | policy.py, card controls, proposal revision, overlay and receipt | test_race_and_reconcile, correction, media, expiry and rollback tests | Local simulated writes |
| Test Cases §6, A, B, D–F | workbook.py, transactions by date and direction, clarification and corrections | test_categories, test_correction_and_channel_choices, private scenarios | Partial natural-language and date filtering |
| Case study §6, guardrails §11 | auth.py, separate grants, deterministic gates, private audit | ownership, expiry, replay, rollback and append-only tests | Tested cases only |
| Case study §4, Test Cases G | api.py, worker.py, operator.tsx | Chrome two-context simulation, room token and takeover tests | Queue, denial and browser recovery tested locally. Hosted human audio pending |
| Case study §§5,7,9 | language.py, worker.py, browser audio observations | Three text categories and synthetic final-event tests | Synthetic speech loop tested. Human experience pending |
| Case study §8 | tests/scenarios.py and benchmark.py, presentation and source packaging | Local reports, sample audit, slides and walkthrough | External submission pending |

Each supplied scenario maps individually to a paragraph, expected intent and decision, observed result and status in the private generated official.json. No organizer transcript is bundled with the public project.

## Service health and call ownership

The API validates required settings at import. /health proves HTTP liveness. /ready separates database connectivity, data selection, matching index, model configuration, registration within 30 seconds and on-demand dispatch eligibility. Provider settings alone cannot establish usable quota. A database outage returns 503 with explicit unavailable fields. Missing worker or incomplete embeddings leave HTTP running.

The API issues a 60-second room-scoped caller JWT with a single named dispatch. The first join creates the room. The API serializes voice capacity and accepts one authenticated assignment for that interaction and room. A sleeping hosted worker needs an explicitly configured deployment ID. The ID identifies operator-verified deployment configuration. It does not assert a running process. The worker reports registration once on hosted startup and renews a per-call lease after publishing audio. Self-hosted workers continue periodic registration.

An unclaimed call expires after 90 seconds. A missing lease expires after 35 seconds plus a cleanup sweep of up to 10 seconds. Cleanup discards proposals, closes abandoned rooms and retains the audit trail. Callers can start a fresh session. The worker stops on handoff. Operator acceptance has a separate attempt ID and requires fresh media reports from both browsers. Check speech and listening in each direction with two people before marking audio verified.
