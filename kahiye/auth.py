import hashlib
import hmac
import json
import secrets
import time
from datetime import timedelta

import jwt
from fastapi import Header, HTTPException
from sqlalchemy import select

from .db import Call, Customer, audit, now, settings, uid
from .policy import discard, guard


def sign(value):
    return hmac.new(
        settings().session_signing_secret.get_secret_value().encode(),
        value.encode(),
        hashlib.sha256,
    ).hexdigest()


def token(role, identity, expiry):
    return jwt.encode(
        {"role": role, "sub": identity, "exp": expiry},
        settings().session_signing_secret.get_secret_value(),
        algorithm="HS256",
    )


def principal(authorization: str = Header(default="")):
    try:
        return jwt.decode(
            authorization.removeprefix("Bearer "),
            settings().session_signing_secret.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["sub", "exp", "role"]},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Sign in again.") from None


def operator(user):
    guard(user["role"] == "operator", "Operator login required", 403)
    return user["sub"]


def active(db, user, lock=True):
    guard(user["role"] in ("caller", "worker"), "Call token required", 403)
    c = db.get(Call, user["sub"], with_for_update=lock)
    if c and c.phase == "ended" and c.context.get("agent_failed"):
        raise HTTPException(410, "Voice agent unavailable. Start a new call or use text.")
    guard(c and c.expires > now() and c.phase != "ended", "Session ended. Start again.", 410)
    return c


def challenge(db, c, alias):
    guard(c.phase == "bot", "Call unavailable")
    customer = db.scalar(select(Customer).filter_by(dataset=c.dataset, alias=alias))
    guard(customer, "Unknown demo profile", 404)
    count = c.challenge.get("count", 0)
    guard(
        count < 5 and c.challenge.get("sent", 0) + 5 <= time.time(),
        "Please wait or start a new session.",
        429,
    )
    discard(db, c, "identity change")
    c.version += 1
    c.identity = None
    c.verified_until = None
    c.receipt = {}
    c.context = {k: c.context[k] for k in ("documents", "index", "agent") if k in c.context}
    c.last = {}
    code = f"{secrets.randbelow(1000000):06}"
    nonce = uid()
    c.challenge = dict(
        count=count + 1,
        nonce=nonce,
        owner=customer.id,
        sent=time.time(),
        attempts=0,
        verifier=sign(c.id + customer.id + nonce + code),
    )
    audit(db, c, "challenge")
    return {"inbox": code}


def verify(db, c, code):
    data = c.challenge
    guard(c.phase == "bot" and "verifier" in data, "Request a new code.")
    ok = data["sent"] + 120 > time.time() and hmac.compare_digest(
        data["verifier"], sign(c.id + data["owner"] + data["nonce"] + code)
    )
    data = {**data, "attempts": data["attempts"] + 1}
    if ok:
        c.identity = data["owner"]
        c.verified_until = min(c.expires, now() + timedelta(minutes=5))
        c.version += 1
    if ok or data["attempts"] >= 3 or data["sent"] + 120 <= time.time():
        data.pop("verifier")
    c.challenge = data
    audit(db, c, "verified" if ok else "denied")
    return {"verified": ok, "retry": "verifier" in data}


def fingerprint(e):
    return sign(json.dumps(e.model_dump(mode="json"), sort_keys=True))
