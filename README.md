# Kahiye · कहिए

An AUreka UC3 prototype for English, Hindi and Hinglish banking conversations. The model proposes an interpretation. The API authorizes every protected read, proposal and mutation. All customer records, verification and service changes are simulated.

[Public source](https://github.com/GauravSRC/kahiye-au-voice-agent) · [Deployment and provider checks](docs/setup.md)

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

## Hosted demo

Open the [customer application](https://kahiye-au-voice-agent.vercel.app/) or [operator console](https://kahiye-au-voice-agent.vercel.app/operator). The free [Render API](https://kahiye-au-voice-agent.onrender.com/ready) can take a minute to wake up. The operator console needs its separate private key. Use only mock data. Do not enter or speak personal banking information.

Ask “Zero balance account chahiye” and open Sources. Verify Demo 001 in the panel, then request a savings balance. If several accounts match, use an ending from the displayed choices. Request a temporary debit card block, review the summary and confirm once. The change applies only to this session. Ask for human help and accept the queued request in the protected console. Text mode demonstrates context transfer. Two-way voice requires the separate speech worker and two microphone-enabled browsers.

The hosted API uses a restricted Supabase role. The four organizer documents have a complete keyword index. During a Gemini embedding quota pause, the application explicitly identifies keyword search and reports `index_ready=false`. A completed Gemini index takes precedence. Check `voice_eligible` before attempting a call. A configured on-demand agent can take up to 90 seconds to join. Registration, joining and audible speech are separate checks.

- [Architecture and requirements matrix](docs/architecture.md)
- [Accounts, private data and deployment](docs/setup.md)
- [Evaluation, four walkthroughs and submission](docs/evaluation.md)
