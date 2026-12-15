# Kahiye · कहिए

An AUreka UC3 prototype for English, Hindi and Hinglish banking conversations. The model proposes an interpretation. The API authorizes every protected read, proposal and mutation. All customer records, verification and service changes are simulated.

[Public source](https://github.com/GauravSRC/kahiye-au-voice-agent) ? [Deployment and provider checks](docs/setup.md)

## Local text demo

From the repository root in PowerShell, use Python 3.12, uv 0.8.12, Node 22.22 with npm 10 and a running Docker Desktop Linux engine. The setup command creates private, random secrets in two ignored local files. Run it once.

```powershell
py -3.12 -m pip install uv==0.8.12
uv sync --locked --all-extras
.\.venv\Scripts\python -m kahiye.setup
docker compose up -d --wait db
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m kahiye.ingest
.\.venv\Scripts\python -m uvicorn kahiye.api:app --port 8000 --no-access-log
```

In a second terminal run

```powershell
Set-Location web
npm.cmd ci
npm.cmd run dev
```

Open [Kahiye](http://localhost:5173). Try “Zero balance account”, get the simulated code for Demo 001, verify in the panel and ask “Mera balance 4512 batao”. Select **End session** before starting voice. The independent fixture works without paid API access after installation.

## Implementation status

The [Vercel caller](https://kahiye-au-voice-agent.vercel.app/) and [operator](https://kahiye-au-voice-agent.vercel.app/operator) addresses are for the frontend preview. Both pages passed anonymous load and reload checks. The hosted API, database and worker remain blocked. Use the local demo for working banking flows. The operator password stays private.

Implemented the shared turn API, server-owned verification, seven read categories, debit channels, temporary and permanent blocking, contextual queue, operator console, source ingestion, and a separate LiveKit worker. Local PostgreSQL, Chrome text journeys and adapter fixtures have been exercised. Live mode uses Gemini for uncertain intents and knowledge retrieval. A hosted release requires separate API, worker and database checks. The official test set exposes gaps in routing and data coverage. See the evaluation guide for measured outcomes.

- [Architecture and requirements matrix](docs/architecture.md)
- [Accounts, private data and deployment](docs/setup.md)
- [Evaluation, four walkthroughs and submission](docs/evaluation.md)
