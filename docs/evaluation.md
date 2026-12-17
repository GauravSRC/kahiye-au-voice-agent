# Evaluation and submission

## Reproduce the development run

Use a local development database with the README dependencies and migrations. Stop other servers on ports 5173 and 8000 before browser testing. Run from the repository root in PowerShell.

```powershell
.\.venv\Scripts\ruff check kahiye migrations tests tools
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m kahiye.ingest
.\.venv\Scripts\python -m tests.benchmark
Push-Location web
npm.cmd ci
npm.cmd run lint
npm.cmd run build
Pop-Location
.\.venv\Scripts\python -m tests.browser --record
```

Playwright uses installed Chrome. For recording, install the matching ffmpeg binary with `.\.venv\Scripts\playwright install ffmpeg` if missing. Only the caller page is recorded. CSS conceals the simulated code before issuance, and the verification field uses password entry. Screenshots show only closed verification challenges. This is a silent text simulation. With authorized local organizer resources also run

```powershell
.\.venv\Scripts\python -m kahiye.ingest --official
.\.venv\Scripts\python -m tests.organizer
.\.venv\Scripts\python -m tests.benchmark --official
```

The last command writes private question text in artifacts/official.json. Keep that folder access-controlled and out of Git. The matching Markdown reports contain per-language and group totals. Expected outcomes are engineering labels informed by the supplied prompts and available records. The organizer supplied questions without a scored answer key. The source locator uses one-based DOCX paragraphs. The short scenario ID uses the zero-based paragraph index. H groups four Hinglish examples under one heading. Compare the per-record expectations to distinguish the actual journey. Test cases guided development. No held-out accuracy estimate is available.

## Local regression results on 17 December 2026

| Local test | Observed result |
|---|---|
| PostgreSQL, policy and provider mocks | 47 tests passed. Includes hosted assignment, stale worker expiry, managed credentials, database outages, stale events, duplicate confirmation, identity changes, rollback, receipt recovery, both STT event orders, takeover failure and lease expiry |
| Independent questions | 18/18 outcomes, 18/18 intents, 8/8 critical entities, 6/6 factual checks with sources, 18/18 audit checks |
| Unverified prompts | 0 failures across 11 attempts checking verify routing, citations, sensitive values, identity, proposals, overlays and receipts |
| Organizer routing | 90 source records and 176 language variants. 176/176 intent matches and 167/176 intent plus route matches. English 82/86, Hindi 82/86 and Hinglish 3/4 |
| Organizer audit | 176/176 recorded intent, verification and route. Neither benchmark observed a backend error |
| Private data rehearsal | A separate local database copied 100 customers, 457 products, 1,742 entries and 2,484 chunks. Its restricted role served cited answers, an owned read, a verified card block, queue, acceptance, timeline and heartbeat |
| In-process times | Release working tree based on f73f204. Fixture 18 samples, p50 265.65 ms and p95 415.91 ms. Organizer 184 samples, p50 208.20 ms and p95 543.86 ms. FastAPI test client including state fetch. Nearest rank. Excludes setup and confirmation |

A routing match establishes an intent and route label. Factual checks use known fixture outputs. Queue entry proves routing. The original 11 differences were reviewed with expectations unchanged.

| Cases | Explanation |
|---|---|
| 102 English and Hindi | Fixed. A pause followed by a question about which card now asks for clarification |
| 2 and 72 in both languages | Two accounts match Demo 001. Remaining balance and latest debit require account selection |
| 59 in both languages and 115 Hinglish | Card type unspecified. A block would be unsafe |
| 100 in both languages | The corrected ending 4512 belongs to the independent fixture. The organizer profile lacks it |

## Four local fixture scripts

Use the independent fixture from README for these digits. Choose a fresh session for each run or continue from the previous one.

1. Ask “Zero balance account chahiye”. Expand the source card. In organizer mode check the AU BSBDA conditions instead.
2. Ask “मेरे खाते का बैलेंस बताइए”. Get a demo code for Demo 001 and enter it in the secure panel. Repeat the question, then say “4512”. Expect the salary account and ₹28,450.75.
3. Ask “Disable ATM on my debit card”. Check 0091 and ATM Disabled. Say “wait” first, then prepare it again. After presentation, confirm explicitly. Check the receipt and ask for debit card status. Each new workspace starts with the baseline.
4. Ask “Human help chahiye”. Sign in at /operator in another browser using the private bootstrap value, accept and inspect the timeline. In live mode confirm both participants can hear one another, the AI stops and no pending action can execute. Distinguish acceptance from audio connection.

## Live evaluation protocol

Run each script in all three languages over localhost and again from the intended hosted origins. Record environment, region, version, provider model IDs, customer corrections and verified outcomes. Interrupt a summary before playback finishes, wait before and after commit, reject autoplay and microphone permission, disconnect STT and try entitlement failure. Preserve discrepancies separately. The worker timestamps synthesis onset and queue clearing with a monotonic clock, correlating the TTS request ID, generation and API event. The STT delay estimate uses the difference between pushed audio position and the provider's final end offset when available. The worker answer estimate starts at the final end event. Browser audio timing uses a level threshold on local and remote tracks sampled at 25 ms. It estimates the audible answer and playback stop, subject to noise and output device latency. Label the first meaningful response by human review. No filler acknowledgments are emitted, so acknowledgment samples are empty. Never sum overlapping clocks. Provider errors and interrupted audio can undercount usage.

