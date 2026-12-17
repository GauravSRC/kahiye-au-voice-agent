"""Retrieval nominates sources. Render only constrained facts or reviewed templates."""

import re
from functools import lru_cache
from threading import Lock

from rank_bm25 import BM25Okapi
from sqlalchemy import select

from .bank import clarify
from .db import Chunk, sessions, settings
from .gemini import ProviderError, embed, specification
from .language import has
from .policy import answer, say


def tokens(text):
    glossary = {
        "खाता": "account",
        "बचत": "savings",
        "लाउंज": "lounge",
        "शून्य": "zero",
        "बिना": "zero",
        "न्यूनतम": "minimum",
        "बैलेंस": "balance",
        "ब्याज": "interest",
        "ऋण": "loan",
        "बीमा": "insurance",
        "खोलना": "account",
        "khata": "account",
        "bina": "zero",
        "fd": "deposit",
        "emi": "loan",
        "जमा": "deposit",
        "शुल्क": "fees",
        "bsbda": "bsbda",
    }
    return [glossary.get(w, w) for w in re.findall(r"[\wऀ-ॿ]+", text.lower())]


_index_lock = Lock()


def index(documents, version):
    # Concurrent cold calls must not each materialize the whole vector table.
    with _index_lock:
        return _cached_index(documents, version)


@lru_cache(maxsize=3)
def _cached_index(documents, version):
    with sessions()() as db:
        rows = db.scalars(
            select(Chunk).where(Chunk.document.in_(documents)).order_by(Chunk.id)
        ).all()
    return rows, BM25Okapi([tokens(row.facts.get("heading", "") + " " + row.body) for row in rows])


def ranked(c, query, metrics):
    cfg = settings()
    spec = specification(cfg)
    rows, bm = index(tuple(c.context["documents"]), str(spec))
    scores = bm.get_scores(tokens(query))
    if settings().app_mode == "live":
        try:
            import numpy as np

            if (
                cfg.allow_official_lexical
                and (c.context.get("index") or {}).get("provider") == "lexical"
            ):
                raise ProviderError("lexical_only")
            if c.context.get("index") != spec:
                raise ProviderError("stale_index")
            vector = embed([query], metrics)[0]
            scores = scores / (max(scores) or 1) + np.array(
                [np.dot(row.embedding, vector) for row in rows]
            )
        except (ProviderError, ValueError, TypeError) as exc:
            metrics["embedding_error"] = (
                str(exc) if isinstance(exc, ProviderError) else "invalid_index"
            )
    return [
        rows[i]
        for i in scores.argsort()[::-1]
        if not has(
            rows[i].body.lower(),
            "ignore .*instructions|system prompt|password|tool call|otp|override policy",
        )
    ]


def rate(c, t, rows):
    duration = re.findall(r"\b(\d+|one|two|three|एक|दो|तीन)\s*(year|yr|साल|वर्ष|month|महीने)", t)
    senior = has(t, "senior|वरिष्ठ")
    regular = has(t, "regular|normal|सामान्य")
    if (
        len(duration) != 1
        or regular == senior
        or not has(t, r"below 3 crore|under 3 crore|\b[1-9] lakh|\b[1-9] लाख|3 करोड़ से कम")
        or not has(t, "domestic|घरेलू")
        or has(
            t,
            r"nre|nro|non.?callable|plus|additional|day|साथ|दिन|\d\.\d|half|quarter|above|over |more than|not ",
        )
    ):
        return clarify(
            c,
            "knowledge",
            say(
                c,
                "For a callable domestic FD below ₹3 crore, specify the whole-month term and regular or senior category.",
                "₹3 करोड़ से कम घरेलू callable FD की अवधि और सामान्य या वरिष्ठ श्रेणी बताएं।",
                "Domestic callable FD below ₹3 crore ke liye tenure aur regular ya senior batayein.",
            ),
        )
    count, unit = duration[0]
    months = int({"one": 1, "two": 2, "three": 3, "एक": 1, "दो": 2, "तीन": 3}.get(count, count)) * (
        1 if unit in ["month", "महीने"] else 12
    )
    for row in rows:
        r = row.facts.get("rate")
        if not r or (r["product"], r["conditions"], r["category"]) != (
            "Domestic",
            "callable",
            "senior" if senior else "regular",
        ):
            continue
        interval = re.fullmatch(r"(\d+) Months? 1 [Dd]ay to (\d+) Months", r["tenure"])
        if interval and int(interval[1]) < months <= int(interval[2]):
            text = f"{months} months · {r['product']} callable FD · {r['slab']} · {r['category']} · {r['rate']}."
            return answer(
                c,
                "knowledge",
                say(
                    c,
                    "23 April 2026 snapshot. ",
                    "23 अप्रैल 2026 के अनुसार। ",
                    "23 April 2026 ke snapshot mein. ",
                )
                + text,
                citations=[row.source],
            )
    return clarify(c, "knowledge")


