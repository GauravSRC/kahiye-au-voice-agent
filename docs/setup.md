# Local and hosted setup

## Development machine

Tested on Windows PowerShell 5.1 with Python 3.12.3, uv 0.8.12, Node 22.22.0, npm 10.9.2 and PostgreSQL 16 through Docker Desktop. Use the lockfiles. The browser uses livekit-client 2.26.3. Version 2.17.2 has an npm deprecation for Chrome 160+ media subscriptions. The updated dependency requires Node 22.22 or later. Linux users can replace `.venv\Scripts\` with `.venv/bin/`, `py -3.12` with `python3.12` and `npm.cmd` with `npm`.

Run README setup first. The setup module reads [.env.example](../.env.example) and uses Python secrets.token_urlsafe for independent database, signing, operator and worker credentials. It refuses existing files. Use a private editor, keep values out of chat, terminals, screenshots and commits. Inspect system environment variable **names** for overrides before switching projects. Process variables take precedence over dotenv. Keep the API and worker on separate services. Give the worker only the keys listed for it. Never source the API environment into its process.

## Private import

Set RESOURCE_DIR in the API .env to the organizer folder or a parent such as resources. Quote paths with spaces. The default is "Usecase 3_BharatVoice". In a root PowerShell terminal run

```powershell
.\.venv\Scripts\python -m kahiye.ingest --official
```

The importer discovers Inbound_Voice_Agent_Dummy_Data.xlsx, Assets_KB, CASA+TD KB and MF HI LI 3IN1 KB DOCX files and the 23 April rates PDF recursively, ignoring punctuation and common numeric copy suffixes. Keep only one version of each. Review the directory as trusted input before importing. Test Cases.docx is required for the private benchmark. Figures and dictionaries are documented in the matrix. Calling ingest without the flag switches **new** sessions to two independently generated profiles. The data selector is an administration command. Use a dedicated development database for tests, which temporarily select the fixture. Stop serving other users during evaluation. Docker Compose binds only 127.0.0.1:55432 and preserves its volume across `docker compose down`.

### Live index migration

For live data, select APP_MODE=live in the import process. Run the official command above with --stage-only --batch-size 48 --interval 32 to prepare a separate index at a conservative pace. If quota or connectivity stops it, check the provider limit and rerun unchanged when available. Omit --stage-only to validate again and atomically activate the completed set. The previous selector remains in place on failure. Never enable live mode on a lexical index.

[Embedding 2](https://ai.google.dev/gemini-api/docs/embeddings) uses one Content per chunk in a batch, separate title/text and question answering prefixes, dimension and unit norm checks. The content hash and full embedding specification identify each index. Changing the specification invalidates vector retrieval for earlier calls. Failures produce explicit degraded replies and audit categories. Generation uses [structured JSON](https://ai.google.dev/gemini-api/docs/structured-output) validated again before routing. Missing embedding token totals are recorded as unknown. No other language provider is called. The voice SDK brings its own transitive compatibility packages and only uses its Sarvam speech adapters.

## Live providers and account ownership

1. In [LiveKit Cloud](https://cloud.livekit.io/) create a project. Copy the project WebSocket URL and a key pair from Settings → API keys. Enter LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET in both .env and .env.worker. Use the same AGENT_NAME and INTERNAL_AGENT_SECRET in both. The latter is generated locally. No inbound worker URL is needed.
2. Create a [Sarvam](https://dashboard.sarvam.ai/) account and generate a dashboard API key. Set SARVAM_API_KEY **only** in .env.worker. Confirm realtime streaming entitlement. The tested constructors use the pinned 1.9.2 plugins, Sarvam VAD, saaras:v4, auto, transcribe and bulbul:v3 with shubh. To opt into the final-utterance legacy adapter set SARVAM_STT_API=legacy and SARVAM_STT_MODEL=saaras:v3 and restart. It uses language unknown and has different partial and interruption behaviour. Both constructors are covered offline. No automatic endpoint fallback. [STT](https://docs.livekit.io/agents/models/stt/sarvam/) · [TTS](https://docs.livekit.io/agents/models/tts/sarvam/) · [Sarvam realtime](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming)
3. Existing checkout owners run `.\.venv\Scripts\python -m kahiye.setup --migrate` to update model settings while preserving private credentials and the local database. Set GEMINI_API_KEY only in the API .env via [Google AI Studio](https://aistudio.google.com/api-keys). Check [usage and free-tier eligibility](https://ai.google.dev/gemini-api/docs/pricing) first. Default GEMINI_MODEL is gemini-3.5-flash-lite. EMBEDDING_MODEL is gemini-embedding-2 with EMBEDDING_DIMENSION=768 (also 1536 or 3072). Test actual quota with `python -m kahiye.preflight gemini` and `python -m kahiye.preflight speech`. The latter uses a short generated clip and the separate worker settings. Use the virtual environment. Both probes consume provider allowance. No provider calls run in the offline suite.
4. Set APP_MODE=live in .env. API_BASE_URL in .env.worker must point to the API. Verify authorization for external processing before embedding private knowledge or sending audio. Run the selected import again for live vectors, then restart the API. Use the independent fixture if organizer content must stay local. In a third root terminal run

```powershell
.\.venv\Scripts\python -m kahiye.worker start
```

Visit [readiness](http://127.0.0.1:8000/ready) to check import, mode, provider configuration and the recent worker registration heartbeat. /health checks HTTP liveness. A green readiness response checks configuration, not account entitlement. Select Start call from localhost or HTTPS and allow microphone and audio. End and reconnect after provider disconnects. Use the operator desk in a separate browser profile. Enter ADMIN_BOOTSTRAP_SECRET from the API's private settings in the sign-in form. This prototype has one manually provisioned operator credential. Tokens are scoped to individual logins. Rotate the private value and signing key to revoke access.

## Hosted release

Use a dedicated free Supabase project, the existing Kahiye Vercel project and a free Render web service. The separate Render background worker is paid. The full Blueprint includes that worker. Do not apply it on a free-only budget. The public React preview disables its service controls if the API origin was omitted at build time.

### Database and private keys

1. In [Supabase](https://supabase.com/dashboard) select New project on Free. Check slot availability before creating `kahiye-au-voice-agent`. Use Singapore or Mumbai. Record the project reference from Project Settings → General. Under Data API settings confirm exposed schemas exclude `kahiye`. Do not pause another project to free a slot.
2. In Connect → Session pooler → URI copy the template with its real host, role and port 5432 to `SUPABASE_SESSION_URI` in the ignored root `.env.deploy`. Put the raw password in `SUPABASE_DB_PASSWORD` in that file. Use dotenv quoting. Keep the normal `.env` pointed at localhost. The [persistent IPv4 connection](https://supabase.com/docs/guides/database/connecting-to-postgres) uses SQLAlchemy postgresql+psycopg, encoded credentials and sslmode=require.
3. In a dedicated PowerShell window, run these commands in order. First stage the approved organizer records in local PostgreSQL. Supply the actual project reference when prompted. The lexical stage permits a private copy while Gemini indexing is in progress. It does not activate incomplete data on Supabase.

```powershell
$ref = Read-Host 'Dedicated Supabase project reference'
$env:APP_MODE = 'fixture'
.\.venv\Scripts\python -m kahiye.ingest --official --stage-only
.\.venv\Scripts\python -m tools.deploy_db --project-ref $ref --stage-lexical
$env:APP_MODE = 'live'
.\.venv\Scripts\python -m kahiye.ingest --official --stage-only --batch-size 48 --interval 32
if ($LASTEXITCODE -eq 0) {
    .\.venv\Scripts\python -m tools.deploy_db --project-ref $ref
}
```

On a quota stop keep the volume and repeat the live commands after the provider reset. The script migrates with a scoped Alembic connection and copies only the selected customer, product, entry and chunk rows. It verifies source hashes, row values, dimensions and norms before switching the selected index in one transaction. Runtime credentials are generated privately. Use the resulting DATABASE_URL from `.env.runtime` only on the API. Neither file belongs in Git, Vercel or an image. To rehearse locally create the empty database `kahiye_rehearsal` on the local Compose server and use `--project-ref local-rehearsal --stage-lexical`. This special local target selects the organizer data for offline tests.

The runtime role has schema usage, read access to source tables, select/insert on audit and sequence usage, select/insert/update on interaction and proposal, and those permissions plus delete on overlay for expiry. Settings policies restrict reads to active and worker and writes to worker. The API uses a four-connection pool with two overflow slots. Migration credentials never enter Render. Do not run fixture tests on hosted data.

### Service settings

| Destination | Values |
|---|---|
| Render web | APP_MODE=live, DATABASE_URL from .env.runtime, GEMINI_API_KEY from the API .env, GEMINI_MODEL=gemini-3.5-flash-lite, EMBEDDING_MODEL=gemini-embedding-2, EMBEDDING_DIMENSION=768 |
| Render web only | SESSION_SIGNING_SECRET and ADMIN_BOOTSTRAP_SECRET from the private API settings. ALLOWED_ORIGINS=https://kahiye-au-voice-agent.vercel.app without a trailing slash |
| Render web and worker | Identical INTERNAL_AGENT_SECRET from the private settings, LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET from the selected LiveKit Cloud project, AGENT_NAME=kahiye |
| Render worker only | API_BASE_URL from the deployed web service HTTPS origin. SARVAM_API_KEY from .env.worker, SARVAM_STT_API=realtime, SARVAM_STT_MODEL=saaras:v4, SARVAM_STT_MODE=transcribe, SARVAM_TTS_MODEL=bulbul:v3 and SARVAM_TTS_SPEAKER=shubh |
| Vercel production | Only VITE_API_BASE_URL with the same real HTTPS API origin |

1. In [Render](https://dashboard.render.com/) → Account Settings → API Keys, create a workspace key with access to manage the intended services and settings. Store it as RENDER_API_KEY only in `.env.deploy`. For the free API choose New → Web Service, connect the public GitHub repository, main, root Dockerfile, Singapore, Free, Auto-Deploy Off, health path /health. Enter the values above in Environment. Deploy manually. The API binds to 0.0.0.0 and PORT. The [free instance](https://render.com/docs/free) sleeps after 15 idle minutes. Allow a cold start, then check /ready for the active dataset. Use private migration commands above instead of hosted shell or pre-deploy steps.
2. After spending approval only, choose New → Background Worker for the same main revision and Dockerfile.worker. Review [prices](https://render.com/pricing) and measure memory before accepting a size. The Blueprint describes one 0.5 CPU / 512 MB instance at USD 7/month. Memory headroom is uncertain. The app limits simultaneous voice sessions to one. No paid resources were authorized. Watch registration, job dispatch, disconnect cleanup, SIGTERM and restart. A live heartbeat proves only recent registration. Media rooms remain on LiveKit Cloud.
3. In [Vercel](https://vercel.com/dashboard) open the Kahiye project → Settings → Build and Deployment. Root Directory is web, framework Vite, install npm ci, build npm run build, output dist. Add the production environment value above and deploy the tested revision again. Check /operator navigation and reload in an anonymous profile. The frontend should load without Vercel authentication. The operator still needs the separate private login. Check the exact origin on preflight and bearer requests. Never link the repository root with local secrets for an unfiltered upload.
4. For each release select Render → Manual Deploy → Deploy a specific commit on each service. Rebuild production on Vercel and compare its deployment metadata and both Render commits with main. Stop only this project's local services. Repeat the four scripts and restart the API to check persisted state. No hosted journey passes until these tests succeed.

### Publish only the frontend

Keep the repository-root `.vercelignore` in place. It blocks the whole root for direct CLI uploads. Use an authenticated Vercel CLI, set VERCEL_ORG_ID to the team ID and VERCEL_PROJECT_ID to the project ID from Kahiye's settings in the current terminal. Run `python -m tools.web_release` from a Git checkout to test staging. After review and push, use `python -m tools.web_release --production`. It creates an isolated temporary directory, verifies the nine web files against the exact commit and passes that directory explicitly to the CLI. Only the Production environment in Vercel should supply VITE_API_BASE_URL. Configure it once the real HTTPS API exists. Without it, only the preview pages are available. Verify the production alias, sourceRevision metadata, headers, signed-out access and browser requests after deployment.
