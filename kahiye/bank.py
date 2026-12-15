import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from .db import Product, Transaction
from .language import card_type, channels, has, operation
from .policy import answer, overlay, owned, propose, require_identity, say


def rupees(value):
    if value is None:
        return "unavailable"
    return f"₹{Decimal(value) / 100:,.2f}"


def suffixes(text):
    return re.findall(r"(?<![₹\d,])\b\d{4}\b", text)


def select_products(c, t, items, kind):
    digits = suffixes(t)
    if digits:
        return [p for p in items if len(set(digits)) == 1 and p.suffix == digits[0]]
    if kind == "balance" and has(t, "salary|वेतन"):
        return [p for p in items if "salary" in (p.data["variant"] or "").lower()]
    if kind == "balance" and has(t, "second|दूसरा|दूसरे|first one|पहला"):
        slot = 2 if has(t, "second|दूसरा|दूसरे") else 1
        return [p for p in items if p.data["slot"] == slot]
    if has(t, "that account|that one|उस खाते|वही") and c.context.get("selected"):
        return [p for p in items if p.id == c.context["selected"]]
    return items


def clarify(c, intent, message=None):
    return answer(
        c,
        intent,
        message
        or say(
            c,
            "The available records don't establish that. I can connect you to support.",
            "रिकॉर्ड में इसकी पुष्टि नहीं है। सहायता के लिए प्रतिनिधि से बात करें।",
            "Records se ye confirm nahi hota. Support se baat kar sakte hain.",
        ),
        "clarify",
    )


def action(db, c, t):
    kind = card_type(t)
    if not kind and channels(t) and not has(t, r"\bcredit\b|क्रेडिट"):
        kind = "debit"
    if not kind:
        return clarify(
            c,
            "action",
            say(c, "Which card, debit or credit?", "डेबिट या क्रेडिट कार्ड?", "Debit ya credit card?"),
        )
    items = select_products(c, t, owned(db, c, kind), kind)
    if len(items) != 1 or len(suffixes(t)) > 1:
        return clarify(
            c,
            "action",
            say(
                c,
                "Please check the card type and last four digits.",
                "कार्ड का प्रकार और आखिरी चार अंक जाँचें।",
                "Card type aur last four digits check karein.",
            ),
        )
    params = operation(t)
    if not params:
        return clarify(
            c,
            "action",
            say(
                c,
                "Please specify temporary or permanent block, or one debit channel and its setting.",
                "अस्थायी या स्थायी ब्लॉक, या एक डेबिट सुविधा और उसका बदलाव बताएं।",
                "Temporary ya permanent block, ya ek debit channel aur setting batayein.",
            ),
        )
    if params["field"] != "block" and kind != "debit":
        return clarify(c, "action")
    return propose(db, c, items[0], params)


def summary(db, c, t):
    products = list(db.scalars(select(Product).filter_by(owner=c.identity)))
    if has(t, "inactive|forgotten|inactive|निष्क्रिय|भूल"):
        return clarify(c, "summary")
    if has(t, "next seven|अगले सात|7 days"):
        today = (datetime.now(UTC) + timedelta(hours=5, minutes=30)).date()
        lines = [
            p.kind + " " + d
            for p in products
            if (d := p.data.get("due") or p.data.get("maturity"))
            and str(today) <= d <= str(today + timedelta(days=7))
        ]
        return answer(
            c,
            "summary",
            ", ".join(lines)
            or say(
                c,
                "No listed dates in that window.",
                "इस अवधि में तारीख दर्ज नहीं है।",
                "Is period mein date listed nahi hai.",
            ),
        )
    lines = []
    for kind in ["balance", "fd", "loan", "credit", "debit"]:
        group = [p for p in products if p.kind == kind]
        if not group:
            continue
        if has(t, "highest|सबसे") and kind not in ("balance", "loan"):
            continue
        label = {
            "balance": "Savings",
            "fd": "FD",
            "loan": "Loan outstanding",
            "credit": "Credit card",
            "debit": "Debit card",
        }[kind]
        if has(t, "highest|सबसे"):
            if any(p.data.get("balance") is None for p in group):
                return clarify(c, "summary")
            best = max(group, key=lambda p: p.data["balance"])
            lines.append(f"{label} {best.suffix} {rupees(best.data['balance'])}")
        elif has(t, "total|across|कुल") and kind in ("balance", "fd", "loan"):
            if any(p.data.get("balance") is None for p in group):
                return clarify(c, "summary")
            lines.append(f"{label} {rupees(sum(p.data['balance'] for p in group))}")
        elif not has(t, "total|across|कुल"):
            lines.append(f"{len(group)} {label}")
    if not lines:
        return clarify(c, "summary")
    return answer(
        c,
        "summary",
        say(c, "On record, ", "दर्ज उत्पाद, ", "Records mein, ") + ", ".join(lines),
        citations=sorted({p.source for p in products}),
    )