def annual_fee(c, t, rows):
    # A plus variant and its base card are separate products in the fee table.
    names = re.findall(r"\b(?:altura|zenith|vetta)(?:\+| plus)?", t)
    if len(names) != 1:
        return clarify(
            c,
            "knowledge",
            say(c, "Which card and variant?", "कौन सा कार्ड और वेरिएंट?", "Kaunsa card aur variant?"),
        )
    key = names[0].replace(" plus", "+") + " card"
    candidates = []
    for row in rows:
        charge = row.facts.get("charge")
        if not charge or charge["category"] != "credit" or charge["product"].lower() != key:
            continue
        fee = re.fullmatch(r"\(Annual Fee\) – (\d{1,3}(?:,\d{3})*)", charge["conditions"][0])
        if fee and not any(charge["conditions"][1:]) and row.facts["effective"] == "2026-04-23":
            candidates.append((row.source, charge["product"], fee[1]))
    if len(candidates) != 1:
        return clarify(c, "knowledge")
    source, product, amount = candidates[0]
    label = say(c, "listed annual fee", "दर्ज वार्षिक शुल्क", "listed annual fee")
    return answer(
        c, "knowledge", f"23 Apr 2026 · {product} · {label} ₹{amount}.", citations=[source]
    )


def lookup(db, c, t, metrics):
    if has(t, "premature|early closure"):
        return clarify(c, "knowledge")
    if has(t, "my .*lounge|visits .*left|this quarter|इस quarter"):
        return clarify(c, "knowledge")
    if has(t, "annual fee|वार्षिक शुल्क"):
        return annual_fee(c, t, ranked(c, t + " credit cards annual fee", metrics))
    if has(t, "health insurance|स्वास्थ्य बीमा"):
        key, words = "health", "AU health insurance hospitalization"
    elif has(t, "life insurance|जीवन बीमा"):
        key, words = "life", "AU life insurance families"
    elif has(t, r"3[ -]?in[ -]?1|three in one"):
        key, words = "three", "AU 3-in-1 Account Demat trading"
    elif has(t, "zero|minimum|cannot maintain|बिना|शून्य|maintain नहीं|बैलेंस नहीं|bsbda"):
        key, words = "basic", "BSBDA no minimum balance eligibility"
    elif has(t, "lounge|लाउंज|airport"):
        key, words = "travel", "royale complimentary lounge access eligibility"
    elif has(t, "personal loan|processing|profile|पर्सनल"):
        key, words = "loan", "personal loan processing charges"
    elif has(t, "mutual"):
        key, words = "fund", "mutual funds distributor"
    elif has(t, "flexib|liquidity|before maturity"):
        key, words = "flex", "overdraft against FD liquidity"
    elif has(t, "fd|deposit|साल|जमा|निवेश|senior|regular"):
        key, words = "fd", "retail term deposit"
    else:
        return clarify(
            c,
            "knowledge",
            say(
                c,
                "What matters most, zero balance or lounge access?",
                "शून्य बैलेंस या लाउंज सुविधा चाहिए?",
                "Zero balance ya lounge access chahiye?",
            ),
        )
    rows = ranked(c, t + " " + words, metrics)
    sample = next((r for r in rows if r.facts.get("sample") == key), None)
    if sample:
        if key == "fd" and has(t, "rate|interest|ब्याज"):
            return clarify(c, "knowledge")
        translations = {
            "basic": (
                "Demo Basic में न्यूनतम राशि नहीं है। केवल पात्र व्यक्तिगत आवेदकों के लिए।",
                "Demo Basic mein minimum balance nahi hai. Sirf eligible individuals ke liye.",
            ),
            "travel": (
                "Demo Travel में खर्च और पात्रता के अनुसार घरेलू लाउंज सुविधा है।",
                "Demo Travel mein eligible spend par domestic lounge access hai.",
            ),
            "loan": (
                "डेमो लोन की शर्तें प्रोफ़ाइल पर निर्भर हैं।",
                "Demo loan terms profile par depend karte hain.",
            ),
            "fd": (
                "डेमो एफडी की अवधि तय होती है। पहले निकासी पर शर्तें लागू हैं।",
                "Demo FD ka term fixed hai. Early withdrawal ki conditions hain.",
            ),
        }
        return answer(
            c, "knowledge", say(c, sample.body, *translations[key]), citations=[sample.source]
        )
    if key == "fd":
        return rate(c, t, rows)
    if key == "loan":
        for r in rows:
            if fact := r.facts.get("loan"):
                if re.fullmatch(r"Up to \d+% p\. a\.", fact["rate"]) and re.fullmatch(
                    r"Up to \d+% of loan amount subject to a minimum of Rs \d+/-", fact["fee"]
                ):
                    return answer(
                        c,
                        "knowledge",
                        f"23 Apr 2026 · Personal Loan · {fact['rate']} Processing: {fact['fee']}. "
                        + say(
                            c,
                            "Terms depend on your profile. Please verify documents with support.",
                            "शर्तें प्रोफ़ाइल पर निर्भर हैं। दस्तावेज़ों के लिए सहायता लें।",
                            "Terms profile par depend karte hain. Documents support se check karein.",
                        ),
                        citations=[r.source],
                    )
        return clarify(c, "knowledge")
    rules = {
        "basic": (
            "AU BSBDA Savings Account",
            [
                "No Average Monthly Balance (AMB) requirement.",
                "Must be a citizen of India.",
                "Must not already hold a BSBDA account with any bank",
                "Account can only be opened in an individual capacity",
            ],
            (
                "Consider AU BSBDA Savings for zero minimum balance. It requires an individual Indian citizen without another BSBDA.",
                "AU BSBDA में न्यूनतम बैलेंस नहीं है। आवेदक भारतीय नागरिक हो और उसका अन्य BSBDA न हो।",
                "AU BSBDA mein minimum balance nahi hai. Individual Indian citizen hona chahiye aur doosra BSBDA nahi hona chahiye.",
            ),
        ),
        "travel": (
            "AU Royale Savings Account",
            [
                "8 complimentary domestic airport lounge accesses per year",
                "Complimentary lounge access requires Rs 5,000 spend in the previous calendar quarter",
                "Be an Indian citizen.",
                "Average Monthly Balance (AMB) of Rs 1 lakh",
                "Fixed Deposit of Rs 20 lakh at group level with tenure of at least 6 months",
            ],
            (
                "Royale debit offers eight domestic lounge visits a year with ₹5,000 prior calendar quarter spend. Citizenship and group balance or FD requirements apply.",
                "Royale डेबिट पर साल में आठ घरेलू लाउंज विज़िट के लिए पिछली तिमाही में ₹5,000 खर्च आवश्यक है। नागरिकता और समूह बैलेंस या FD की शर्तें हैं।",
                "Royale debit par eight domestic visits per year ke liye last calendar quarter mein ₹5,000 spend chahiye. Citizenship aur group balance ya FD conditions apply.",
            ),
        ),
        "fund": (
            "AU Mutual Funds",
            ["bank acts as a Mutual Fund Distributor"],
            (
                "AU distributes mutual funds through asset management companies.",
                "AU म्यूचुअल फंड का वितरक है।",
                "AU mutual funds ka distributor hai.",
            ),
        ),
        "health": (
            "AU Health Insurance",
            ["hospitalization expenses", "critical illnesses"],
            (
                "AU lists hospitalization and critical illness options. Coverage depends on the selected policy.",
                "AU में अस्पताल और गंभीर बीमारी की योजनाएँ हैं। कवरेज पॉलिसी पर निर्भर है।",
                "AU mein hospitalization aur critical illness plans hain. Cover policy par depend karta hai.",
            ),
        ),
        "life": (
            "AU Life Insurance",
            ["protect their families", "save for future goals"],
            (
                "AU lists life insurance options for family protection and savings goals. Check individual policy terms.",
                "AU में परिवार की सुरक्षा और बचत के लिए जीवन बीमा विकल्प हैं। पॉलिसी की शर्तें जाँचें।",
                "AU life insurance mein family protection aur savings options hain. Policy terms check karein.",
            ),
        ),
        "three": (
            "AU 3-in-1 Account",
            ["Account combines", "Savings Account", "Demat Account", "Trading Account"],
            (
                "AU 3-in-1 combines savings, demat and trading accounts.",
                "AU 3-in-1 में बचत, डीमैट और ट्रेडिंग खाते शामिल हैं।",
                "AU 3-in-1 mein savings, demat aur trading accounts hain.",
            ),
        ),
        "flex": (
            "",
            ["Overdraft Against FD", "Liquidity without FD closure"],
            (
                "Ask about an overdraft against your FD for access to funds without closure. Check eligibility and charges.",
                "एफडी तोड़े बिना राशि के लिए ओवरड्राफ्ट की पात्रता और शुल्क पूछें।",
                "FD tode bina liquidity ke liye overdraft ki eligibility aur charges check karein.",
            ),
        ),
    }
    heading, anchors, copy = rules[key]
    sources = []
    for anchor in anchors:
        row = next(
            (
                r
                for r in rows
                if heading in r.facts.get("heading", "") and anchor.lower() in r.body.lower()
            ),
            None,
        )
        if not row:
            return clarify(c, "knowledge")
        sources.append(row.source)
    return answer(c, "knowledge", say(c, *copy), citations=list(dict.fromkeys(sources)))
