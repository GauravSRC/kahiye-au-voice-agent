import asyncio
import hmac
import json
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from livekit import api as lk
from pydantic import Field, SecretStr
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError

from .auth import active, challenge, fingerprint, operator, principal, token, verify
from .contracts import Event, Input, Language, Reply
from .db import Action, Audit, Call, Config, Overlay, audit, now, sessions, settings, uid
from .dialogue import dialogue, handoff
from .gemini import specification
from .knowledge import index
from .language import mask
from .policy import discard, guard, pending, present, require_identity, view

cfg = settings()


def video_token(c, identity):
    grant = lk.VideoGrants(
        room_join=True,
        room=c.room,
        can_publish_sources=["microphone"],
        can_publish_data=False,
        can_update_own_metadata=False,
    )
    access = (
        lk.AccessToken(cfg.livekit_api_key, cfg.livekit_api_secret.get_secret_value())
        .with_identity(identity)
        .with_grants(grant)
        .with_ttl(timedelta(seconds=60))
    )
    if identity == "caller":
        metadata = json.dumps(dict(room=c.room, interaction=c.id))
        access.with_room_config(
            lk.RoomConfiguration(
                agents=[lk.RoomAgentDispatch(agent_name=cfg.agent_name, metadata=metadata)]
            )
        )
    return dict(url=cfg.livekit_url, token=access.to_jwt())


async def close_room(room):
    if cfg.app_mode != "live":
        return True
    try:
        async with (
            asyncio.timeout(5),
            lk.LiveKitAPI(
                cfg.livekit_url, cfg.livekit_api_key, cfg.livekit_api_secret.get_secret_value()
            ) as client,
        ):
            await client.room.delete_room(lk.DeleteRoomRequest(room=room))
        return True
    except lk.TwirpError as exc:
        return exc.code == "not_found"
    except Exception:
        return False


def finish(db, c):
    discard(db, c, "ended")
    c.phase = "ended"
    c.version += 1
    c.challenge = {}
    c.verified_until = None
    c.last = {}
    c.context = {"close": c.voice}
    audit(db, c, "ended")


def release(c, db, reason):
    attempt = c.context.get("attempt")
    c.context = {**c.context, "attempt": None, "departure": attempt, "reason_failed": reason}
    c.operator = None
    c.phase = "failed"
    c.version += 1
    audit(db, c, "handoff_failed", reason=reason)


def clean():
    with sessions().begin() as db:
        for c in db.scalars(
            select(Call)
            .join(Action, Call.pending == Action.id)
            .where(Action.expires <= now())
            .with_for_update(skip_locked=True)
        ):
            discard(db, c, "timeout")
            c.version += 1
            c.last = {}
        for c in db.scalars(
            select(Call)
            .where(Call.phase != "ended", Call.expires <= now())
            .with_for_update(skip_locked=True)
        ):
            finish(db, c)
        for c in db.scalars(
            select(Call)
            .where(Call.phase.in_(["connecting", "connected"]))
            .with_for_update(skip_locked=True)
        ):
            if c.context["deadline"] < time.time():
                release(c, db, "media timeout")
        for c in db.scalars(
            select(Call).where(Call.voice, Call.phase == "bot").with_for_update(skip_locked=True)
        ):
            agent = c.context.get("agent")
            if agent and (agent["until"] <= time.time() or c.context.get("error")):
                audit(db, c, "agent_failed", stage=agent["stage"])
                finish(db, c)
                c.context = {**c.context, "agent_failed": True}
        db.execute(
            delete(Overlay).where(
                Overlay.workspace.in_(select(Call.workspace).where(Call.expires <= now()))
            )
        )
        return [
            c.room
            for c in db.scalars(
                select(Call)
                .filter_by(phase="ended", voice=True)
                .where(Call.context["close"].as_boolean().is_(True))
            )
        ]


def departures():
    with sessions()() as db:
        return [
            (c.id, c.room, c.context["departure"])
            for c in db.scalars(
                select(Call).where(
                    Call.context["departure"].astext.is_not(None), Call.expires > now()
                )
            )
        ]


async def remove_departed():
    if cfg.app_mode != "live":
        return
    for key, room, attempt in await asyncio.to_thread(departures):
        try:
            async with (
                asyncio.timeout(5),
                lk.LiveKitAPI(
                    cfg.livekit_url, cfg.livekit_api_key, cfg.livekit_api_secret.get_secret_value()
                ) as client,
            ):
                await client.room.remove_participant(
                    lk.RoomParticipantIdentity(room=room, identity="operator-" + attempt)
                )
        except Exception:
            continue
        with sessions().begin() as db:
            c = db.get(Call, key, with_for_update=True)
            if c.context.get("departure") == attempt:
                c.context = {**c.context, "departure": None}