def transactions(db, c, t, accounts):
    query = select(Transaction).where(Transaction.account.in_([p.id for p in accounts]))
    if has(t, "debit|डेबिट|कटे"):
        query = query.where(Transaction.direction == "Debit")
    elif has(t, "credit|क्रेडिट|जमा"):
        query = query.where(Transaction.direction == "Credit")
    for word in ["salary", "refund", "rajesh", "upi", "charge"]:
        if word in t:
            query = query.where(Transaction.description.ilike("%" + word + "%"))
    if has(
        t,
        "yesterday|today|this week|seven days|this month|कल|आज|इस महीने|इस हफ्ते|सात दिन|last night|failed|succe|successful|receive|duplicate|twice|pending|सफल",
    ):
        return clarify(c, "transactions")
    limit = 5 if has(t, r"\b5\b|five|पाँच|पांच|recent|हाल") else 1
    rows = list(
        db.scalars(query.order_by(Transaction.day.desc(), Transaction.row.desc()).limit(limit))
    )
    if not rows:
        return clarify(c, "transactions")
    from .language import mask

    lines = [
        f"{r.day} · {r.direction} {rupees(r.paise)} · {mask(r.description)[:42]}" for r in rows
    ]
    return answer(
        c,
        "transactions",
        say(c, "Latest on file. ", "दर्ज लेन-देन। ", "Latest records. ") + "; ".join(lines),
        citations=[r.source for r in rows],
    )


def read(db, c, t, intent):
    require_identity(c)
    if intent == "summary":
        return summary(db, c, t)
    if intent == "action":
        return action(db, c, t)
    kind = "balance" if intent == "transactions" else intent
    items = select_products(c, t, owned(db, c, kind), kind)
    if not items:
        return clarify(c, intent)
    if len(items) > 1 and not has(t, r"\bboth\b|all accounts|दोनों|सभी"):
        digits = ", ".join(p.suffix for p in items)
        return clarify(
            c, intent, say(c, "Which ending? ", "कौन से अंतिम अंक? ", "Kaun se last digits? ") + digits
        )
    if intent == "transactions":
        return transactions(db, c, t, items)
    p = items[0]
    if len(items) == 1:
        c.context = {**c.context, "selected": p.id}
    d = p.data
    if kind == "balance":
        if has(t, "minimum|maintain|benefit|charge|lower|फायदे|चार्ज") or (
            has(t, "why|क्यों") and not has(t, r"\bzero\b|शून्य|shunya")
        ):
            return clarify(c, intent)
        label = say(c, "Available balance", "उपलब्ध राशि", "Available balance hai")
        msg = (
            label
            + ". "
            + ", ".join(
                f"{x.data.get('variant') or 'Savings'} ••{x.suffix} {rupees(x.data['balance'])}"
                for x in items
            )
        )
        if has(t, "why|क्यों|kyun"):
            msg += say(
                c,
                ". The record gives no reason.",
                ". कारण दर्ज नहीं है।",
                ". Reason record mein nahi hai.",
            )
    elif kind == "fd":
        if has(
            t,
            "renew|receive|payout|break|close|मिलेंगे|तोड़|मिलेगा|renew|कितने पैसे|multiple|more than one|एक से ज्यादा|अलग-अलग",
        ):
            return clarify(c, intent)
        msg = (
            say(c, "Recorded FD value", "दर्ज एफडी राशि", "FD value hai")
            + f" {rupees(d['balance'])}, {d['rate'] or 'rate unavailable'}. "
            + say(c, "Maturity", "परिपक्वता", "Maturity hai")
            + f" {d['maturity'] or 'unavailable'}."
        )
    elif kind == "loan":
        if has(t, "fail|बाउंस|बढ़|कट गई|कल |paid yesterday|late fee|bounce charge"):
            return clarify(c, intent)
        if has(t, "next emi|अगली emi|emi due date") and not has(t, "failed|late charge"):
            note = say(c, "Scheduled EMI", "निर्धारित ईएमआई", "Scheduled EMI hai")
            return answer(
                c,
                intent,
                f"{note} {rupees(d['emi'])} · {d['due'] or 'date unavailable'}.",
                citations=[p.source],
            )
        if has(
            t,
            "yesterday|deducted|succe|debit|failed|bounce|late|why|early|close|foreclos|increas|कल |कट गई|बढ़|फेल|अलग|both|payment",
        ):
            return clarify(c, intent)
        if has(t, "paid|left|बाकी|भर चुकी"):
            msg = f"EMIs {d['paid']} paid, {d['left']} left."
        elif has(t, "emi|due|किस्त|ईएमआई"):
            msg = (
                say(c, "Scheduled EMI", "निर्धारित ईएमआई", "Scheduled EMI hai")
                + f" {rupees(d['emi'])} · {d['due'] or 'date unavailable'}."
            )
        else:
            msg = (
                say(c, "Loan outstanding", "बकाया कर्ज", "Loan baki hai")
                + f" {rupees(d['balance'])}."
            )
    else:
        state = overlay(db, c, p)
        d = {**d, **(state.data if state else {})}
        if has(
            t,
            "annual|lounge|payment yesterday|previous|available credit|limit .*left|fully paid|minimum|why|क्यों|बाकी है|declined twice|दो बार|पिछला|कल .*payment|payment किया",
        ):
            return clarify(c, intent)
        status = d.get(
            "block", say(c, "block status unreported", "ब्लॉक स्थिति अज्ञात", "block status unknown")
        )
        msg = f"{kind.title()} ••{p.suffix} · "
        if kind == "debit":
            msg += (
                status
                + ". "
                + ", ".join(f"{k} {d[k] or 'unavailable'}" for k in ["ATM", "POS", "ECOM"])
            )
        elif has(t, "status|block|स्थिति"):
            msg += status
        elif has(t, "limit|लिमिट"):
            msg += f"Total limit {rupees(d['limit'])}"
        elif has(t, "bill date|statement"):
            msg += f"Bill {d['bill'] or 'unavailable'}"
        else:
            msg += (
                say(c, "Outstanding", "बकाया", "Baki hai")
                + f" {rupees(d['balance'])}. Due {d['due'] or 'unavailable'}."
            )
    return answer(c, intent, msg, citations=sorted({x.source for x in items}))
