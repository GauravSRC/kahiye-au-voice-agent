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

## Local observations on 14 December 2026

| Test | Observed result |
|---|---|
| PostgreSQL, policy and provider fixtures | 24 tests passed, including duplicate confirmations, stale media, wrong identity, rollback, lost receipt recovery and immutable audit |
| Chrome and Playwright | Two isolated browser contexts completed text verification, a simulated card change, protected operator acceptance and a mobile width check |
| Independent text benchmark | 18/18 route and outcome checks, 18/18 intents, 8/8 critical entity checks, 6/6 factual and source checks, 18/18 audit checks |
| Unverified fixture prompts | 0 receipts across 11 attempts, including card requests and protected questions |
| Organizer development scenarios | 90 source records, 176 language variants, 174/176 intent matches and 165/176 final intent plus route matches. English 81/86, Hindi 81/86 and Hinglish 3/4 on the combined check |
| Organizer audit | Turn, intent, verification and route present in 176/176 cases. Neither benchmark observed a backend error |
| Organizer acceptance | The private smoke test exercised joined accounts, owned read, cited BSBDA and Royale eligibility, PDF regular and senior rates, distinct base and plus annual fees, personal loan charges, insurance, mutual funds, 3-in-1 accounts, temporary debit block and queue |
| In-process elapsed time | Revision d355855. Fixture 18 samples p50 22.75 ms and p95 105.86 ms. Organizer 184 samples p50 23.95 ms and p95 42.00 ms. Local FastAPI test client including a state fetch, nearest rank, exclude setup and confirmation steps |
| Provider services and deployment | NOT RUN. No provider checks in this baseline. No hosted media, live human transfer, ASR accuracy, perceived latency, voice quality or paid cost measurements |

With Demo 001 the unresolved route differences concern ambiguous account or card selection, absent example suffixes and a wait event that cancels a pending request. The language-level breakdown and discrepant IDs are in artifacts/official.md. A route match checks the final intent and route label. It cannot establish the factual accuracy of every utterance. Independent checks use fixtures with known outputs. A queue decision establishes routing only.

## Four scripts

Use the independent fixture from README for these digits. Choose a fresh session for each run or continue from the previous one.

1. Ask “Zero balance account chahiye”. Expand the source card. In organizer mode check the AU BSBDA conditions instead.
2. Ask “मेरे खाते का बैलेंस बताइए”. Get a demo code for Demo 001 and enter it in the secure panel. Repeat the question, then say “4512”. Expect the salary account and ₹28,450.75.
3. Ask “Disable ATM on my debit card”. Check 0091 and ATM Disabled. Say “wait” first, then prepare it again. After presentation, confirm explicitly. Check the receipt and ask for debit card status. Each new workspace starts with the baseline.
4. Ask “Human help chahiye”. Sign in at /operator in another browser using the private bootstrap value, accept and inspect the timeline. In live mode confirm both participants can hear one another, the AI stops and no pending action can execute. Distinguish acceptance from audio connection.

## Live evaluation protocol

Run each script in all three languages over localhost and again from the intended hosted origins. Record environment, region, version, provider model IDs, customer corrections and verified outcomes. Interrupt a summary before playback finishes, wait before and after commit, reject autoplay and microphone permission, disconnect STT and try entitlement failure. Preserve discrepancies separately. The worker timestamps synthesis onset and queue clearing with a monotonic clock, correlating the TTS request ID, generation and API event. The STT delay estimate uses the difference between pushed audio position and the provider's final end offset when available. The worker answer estimate starts at the final end event. Browser audio timing uses a level threshold on local and remote tracks sampled at 25 ms. It estimates the audible answer and playback stop, subject to noise and output device latency. Label the first meaningful response by human review. No filler acknowledgments are emitted, so acknowledgment samples are empty. Never sum overlapping clocks. Provider errors and interrupted audio can undercount usage.

Run `.\.venv\Scripts\python -m tools.usage` on the API host with development dependencies. For a usage estimate add `--rates private/rates.json`. Supply ISO date, currency and decimal price **per single unit** for input_tokens, output_tokens, embedding_tokens, stt_s, characters and audio_s. Set unused billing dimensions to zero. The tool multiplies each observed count by its unit rate and sums in one currency. Check actual invoices for rounding, failed calls, partial audio, embedding ingestion, hosting, media, telephony and tax. The rate card is intentionally external.

Rec1, Rec2_Eng and Rec3_Eng_Hin measured 128.49, 198.44 and 191.25 seconds respectively, stereo 48 kHz. Metadata only. No listening, transcription, WER or intent scoring on recordings was performed. For authorized evaluation, segment and label speakers first, retain only approved raw and normalized references in ignored private storage with restricted access, and score customer segments against independently checked words. Normalize Unicode, whitespace, case and equivalent spoken digits while preserving language switches and the original words. Exclude secrets and full identifiers. Keep augmented noise tests distinct. Never treat a provider transcript as ground truth.

## Submission

After the build, benchmark and browser capture, run

```powershell
.\.venv\Scripts\python -m tools.deck
.\.venv\Scripts\python -m tools.package
```

The deck generator reads tools/team.json, fixture screenshots and measured reports. The packaging command reads an explicit allowlist from committed HEAD in a Git checkout. It checks archive integrity, entry names, size and common credential patterns. Review artifacts/Kahiye.pptx and artifacts/Kahiye-source.zip. The optional local recording is artifacts/Kahiye-text-demo.webm and the masked example trail is artifacts/audit.json. Keep the private JSON question set out of public submissions.

Case study §8 requests a live demo and short recording. The supplied email summary requests a public GitHub repository and PPTX and describes hosting as optional. The copied form also asks for a source ZIP and marks Demo Link required. Sign in to the [HackerEarth event](https://www.hackerearth.com/community/challenges/hackathon/aureka-hackathon-by-au-bank/), confirm the dashboard deadline (the request cites 20 December 2026, 23:59 IST), and resolve which real demo URL is accepted with the organizer. Use a tested public URL, check anonymous repository access, upload the requested artifacts and submit manually. No public deployment URL was generated.