Run `.\.venv\Scripts\python -m tools.usage` on the API host with development dependencies. For a usage estimate add `--rates private/rates.json`. Supply ISO date, currency and decimal price **per single unit** for input_tokens, output_tokens, embedding_tokens, stt_s, characters and audio_s. Set unused billing dimensions to zero. The tool multiplies each observed count by its unit rate and sums in one currency. Check actual invoices for rounding, failed calls, partial audio, embedding ingestion, hosting, media, telephony and tax. The rate card is intentionally external.

### Hosted checks

On 17 December the existing Render Free web service recovered after clearing its Docker Command. Docker reproduced an OCI executable lookup failure with the old period override. A separate check verified the real container start on the image default command. Render reported Live and served /health. The restricted Supabase runtime accessed the private schema through the Session Pooler. Source comparison verified all 2,484 keyword chunks and all 2,299 mock customer, product and transaction rows.

On this run, Gemini accepted 1,000 more embeddings including a final 40-item batch. The staged set contains 1,976 normalized, compatible vectors. The 508 remaining chunks require more free quota. The API explicitly permits the separately validated keyword set. A Docker rehearsal with the restricted hosted login exercised all three languages, confirmed one action per session, rejected a wrong code and recovered the original receipt on replay. The container reported 155.9 MiB after startup and 163.3 MiB after these sessions under a 512 MiB cap.

Use the public caller and operator links in the README. Start with knowledge, then verify Demo 001 and select an owned account ending. The independent fixture ending below does not apply to organizer profiles. Request a temporary debit block and check a single audited receipt. Queue human help, sign in on another browser and accept. Record text acceptance separately from room attachment and audible two-way speech. Keep timestamped hosted results and limitations in the private submission report.

### Local media and provider checks

The Gemini probe returned an allowed intent and separate 768-dimensional vectors for two documents and one query. A private staged index stopped at 976/2,484 chunks on a daily limit of 1,000 embedding requests. The previous lexical selection remained active. The speech probe synthesized and recognized a generated clip using Sarvam.

A synthetic English question through local Chrome, a Docker worker, LiveKit Cloud, Sarvam and a local live API with independent profiles produced a citation. For this **one** turn the API measured 4,120 ms including 4,036 ms for the Gemini query vector. Browser level detection estimated 11,138 ms from last local voice to first remote sound. This cannot establish normal speech latency.

Caller microphone denial returned the browser to Start call. With browser playback blocked, a verified synthetic ATM request kept Confirm locked until visible review. One explicit confirmation produced a receipt. An operator denial returned a call to the queue. An operator rejoined and leaving audio returned the call to the queue. Both browser contexts detected non-silence in one run. The second detector missed the signal in a repeat. Some Playwright sessions stalled during cleanup and were stopped after checking call state. No human audibility result is claimed.

The original worker reached a Docker stats sample of 644.1 MiB. The thread executor sampled 464.9 and 466.1 MiB during two single-call runs on an uncapped engine. These samples do not establish maximum use. The worker stopped with exit code zero. Render, Supabase, end-to-end hosted tests, two-person speech and hosted restart checks remain blocked on service access and funding.

### Recording analysis

Run `python -m tools.recordings` with the development dependencies. Decoded 48 kHz stereo PCM was measured in adjacent 20 ms windows. Quiet means RMS below −42 dBFS across both channels. Runs include quiet windows at either edge.

| Clip | Seconds | RMS p10 / p90 dBFS | Quiet | Runs ≥0.5 s | Longest | Samples ≥0.999 magnitude per million |
|---|---:|---|---:|---:|---:|---:|
| Rec1 | 128.49 | −97.6 / −14.0 | 43.1% | 25 | 4.18 s | 0.49 |
| Rec2_Eng | 198.44 | −97.5 / −11.3 | 41.8% | 39 | 3.30 s | 0.31 |
| Rec3_Eng_Hin | 191.25 | −98.4 / −12.8 | 40.7% | 37 | 3.12 s | 0.00 |

Channel correlations rounded to 1.0000 in all three files. Do not assume separate speakers per channel. The longest low-energy interval lasted over four seconds, which makes delayed replies worth testing. The threshold cannot establish speaker intent or clipping distortion. No reviewed reference transcripts were available. WER is unscored. No recording was uploaded.

## Submission

After the build, benchmark and browser capture, run

```powershell
.\.venv\Scripts\python -m tools.deck
.\.venv\Scripts\python -m tools.package
```

The deck generator reads tools/team.json, fixture screenshots and measured reports. The packaging command reads an explicit allowlist from committed HEAD in a Git checkout. It checks archive integrity, entry names, size and common credential patterns. Review artifacts/Kahiye.pptx and artifacts/Kahiye-source.zip. The optional local recording is artifacts/Kahiye-text-demo.webm and the masked example trail is artifacts/audit.json. Keep the private JSON question set out of public submissions.

The copied form calls for the repository link, PPTX, source ZIP and Demo Link. The case study also requests a short recording. Withhold the [HackerEarth submission](https://www.hackerearth.com/community/challenges/hackathon/aureka-hackathon-by-au-bank/) until the public caller URL passes the hosted checks. The silent local recording covers text only.
