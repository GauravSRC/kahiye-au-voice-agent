# Local and hosted setup

## Development machine

Tested on Windows PowerShell 5.1 with Python 3.12.3, uv 0.8.12, Node 22.22.0, npm 10.9.2 and PostgreSQL 16 through Docker Desktop. Use the lockfiles. The browser uses livekit-client 2.26.3. Version 2.17.2 has an npm deprecation for Chrome 160+ media subscriptions. The updated dependency requires Node 22.22 or later. Linux users can replace `.venv\Scripts\` with `.venv/bin/`, `py -3.12` with `python3.12` and `npm.cmd` with `npm`.

Follow the [quick start](../README.md#quick-start) first. The setup module reads [.env.example](../.env.example) and uses Python secrets.token_urlsafe for independent database, signing, operator and worker credentials. It refuses existing files. Use a private editor, keep values out of chat, terminals, screenshots and commits. Inspect system environment variable **names** for overrides before switching projects. Process variables take precedence over dotenv. Keep the API and worker on separate services. Give the worker only the keys listed for it. Never source the API environment into its process.

## Private import

Set RESOURCE_DIR in the API .env to the organizer folder or a parent such as resources. Quote paths with spaces. The default is "Usecase 3_BharatVoice". In a root PowerShell terminal run

```powershell
.\.venv\Scripts\python -m kahiye.ingest --official
```

The importer discovers Inbound_Voice_Agent_Dummy_Data.xlsx, Assets_KB, CASA+TD KB and MF HI LI 3IN1 KB DOCX files and the 23 April rates PDF recursively, ignoring punctuation and common numeric copy suffixes. Keep only one version of each. Review the directory as trusted input before importing. Test Cases.docx is required for the private benchmark. See [source interpretation](architecture.md#source-interpretation) for coverage. Calling ingest without the flag switches **new** sessions to two independently generated profiles. The data selector is an administration command. Use a dedicated development database for tests, which temporarily select the fixture. Stop serving other users during evaluation. Docker Compose binds only 127.0.0.1:55432 and preserves its volume across `docker compose down`.

### Live index migration

For live data, select APP_MODE=live in the import process. Run the official command above with --stage-only --batch-size 40 --interval 31 to prepare a separate index at a conservative pace. If quota or connectivity stops it, check the provider limit and rerun unchanged when available. Omit --stage-only to validate again and atomically activate the completed set. The previous selector remains in place on failure. The only exception for a new deployment is the explicitly enabled organizer keyword mode described below.

[Embedding 2](https://ai.google.dev/gemini-api/docs/embeddings) uses one Content per chunk in a batch, separate title/text and question answering prefixes, dimension and unit norm checks. The content hash and full embedding specification identify each index. Changing the specification invalidates vector retrieval for earlier calls. Failures produce explicit degraded replies and audit categories. Generation uses [structured JSON](https://ai.google.dev/gemini-api/docs/structured-output) validated again before routing. Missing embedding token totals are recorded as unknown. No other language provider is called. The voice SDK brings its own transitive compatibility packages and only uses its Sarvam speech adapters.

## Live providers and account ownership

1. In [LiveKit Cloud](https://cloud.livekit.io/) select the existing project. Copy the project WebSocket URL and a key pair from Settings → API keys. Enter LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET in both .env and .env.worker. Use the same AGENT_NAME and INTERNAL_AGENT_SECRET in both. The latter is generated locally. No inbound worker URL is needed.
2. Use an existing Sarvam account with available credits and auto-recharge disabled. Follow the [Sarvam authentication guide](https://docs.sarvam.ai/api-reference-docs/authentication) to generate a dashboard API key. Set SARVAM_API_KEY **only** in .env.worker. Confirm realtime streaming entitlement. The tested constructors use the pinned 1.9.2 plugins, Sarvam VAD, saaras:v4, auto, transcribe and bulbul:v3 with shubh. To opt into the final-utterance legacy adapter set SARVAM_STT_API=legacy and SARVAM_STT_MODEL=saaras:v3 and restart. It uses language unknown and has different partial and interruption behaviour. Both constructors are covered offline. No automatic endpoint fallback. [STT](https://docs.livekit.io/agents/models/stt/sarvam/) · [TTS](https://docs.livekit.io/agents/models/tts/sarvam/) · [Sarvam realtime](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming)
3. Existing checkout owners run `.\.venv\Scripts\python -m kahiye.setup --migrate` to update model settings while preserving private credentials and the local database. Set GEMINI_API_KEY only in the API .env via [Google AI Studio](https://aistudio.google.com/api-keys). Check [usage and free-tier eligibility](https://ai.google.dev/gemini-api/docs/pricing) first. Default GEMINI_MODEL is gemini-3.5-flash-lite. EMBEDDING_MODEL is gemini-embedding-2 with EMBEDDING_DIMENSION=768 (also 1536 or 3072). Test actual quota with `python -m kahiye.preflight gemini` and `python -m kahiye.preflight speech`. The latter uses a short generated clip and the separate worker settings. Use the virtual environment. Both probes consume provider allowance. No provider calls run in the offline suite.
4. Set APP_MODE=live in .env. API_BASE_URL in .env.worker must point to the API. Verify authorization for external processing before embedding private knowledge or sending audio. Run the selected import again for live vectors, then restart the API. Use the independent fixture if organizer content must stay local. In a third root terminal run

```powershell
.\.venv\Scripts\python -m kahiye.worker start
```

Visit [readiness](http://127.0.0.1:8000/ready) to check import, mode, provider configuration and the worker heartbeat or hosted dispatch configuration. /health checks HTTP liveness. Check provider allowance independently of readiness. Select Start call from localhost or HTTPS and allow microphone and audio. End and reconnect after provider disconnects. Use the operator desk in a separate browser profile. Enter ADMIN_BOOTSTRAP_SECRET from the API's private settings in the sign-in form. This prototype has one manually provisioned operator credential. Tokens are scoped to individual logins. Rotate the private value and signing key to revoke access.

## Hosted release

Use the existing Render Free web service, private Supabase project, Vercel project and LiveKit Cloud project. The Blueprint describes only the API. Avoid creating another service from it. Keep the dashboard's Docker Command empty. A single period replaces the image command and causes a container startup failure before Python runs.

### Database and private keys

1. In [Supabase](https://supabase.com/dashboard) select the existing `kahiye-au-voice-agent` project in Tokyo. Record the project reference from Project Settings → General. Under Data API settings confirm exposed schemas exclude `kahiye`. Leave all unrelated projects unchanged.
2. In Connect → Session pooler → URI copy the template with its real host, role and port 5432 to `SUPABASE_SESSION_URI` in the ignored root `.env.deploy`. Put the raw password in `SUPABASE_DB_PASSWORD` in that file. Use dotenv quoting. Keep the normal `.env` pointed at localhost. The [persistent IPv4 connection](https://supabase.com/docs/guides/database/connecting-to-postgres) uses SQLAlchemy postgresql+psycopg, encoded credentials and sslmode=require.
3. In a dedicated PowerShell window, run these commands in order. First stage the approved organizer records in local PostgreSQL. Supply the actual project reference when prompted. The lexical stage permits a private copy while Gemini indexing is in progress. It does not activate incomplete data on Supabase.

```powershell
$ref = Read-Host 'Dedicated Supabase project reference'
$env:APP_MODE = 'fixture'
.\.venv\Scripts\python -m kahiye.ingest --official --stage-only
.\.venv\Scripts\python -m tools.deploy_db --project-ref $ref --stage-lexical
$env:APP_MODE = 'live'
.\.venv\Scripts\python -m kahiye.ingest --official --stage-only --batch-size 40 --interval 31
if ($LASTEXITCODE -eq 0) {
    .\.venv\Scripts\python -m tools.deploy_db --project-ref $ref
}
```

On a quota stop keep the volume and repeat the live commands after the provider reset. The script migrates with a scoped Alembic connection and copies only the selected customer, product, entry and chunk rows. It verifies source hashes, row values, dimensions and norms before switching the selected index in one transaction. Runtime credentials are generated privately. Use the resulting DATABASE_URL from `.env.runtime` only on the API. Neither file belongs in Git, Vercel or an image. To rehearse locally create the empty database `kahiye_rehearsal` on the local Compose server and use `--project-ref local-rehearsal --stage-lexical`. This special local target selects the organizer data for offline tests.

The runtime role has schema usage, read access to source tables, select/insert on audit and sequence usage, select/insert/update on interaction and proposal, and those permissions plus delete on overlay for expiry. Settings policies restrict reads to active and worker and writes to worker. The API uses a four-connection pool with two overflow slots. Migration credentials never enter Render. Do not run fixture tests on hosted data.

Before the first complete live index, `python -m tools.deploy_db --project-ref $ref --serve-lexical` selects the validated organizer keyword snapshot. This requires explicit `ALLOW_OFFICIAL_LEXICAL=true` on the live API. It cannot downgrade a selected live index. The default deployment command still requires every compatible embedding. After the next reset, rerun the staged import and deploy without a lexical flag. Check that /ready reports index_ready and the expected model and dimension. Then disable the flag. A new call uses the new index. Existing calls keep their selected documents.

PostgreSQL checks foreign keys using locks on the referenced rows. The helper restores only column UPDATE on the two referenced IDs to the migration owner for those locks. Statement triggers still reject writes and the runtime role receives no source update permissions.

### Service settings

| Destination | Values |
|---|---|
| Render Free | APP_MODE=live, DATABASE_URL from .env.runtime, GEMINI_API_KEY, GEMINI_MODEL=gemini-3.5-flash-lite, EMBEDDING_MODEL=gemini-embedding-2, EMBEDDING_DIMENSION=768 |
| Render only | Independent SESSION_SIGNING_SECRET and ADMIN_BOOTSTRAP_SECRET, ALLOWED_ORIGINS=https://kahiye-au-voice-agent.vercel.app and LiveKit connection credentials for the selected project |
| Both API and agent | Matching private INTERNAL_AGENT_SECRET and AGENT_NAME=kahiye |
| LiveKit hosted agent | API_BASE_URL=https://kahiye-au-voice-agent.onrender.com, HOSTED_AGENT=true, SARVAM_API_KEY, SARVAM_STT_API=realtime, SARVAM_STT_MODEL=saaras:v4, SARVAM_STT_MODE=transcribe, SARVAM_TTS_MODEL=bulbul:v3, SARVAM_TTS_SPEAKER=shubh |
| Vercel Production | VITE_API_BASE_URL=https://kahiye-au-voice-agent.onrender.com |

1. Set Render to main, Dockerfile at the root, Singapore, auto-deploy off and health path /health. Use Manual Deploy for the reviewed main commit. The [free instance](https://render.com/docs/free) can sleep. Check /ready after startup. Keep credentials out of browser builds and operator screenshots.
2. Check remaining free Build minutes and hosted agent slots in the existing LiveKit account. Run `lk cloud auth`, verify the exact project with `lk project get` and check `lk agent list`. Use an empty directory outside the checkout. Copy Dockerfile.worker as Dockerfile, pyproject.toml, uv.lock and the four files __init__.py, contracts.py, preflight.py and worker.py inside kahiye/. Check these seven files against the reviewed source. No other files belong in the initial upload.
3. Follow the [agent quickstart](https://docs.livekit.io/deploy/agents/quickstart/) from that directory. Supply the agent settings through `--secrets-file` with a private path outside it. Omit all platform-managed LiveKit keys. Reuse the existing livekit.toml and `lk agent deploy`. Verify the deployment with `lk agent status` and logs. Set LIVEKIT_AGENT_ID on Render only after verifying the intended deployment and name. Remove it if retired. Use the scoped caller room token to test a fresh dispatch.
4. Keep the existing Vercel root at web, Vite with npm ci, npm run build and dist output. Verify signed-out navigation to / and /operator, CORS and the production API origin after publishing. Stop local services and repeat the journeys before claiming a hosted result.

### Publish only the frontend

Keep the repository-root `.vercelignore` in place. It blocks the whole root for direct CLI uploads. Use an authenticated Vercel CLI, set VERCEL_ORG_ID to the team ID and VERCEL_PROJECT_ID to the project ID from Kahiye's settings in the current terminal. Run `python -m tools.web_release` from a Git checkout to test staging. After review and push, use `python -m tools.web_release --production`. It creates an isolated temporary directory, verifies the nine web files against the exact commit and passes that directory explicitly to the CLI. Only the Production environment in Vercel should supply VITE_API_BASE_URL. Configure it once the real HTTPS API exists. Without it, only the preview pages are available. Verify the production alias, sourceRevision metadata, headers, signed-out access and browser requests after deployment.

## Operational checks

Use a fresh call after changing the active dataset. Verify a cited public answer, an unverified personal read, a verified read and a cancelled proposal. Exercise the operator queue in a separate browser. For a voice transfer, use headphones on two devices and exchange distinct phrases after acceptance. Check that the agent stops speaking. End both sessions and check the masked timeline. Never run database resets against hosted services.

For key rotation, stage replacement credentials privately, verify them with the relevant preflight and update only the affected service. Test readiness and the actual provider path before revoking superseded keys. Check usage for unexpected activity. Keep local signing, operator and internal credentials separate from hosted ones.
