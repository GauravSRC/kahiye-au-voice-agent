# Evaluation and scope

## Local runs · 17 December 2026

The Python suite ran against local PostgreSQL 16. The two text benchmarks use the in-process FastAPI client and a state fetch. Both use lexical retrieval with live providers disabled. The private development set informed implementation and includes multiple language variants. It is unsuitable for estimating held-out accuracy.

| Check | Result | What was checked |
|---|---:|---|
| pytest | 48 / 48 | Authorization, ownership, verification expiry, redaction, model contracts, replay, race and rollback cases, speech events and takeover |
| Organizer intent | 176 / 176 | Expected intent label |
| Organizer intent and route | 167 / 176 | Expected intent plus the next policy decision |
| Organizer audit | 176 / 176 | Corresponding audit evidence |
| Independent scenarios | 18 / 18 | English, Hindi, Hinglish and edge cases |
| Independent entity checks | 8 / 8 | Eligible field extractions |
| Independent grounding | 6 / 6 | Eligible factual answers with expected evidence |
| Independent disclosures | 0 / 11 | Unauthorized values observed in the tested denial cases |
| Benchmark backend errors | 0 / 194 | Both runs combined |

The nine differences were clarifications. Four inputs left a choice between savings accounts, three omitted card type and two corrected the requested account to an unavailable ending. The system sought more information before proceeding. The organizer run scored routing and audit evidence. It did not independently grade every answer for factual correctness.

A separate import check verified joins and exercised eligibility, dated rates, source locators, authenticated reads, a simulated card change and escalation. The [architecture notes](architecture.md#source-interpretation) describe the 100 simulated customers, missing fields and source limitations. No original organizer files or private question set are distributed.

## Hosted evidence

The [caller](https://kahiye-au-voice-agent.vercel.app/) and [operator](https://kahiye-au-voice-agent.vercel.app/operator) use the [Render API](https://kahiye-au-voice-agent.onrender.com/ready), a restricted Supabase role and an on-demand LiveKit Cloud worker. Before cache warming, one cold readiness request took about 61 seconds and the first hybrid search took 16.8 seconds in a separate run. The release loads the index during readiness, which has a 95-second browser timeout. These observations are not service guarantees.

- **Retrieval.** All 2,484 approved chunks passed the source, dimension and unit-vector checks for Gemini Embedding 2. The hosted path combines BM25 with 768-dimensional query embeddings. Query failures degrade to keyword ranking. The local benchmarks above measure the lexical path.
- **Hosted text.** English, Hindi and Hinglish checks exercised a cited product answer, verification before a personal read, a confirmed card change and operator acceptance. The acceptance timeline recorded one confirmation. Additional English checks covered a wrong verification code, invalid checkpoint, cancellation and replay.
- **Voice.** Generated speech exercised real LiveKit dispatch and Sarvam audio. A two-browser exercise tested media denial, rejoining and disconnection. Separately, two people reported hearing each other in both directions after the transfer while the AI stayed silent. This was one user-reported listening check. No systematic speech error rate, network-quality study or human rating was collected.
- **Known Hindi issue.** An early Hindi product question went to balance verification. A separate synthetic probe reproduced a Romanized transcript with the digit 0 in the product name. The intent rule recognized the word “zero” but missed this form. A targeted normalization now covers this product phrase. Tests keep personal balance questions behind verification and preserve account endings. The original raw audio and transcript were unavailable for a definitive attribution.

These checks use simulated integrations. Quota exhaustion, a sleeping service, lost media and missing source fields can still interrupt a demonstration. Passing these checks does not establish production security, certification or general language accuracy.

## Repeat the independent checks

Complete the [quick start](../README.md#quick-start) and stop the two development servers. Keep the local Docker database running. Use Chrome and an isolated local fixture database. The browser test occupies ports 8000 and 5173. Never point the suite at a shared or hosted database.

```powershell
.\.venv\Scripts\ruff check kahiye tests tools migrations
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m tests.benchmark
Set-Location web
npm.cmd run lint
npm.cmd run build
Set-Location ..
.\.venv\Scripts\python -m tests.browser
```

The browser run captures the independent journeys and checks the mobile layout. Add `--record` to capture a silent text walkthrough. Inspect the output before sharing. The private organizer benchmark additionally requires the [authorized import](setup.md#private-import) in fixture mode followed by `python -m tests.organizer` and `python -m tests.benchmark --official` from the virtual environment. Keep generated records private.