async def sweep():
    while True:
        try:
            await remove_departed()
            for room in await asyncio.to_thread(clean):
                if await close_room(room):
                    with sessions().begin() as db:
                        c = db.scalar(select(Call).filter_by(room=room))
                        c.context = {**c.context, "close": False}
        except SQLAlchemyError:
            pass
        await asyncio.sleep(10)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(sweep())
    yield
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


app = FastAPI(title="Kahiye", lifespan=lifespan, docs_url=None, redoc_url=None)
windows = defaultdict(deque)


@app.middleware("http")
async def limits(request: Request, call_next):
    if (
        not request.headers.get("content-length", "0").isdigit()
        or int(request.headers.get("content-length", 0)) > 8192
        or "transfer-encoding" in request.headers
    ):
        return JSONResponse({"detail": "Request too large"}, 413)
    path = request.url.path
    key = (
        request.client.host if request.client else "local",
        path if path in ["/calls", "/login"] else "api",
    )
    current = time.monotonic()
    queue = windows[key]
    while queue and current - queue[0] > 60:
        queue.popleft()
    if len(queue) >= ({"/calls": 30, "/login": 10}.get(path, 600)):
        return JSONResponse({"detail": "Too many requests. Wait a minute."}, 429)
    queue.append(current)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.allowed_origins.split(","),
    allow_methods=["POST", "GET"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Check input and try again."}, 422)


@app.exception_handler(SQLAlchemyError)
async def storage(request, exc):
    return JSONResponse(
        {"detail": "Outcome unknown. Check the original reference before any retry."}, 503
    )


class NewCall(Input):
    language: Language = "en"
    voice: bool = False


class Profile(Input):
    alias: str = Field(pattern=r"^Demo \d{3}$")


class Code(Input):
    code: SecretStr = Field(min_length=6, max_length=6)


class Login(Input):
    secret: SecretStr


class Enrollment(Input):
    room: UUID
    interaction: UUID


class Heartbeat(Input):
    name: str
    path: str
    model: str
    tts: str
    speaker: str


def internal(authorization: str = Header(default="")):
    guard(
        hmac.compare_digest(
            authorization, "Bearer " + cfg.internal_agent_secret.get_secret_value()
        ),
        "Worker only",
        403,
    )


@app.get("/health")
def health():
    return {"ok": True}


def readiness(db):
    active_data = db.get(Config, "active") if db else None
    worker = db.get(Config, "worker") if db else None
    registered = bool(
        worker
        and 0 <= time.time() - worker.data.get("at", 0) < 30
        and worker.data.get("name") == cfg.agent_name
    )
    data = active_data.data if active_data else {}
    complete = bool(
        data.get("customers")
        and data.get("chunks")
        and data.get("documents")
        and data.get("dataset")
    )
    matched = (
        complete and data.get("mode") == cfg.app_mode and data.get("index") == specification(cfg)
    )
    lexical = bool(
        complete
        and cfg.app_mode == "live"
        and cfg.allow_official_lexical
        and data.get("mode") == "fixture"
        and data.get("official") is True
        and data.get("index") == {"provider": "lexical", "version": 1}
    )
    ready = matched or lexical
    model = bool(cfg.gemini_api_key.get_secret_value())
    eligible = bool(cfg.app_mode == "live" and ready and model and cfg.media_ready)
    return dict(
        mode=cfg.app_mode,
        database=db is not None,
        configuration=True,
        index_ready=matched,
        lexical_only=lexical,
        hosted_configured=bool(cfg.livekit_agent_id),
        registered=registered,
        voice_eligible=eligible and bool(registered or cfg.livekit_agent_id),
        providers={
            "gemini": "configured" if model else "missing",
            "livekit": "configured" if cfg.media_ready else "missing",
            "sarvam": "worker_reported" if registered else "unknown",
        },
        imported=ready,
        official=bool(data.get("official")),
        profiles=data["customers"] if ready else 0,
        media=cfg.media_ready,
        model=model,
        generation=cfg.gemini_model if cfg.app_mode == "live" else None,
        index=active_data.data.get("index") if ready else None,
        worker=worker.data if registered else None,
        live=eligible and registered,
    )


@app.get("/ready")
def ready():
    try:
        with sessions()() as db:
            active_data = db.get(Config, "active")
            status = readiness(db)
        # Load once within the browser's startup budget, before a timed voice turn.
        # Release the status connection first so concurrent callers cannot exhaust the pool.
        if active_data and status["index_ready"] and cfg.app_mode == "live":
            index(tuple(active_data.data["documents"]), str(specification(cfg)))
        return status
    except SQLAlchemyError:
        return JSONResponse(
            {**readiness(None), "detail": "Database unavailable. Try again shortly."}, 503
        )


@app.post("/worker", dependencies=[Depends(internal)])
def heartbeat(body: Heartbeat):
    with sessions().begin() as db:
        db.merge(Config(key="worker", data=dict(at=time.time(), **body.model_dump())))
    return {"ok": True}


@app.post("/assign", dependencies=[Depends(internal)])
def assign(body: Enrollment):
    with sessions().begin() as db:
        c = db.get(Call, str(body.interaction), with_for_update=True)
        guard(
            c and c.voice and c.room == str(body.room) and c.phase == "bot" and c.expires > now(),
            "Call not assigned",
            403,
        )
        agent = c.context.get("agent", {})
        guard(
            agent.get("stage") == "starting" and agent["until"] > time.time(),
            "Dispatch expired or already claimed",
        )
        c.context = {**c.context, "agent": {"stage": "assigned", "until": time.time() + 35}}
        audit(db, c, "agent_assigned")
        return {"token": token("worker", c.id, c.expires)}


@app.post("/agent")
def agent_connected(user=Depends(principal)):
    guard(user["role"] == "worker", "Worker only", 403)
    with sessions().begin() as db:
        c = active(db, user)
        agent = c.context.get("agent", {})
        guard(
            c.voice
            and c.phase == "bot"
            and agent.get("stage") in ("assigned", "connected")
            and agent["until"] > time.time()
            and not c.context.get("error")
        )
        if agent["stage"] == "assigned":
            audit(db, c, "agent_connected")
        c.context = {**c.context, "agent": {"stage": "connected", "until": time.time() + 35}}
        return {"ok": True}


@app.post("/calls")
def create(body: NewCall):
    with sessions().begin() as db:
        status = readiness(db)
        guard(status["imported"], "Import resources for this mode first.", 503)
        if body.voice:
            guard(
                status["voice_eligible"],
                "Voice unavailable. Use text or retry when the worker is available.",
                503,
            )
            db.execute(text("select pg_advisory_xact_lock(3545)"))
            count = db.scalar(
                select(func.count())
                .select_from(Call)
                .where(Call.voice, Call.phase != "ended", Call.expires > now())
            )
            guard(count < 1, "Voice capacity reached. Try text.", 429)
        data = db.get(Config, "active").data
        c = Call(
            language=body.language,
            voice=body.voice,
            expires=now() + timedelta(minutes=10 if body.voice else 20),
            dataset=data["dataset"],
            context={"documents": data["documents"], "index": data.get("index")},
        )
        if body.voice:
            c.context["agent"] = {"stage": "starting", "until": time.time() + 90}
        db.add(c)
        db.flush()
        audit(db, c, "opened", voice=c.voice, language=c.language)
        return dict(
            interaction=c.id,
            token=token("caller", c.id, c.expires),
            media=video_token(c, "caller") if c.voice else None,
        )


def caller(db, user):
    guard(user["role"] == "caller", "Caller only", 403)
    return active(db, user)


@app.post("/challenge")
def inbox(body: Profile, user=Depends(principal)):
    with sessions().begin() as db:
        return challenge(db, caller(db, user), body.alias)


@app.post("/help")
def help_request(user=Depends(principal)):
    with sessions().begin() as db:
        c = caller(db, user)
        guard(c.phase == "bot")
        c.version += 1
        reply = handoff(db, c, "Human help requested")
        c.last = reply.model_dump(mode="json")
        audit(db, c, "queued", department=c.context["department"])
        return reply


@app.post("/verify")
def check(body: Code, user=Depends(principal)):
    with sessions().begin() as db:
        return verify(db, caller(db, user), body.code.get_secret_value())


def snapshot(db, c):
    a = pending(db, c)
    proposal = view(a) if a and c.verified and a.expires > now() else None
    return dict(
        version=c.version,
        language=c.language,
        phase=c.phase,
        verified=c.verified,
        proposal=proposal,
        result=c.receipt if c.verified else None,
        last=c.last
        if c.verified
        or c.last.get("intent") in ("knowledge", "help", "greeting", "verify")
        or c.last.get("route") == "verify"
        else {},
        error=c.context.get("error"),
        agent=c.context.get("agent", {}).get("stage"),
        generation=c.generation,
        attempt=c.context.get("attempt"),
    )


@app.get("/state")
def state(user=Depends(principal)):
    with sessions()() as db:
        return snapshot(db, active(db, user, False))


@app.get("/results/{reference}")
def result(reference: UUID, user=Depends(principal)):
    with sessions()() as db:
        c = active(db, user, False)
        require_identity(c)
        a = db.get(Action, str(reference))
        guard(
            a and a.call == c.id and a.workspace == c.workspace and a.owner == c.identity,
            "Unknown reference",
            404,
        )
        return {
            "state": "expired" if a.state == "awaiting" and now() >= a.expires else a.state,
            "result": a.result,
        }


def process(db, c, e, worker):
    guard(str(e.interaction) == c.id, "Wrong interaction", 403)
    if worker and (lease := c.context.get("agent")):
        guard(lease["until"] > time.time() and not c.context.get("error"), "Voice agent expired")
    guard(
        (
            worker
            and c.voice
            and e.kind in ("start", "interrupt", "turn", "played", "metrics", "error")
        )
        or (
            not worker
            and (
                e.kind in ("end", "confirm", "cancel", "metrics", "present", "invalidate")
                or e.kind == "turn"
                and not c.voice
            )
        ),
        "Wrong channel",
        403,
    )
    old = db.scalar(select(Audit).filter_by(call=c.id, event=str(e.event)))
    if old:
        guard(old.data.get("fingerprint") == fingerprint(e), "Reused event")
        if old.data.get("receipt") and c.verified:
            a = db.get(Action, old.data["receipt"])
            guard(a.owner == c.identity and a.workspace == c.workspace, "Wrong owner", 403)
            return Reply.model_validate(old.data["reply"])
        guard(False, "Duplicate event")
    guard(
        c.phase == "bot"
        or e.kind == "end"
        or c.phase in ("queued", "connecting", "connected", "failed")
        and e.kind in ("metrics", "error")
    )
    guard(e.version == c.version or e.kind == "end")
    started = time.perf_counter()
    metrics = dict(e.metrics)
    guard(all(0 <= v <= 1e7 for v in metrics.values()), "Invalid metric")
    reply = Reply(intent="clarify", route="listening", language=c.language, version=c.version)
    if e.kind == "end":
        finish(db, c)
        reply.route = "closed"
        reply.version = c.version
    elif e.kind in ("start", "interrupt"):
        guard(str(e.generation) != c.generation)
        guard(
            not db.scalar(
                select(Audit.sequence)
                .where(
                    Audit.call == c.id,
                    Audit.kind.in_(["start", "interrupt"]),
                    Audit.data["generation"].astext == str(e.generation),
                )
                .limit(1)
            )
        )
        if c.pending:
            discard(db, c, "interrupted")
            c.version += 1
            c.last = {}
        c.generation = str(e.generation)
        c.context = {**c.context, "listening": True}
        reply.version = c.version
    elif e.kind in ("metrics", "error"):
        guard(str(e.generation) == c.generation)
        if e.kind == "error" and c.phase == "bot":
            discard(db, c, "media unavailable")
            c.context = {
                **c.context,
                "error": "Voice disconnected. End this call and retry or use text.",
            }
    elif e.kind == "played":
        guard(
            worker
            and e.speech_id
            and str(e.generation) == c.generation
            and c.pending == str(e.proposal)
        )
        # A worker queue drain is timing telemetry only.
    elif e.kind == "invalidate":
        guard(c.voice and str(e.generation) == c.generation)
        discard(db, c, "media changed")
        c.version += 1
        c.last = {}
        c.context = {**c.context, "listening": False}
        reply.version = c.version
    elif e.kind == "present":
        reply = present(db, c, e, worker)
    else:
        if worker:
            guard(str(e.generation) == c.generation and c.context.get("listening"))
            c.context = {**c.context, "listening": False}
        t = mask(e.transcript)
        guard(bool(t) if e.kind == "turn" else not t, "Invalid final event")
        reply = dialogue(db, c, e, t, metrics)
        if metrics.get("embedding_error") == "lexical_only" and not metrics.get("model_error"):
            reply.degraded = "Using the approved keyword index while Gemini indexing is incomplete."
        elif metrics.get("model_error") or metrics.get("embedding_error"):
            reply.degraded = "Gemini unavailable. Using limited local rules and approved sources."
        c.last = reply.model_dump(mode="json")
    metrics["backend_ms"] = round((time.perf_counter() - started) * 1000, 2)
    audit(
        db,
        c,
        e.kind,
        event=str(e.event),
        generation=str(e.generation),
        channel="worker" if worker else "browser",
        intent=reply.intent,
        route=reply.route,
        citations=reply.citations,
        language=c.language,
        proposal=str(e.proposal or ""),
        metrics=metrics,
        speech_id=e.speech_id,
        fingerprint=fingerprint(e),
        receipt=str(reply.result.reference) if reply.route == "receipt" else None,
        reply=reply.model_dump(mode="json") if reply.route == "receipt" else None,
    )
    return reply


@app.post("/events", response_model=Reply)
def events(e: Event, user=Depends(principal)):
    with sessions().begin() as db:
        c = active(db, user)
        try:
            response = process(db, c, e, user["role"] == "worker")
        except HTTPException as exc:
            with sessions().begin() as logs:
                audit(logs, c, "denied", reason=exc.detail)
            raise
    return response


@app.post("/login")
def login(body: Login):
    guard(
        hmac.compare_digest(
            body.secret.get_secret_value().encode(),
            cfg.admin_bootstrap_secret.get_secret_value().encode(),
        ),
        "Access denied",
        403,
    )
    return {"token": token("operator", uid(), now() + timedelta(minutes=30))}


def context(db, c):
    actions = list(db.scalars(select(Action).filter_by(call=c.id).order_by(Action.version)))
    return dict(
        id=c.id,
        phase=c.phase,
        language=c.language,
        verified=c.verified,
        voice=c.voice,
        department=c.context.get("department", "General"),
        reason=c.context.get("reason", ""),
        actions=[dict(summary=a.summary, state=a.state, ref=a.id) for a in actions],
        result=c.receipt,
    )


@app.get("/queue")
def queue(user=Depends(principal)):
    identity = operator(user)
    with sessions()() as db:
        return [
            context(db, c)
            for c in db.scalars(
                select(Call)
                .where(
                    Call.phase.in_(["queued", "failed", "connecting", "connected", "operator"]),
                    Call.expires > now(),
                )
                .order_by(Call.created.desc())
                .limit(50)
            )
            if c.operator in (None, identity)
        ]


@app.post("/take/{key}")
def take(key: UUID, user=Depends(principal)):
    identity = operator(user)
    with sessions().begin() as db:
        c = db.get(Call, str(key), with_for_update=True)
        guard(
            c
            and c.expires > now()
            and (
                c.phase in ("queued", "failed") or c.phase == "operator" and c.operator == identity
            )
        )
        discard(db, c, "operator")
        c.phase = "connecting" if c.voice else "operator"
        attempt = uid() if c.voice else None
        if c.voice:
            c.context = {
                **c.context,
                "attempt": attempt,
                "caller_at": 0,
                "operator_at": 0,
                "deadline": time.time() + 35,
            }
        c.operator = identity
        c.version += 1
        audit(db, c, "accepted", operator=identity)
        return dict(
            context=context(db, c),
            media=video_token(c, "operator-" + attempt) if c.voice else None,
            attempt=attempt,
        )


class MediaReport(Input):
    attempt: UUID
    status: Literal["ready", "waiting", "failed"]


@app.post("/media/{key}")
def report_media(key: UUID, body: MediaReport, user=Depends(principal)):
    with sessions().begin() as db:
        c = db.get(Call, str(key), with_for_update=True)
        guard(c and c.voice and c.expires > now() and c.phase in ("connecting", "connected"))
        role = user["role"]
        guard(
            (role == "operator" and c.operator == user["sub"])
            or (role == "caller" and user["sub"] == c.id),
            "Wrong session",
            403,
        )
        guard(str(body.attempt) == c.context["attempt"], "Superseded connection")
        at = time.time()
        if body.status == "failed" or c.context["deadline"] < at:
            release(c, db, role + " disconnected" if body.status == "failed" else "media timeout")
        else:
            times = {**c.context, role + "_at": at if body.status == "ready" else 0}
            last = min(times["caller_at"], times["operator_at"])
            connected = at - last < 12
            phase = "connected" if connected else "connecting"
            if phase != c.phase:
                c.phase = phase
                c.version += 1
                audit(db, c, "media_" + phase)
                times["deadline"] = at + 20
            if connected:
                times["deadline"] = last + 20
            c.context = times
        return {"phase": c.phase}


@app.get("/timeline/{key}")
def timeline(key: UUID, user=Depends(principal)):
    identity = operator(user)
    with sessions()() as db:
        c = db.get(Call, str(key))
        guard(c and c.operator == identity, "Accept this call first.", 403)
        return [
            dict(
                at=row.at,
                kind=row.kind,
                **{
                    k: v
                    for k, v in row.data.items()
                    if k not in ("fingerprint", "reply", "workspace", "checkpoint")
                },
            )
            for row in db.scalars(select(Audit).filter_by(call=c.id).order_by(Audit.sequence))
        ]
