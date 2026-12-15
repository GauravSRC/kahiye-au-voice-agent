"""Only final events can reach this code, inside the interaction row lock."""

import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select

from .contracts import Proposal, Receipt, Reply
from .db import Action, Overlay, Product, audit, now, uid


def say(c, en, hi, mix):
    return {"en": en, "hi": hi, "mix": mix}[c.language]


def guard(condition, message="State changed. Refresh the call.", code=409):
    if not condition:
        raise HTTPException(code, message)


def answer(c, intent, text, route="answer", **kwargs):
    return Reply(
        intent=intent, route=route, speech=[text], language=c.language, version=c.version, **kwargs
    )


def require_identity(c):
    guard(c.verified, "Verify this session first.", 403)


def owned(db, c, kind):
    require_identity(c)
    return list(
        db.scalars(
            select(Product)
            .filter_by(owner=c.identity, kind=kind)
            .order_by(Product.source, Product.id)
        )
    )


def overlay(db, c, product):
    require_identity(c)
    guard(product.owner == c.identity, "Wrong resource", 403)
    return db.get(Overlay, (c.workspace, product.id))


def pending(db, c):
    return db.get(Action, c.pending) if c.pending else None


def discard(db, c, reason):
    action = pending(db, c)
    if action:
        action.state = "expired" if now() >= action.expires or not c.verified else "cancelled"
        c.pending = None
        audit(db, c, action.state, reference=action.id, reason=reason)


def view(action):
    return Proposal(
        id=action.id,
        summary=action.summary,
        checkpoint=action.checkpoint,
        expires=action.expires.timestamp(),
    )


def propose(db, c, product, params):
    current = overlay(db, c, product)
    data = {**product.data, **(current.data if current else {})}
    key, value = params["field"], params["value"]
    guard(product.kind in ("credit", "debit") and allowed(product, params))
    if data.get("block") or data.get(key) == value or (key != "block" and not data.get(key)):
        return answer(
            c,
            "action",
            say(
                c,
                "This card is blocked, already set, or missing that control. Ask for human help.",
                "कार्ड ब्लॉक है या बदलाव उपलब्ध नहीं है। सहायता लें।",
                "Card blocked hai ya change available nahi hai. Help lein.",
            ),
            "clarify",
        )
    operation = f"{key} → {value}"
    summary = f"{product.kind.title()} card •••• {product.suffix} · {operation}"
    action = Action(
        id=uid(),
        call=c.id,
        workspace=c.workspace,
        owner=c.identity,
        product=product.id,
        params=params,
        summary=summary,
        version=c.version,
        revision=current.revision if current else 0,
        expires=min(now() + timedelta(seconds=90), c.verified_until),
        generation=c.generation,
    )
    db.add(action)
    c.pending = action.id
    audit(
        db,
        c,
        "prepared",
        reference=action.id,
        resource=product.suffix,
        parameters=params,
        source=product.source,
    )
    desc = (
        summary.replace("••••", "ending in")
        .replace("→", "to")
        .replace(product.suffix, " ".join(product.suffix))
    )
    if c.voice:
        return answer(
            c,
            "action",
            say(
                c,
                f"{desc}. Review the change on screen and press Confirm.",
                f"{desc}। स्क्रीन पर बदलाव जाँचें और पुष्टि करें।",
                f"{desc}. Screen par check karke Confirm dabayein.",
            ),
            "proposal",
            proposal=view(action),
        )
    return answer(
        c,
        "action",
        say(
            c,
            f"{desc}. Do you confirm?",
            f"{desc}। क्या आप पुष्टि करते हैं?",
            f"{desc}. Kya aap confirm karte hain?",
        ),
        "proposal",
        proposal=view(action),
    )


def allowed(product, params):
    if params["field"] == "block":
        return params["value"] in ["Temporary", "Permanent"]
    return (
        product.kind == "debit"
        and params["field"] in ["ECOM", "ATM", "POS"]
        and params["value"] in ["Enabled", "Disabled"]
    )


def check_action(db, c, e):
    require_identity(c)
    a = pending(db, c)
    guard(
        a
        and str(e.proposal) == a.id
        and a.call == c.id
        and a.workspace == c.workspace
        and a.owner == c.identity
        and a.version == c.version
        and a.state == "awaiting"
        and now() < a.expires,
        "Proposal expired or superseded",
    )
    return a


def present(db, c, e, worker):
    a = check_action(db, c, e)
    guard(
        not worker and e.kind == "present",
        "Invalid presentation channel",
        403,
    )
    guard(a.generation == str(e.generation) == c.generation and not a.checkpoint)
    a.checkpoint = uid()
    response = Reply.model_validate(c.last)
    response.proposal = view(a)
    return response


def confirmed(text):
    return bool(
        re.fullmatch(
            r"(yes( please| i confirm)?|confirm|i confirm|haan|han|haan ji|ji haan|हाँ|हां|जी हाँ|पुष्टि करता हूँ|पुष्टि करती हूँ)[.!।]*",
            text.strip().lower(),
        )
    )


def execute(db, c, e):
    a = check_action(db, c, e)
    guard(
        a.checkpoint
        and a.checkpoint == str(e.checkpoint)
        and (
            not c.voice
            or (e.kind == "confirm" and a.generation == c.generation == str(e.generation))
        ),
        "Presentation and explicit confirmation required",
        403,
    )
    product = db.get(Product, a.product)
    state = overlay(db, c, product)
    guard(allowed(product, a.params) and (state.revision if state else 0) == a.revision)
    if not state:
        state = Overlay(workspace=c.workspace, product=product.id, data={}, revision=0)
        db.add(state)
    guard(not state.data.get("block"))
    require_identity(c)
    guard(now() < a.expires)
    field, value = a.params["field"], a.params["value"]
    state.data = {**state.data, field: value}
    state.revision += 1
    db.flush()
    db.refresh(state)
    guard(state.data.get(field) == value, "Unverified outcome", 503)
    a.state = "executed"
    c.pending = None
    receipt = Receipt(reference=a.id, summary=a.summary, state=state.data[field])
    a.result = c.receipt = receipt.model_dump(mode="json")
    c.version += 1
    audit(
        db,
        c,
        "executed",
        reference=a.id,
        parameters=a.params,
        resource=product.suffix,
        confirmation=str(e.event),
        checkpoint=a.checkpoint,
        outcome=value,
    )
    msg = say(c, "Done", "बदलाव हो गया", "Ho gaya")
    return answer(
        c, "confirm", f"{msg}. {a.summary}. Reference {a.id[:8]}.", "receipt", result=receipt
    )
