# Kahiye · कहिए

**Multilingual AI Banking Voice Agent**

Natural multilingual banking conversations with grounded answers, secure service actions, and contextual human handoff.

[Open the customer app](https://kahiye-au-voice-agent.vercel.app/) · [Operator console](https://kahiye-au-voice-agent.vercel.app/operator) · [Source on GitHub](https://github.com/GauravSRC/kahiye-au-voice-agent)

A caller starts with a product question, switches to Hindi to ask about a balance and needs help with a card. A menu-driven IVR makes that caller choose departments and repeat details. Kahiye, built for AUreka 2026 UC3, keeps the conversation and verification state together across those steps.

All accounts, verification codes and service actions are simulated. **Gemini can propose what a caller means. Only server-side policy can authorize a read or commit a change.**

## Live demo

1. Open the customer app. Allow up to 95 seconds for the free Render service to wake up and load the index. Choose English, Hindi or Hinglish.
2. Select **Zero balance account** to see a cited answer without signing in. For speech, start a fresh call, allow the microphone and enable audio. Use headphones. Text works without microphone access.
3. Select **Demo 001**, choose **Get demo code** and enter the simulated inbox code in the verification panel. Keep it out of speech. Use only demo data.
4. Ask for human help. An authorized operator signs in separately to see the queue and accept the handoff. The access key is private because the desk exposes call context and the audit timeline.

Live voice and model calls depend on free minutes, quota and credits. The [local demo](#quick-start) works without provider accounts or organizer files.

## Banking journeys

| Try saying | What happens |
|---|---|
| “Can I open an account without a minimum balance?” | The API checks approved product material and shows a source reference. |
| “Mera savings account balance batao.” | The API requires verification and asks which account if several match. The same ownership checks protect EMI details. |
| “Disable ATM on my debit card.” | Review the card, channel and proposed change. Confirm once or cancel. A successful change produces a receipt for this session. |
| “मुझे किसी प्रतिनिधि से बात करनी है।” | The agent stops. The accepting operator receives the unresolved request, verification status and masked outcomes. |

Each call has an isolated workspace. A proposal expires, binds to the current state and cannot be applied twice. A correction or interruption can invalidate it. The audit trail records decisions and outcomes. Missing evidence leads to clarification or assisted service.

![A cited product answer in the independent local demo](docs/images/knowledge.png)

![Reviewing a simulated ATM change before confirmation](docs/images/proposal.png)

*Chrome captures from the independent synthetic fixture.*

## Architecture

```mermaid
flowchart TD
    B["Vercel · Caller and operator browsers"] -->|HTTPS| A["Render · FastAPI"]
    A <-->|Interpretation and embeddings| G["Gemini"]
    A --> P["Verification and banking policy"]
    P --> D[("Supabase · Private PostgreSQL schema")]
    B <-->|WebRTC| L["LiveKit Cloud"]
    L <--> W["Hosted Python voice agent"]
    W <-->|Speech recognition and synthesis| S["Sarvam"]
    W -->|Authenticated events| A
```

Text and finalized speech use the same event contract. LangGraph routes each turn through deterministic checks. PostgreSQL serializes confirmation and cancellation, stores session changes separately from baseline records and preserves audit events. The model has no database credentials or banking tools.

| Layer | Tested stack |
|---|---|
| Browser | React 19.3.1, TypeScript 5.9.3, Vite 7.3.8, LiveKit client 2.26.3 |
| API and data | Python 3.12, FastAPI 0.168.0, LangGraph 1.3.3, SQLAlchemy 2.0.59, Alembic, PostgreSQL |
| Interpretation and retrieval | Gemini 3.5 Flash-Lite, Gemini Embedding 2 at 768 dimensions, BM25 |
| Audio | LiveKit Agents 1.9.2, Sarvam Saaras v4 realtime transcription and Bulbul v3 speech synthesis |

## Evaluation

Local development runs on 17 December 2026 used PostgreSQL and lexical retrieval, without live model or speech calls.

| Check | Observed |
|---|---:|
| Automated Python tests | 48 / 48 passed |
| Supplementary fixture scenarios | 18 / 18 matched |
| Organizer intent | 176 / 176 matched |
| Organizer intent and route | 167 / 176 matched |
| Fixture grounding checks | 6 / 6 passed |
| Unauthorized disclosures in tested cases | 0 / 11 observed |

Nine routing differences were clarification requests for ambiguous accounts, unspecified card types or unavailable account endings. These measurements describe a development set. They do not estimate production accuracy or speech quality. See [evaluation conditions and hosted checks](docs/evaluation.md).

## Quick start

Use Python 3.12, uv 0.8.12, Node.js 22.22.0, npm 10 and Docker with Linux containers. From a fresh checkout or extracted ZIP, run in PowerShell at the project root. Setup reads [the template](.env.example) and generates private local credentials once.

```powershell
uv sync --locked --all-extras
.\.venv\Scripts\python -m kahiye.setup
docker compose up -d --wait db
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m kahiye.ingest
.\.venv\Scripts\python -m uvicorn kahiye.api:app --port 8000 --no-access-log
```

In a second terminal from the same root, start the frontend.

```powershell
Set-Location web
npm.cmd ci
npm.cmd run dev
```

Open [localhost:5173](http://localhost:5173). Ask about a zero-balance account, verify **Demo 001** and try “Mera balance 4512 batao”. This account ending belongs to the independent fixture. Stop both servers with Ctrl+C and stop PostgreSQL with `docker compose stop db`.

## Deployment and limits

- Vercel serves both interfaces. Render Free can sleep between requests. LiveKit may start a worker on demand. Speech requires available provider credits and a working microphone.
- The hosted index covers **2,484 / 2,484 chunks** from four approved sources. Search combines keyword and vector scores. A failed query embedding leaves keyword search with a degraded status. Source coverage limits which answers the API can render.
- Two participants reported that they heard each other after handoff and the AI stayed silent. This single listening check does not measure call quality across devices or networks.
- Hindi speech can arrive as mixed-script text with digits. A regression test covers a zero-balance product question that previously prompted verification. Other recognition errors remain possible.

[Architecture and trust boundaries](docs/architecture.md) · [Private import and deployment runbook](docs/setup.md) · [Evaluation](docs/evaluation.md)

Kahiye is an independent AUreka hackathon prototype with simulated banking integrations. It is not a production banking service and has no implied AU Bank endorsement or certification.
