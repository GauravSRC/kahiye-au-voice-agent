import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .bank import clarify, read
from .knowledge import lookup
from .language import card_type, classify, halt, has, language
from .policy import answer, check_action, confirmed, discard, execute, guard, say


class Turn(TypedDict):
    text: str
    intent: str
    verified: bool
    route: str
    context: dict
    metrics: dict


def route(turn):
    if turn["intent"] in ("help", "knowledge", "greeting", "clarify", "cancel", "verify"):
        return turn["intent"]
    return "bank" if turn["verified"] else "verify"


def graph():
    flow = StateGraph(Turn)
    flow.add_node(
        "interpret", lambda t: {"intent": classify(t["text"], t["context"], t["metrics"])}
    )
    flow.add_node("authorize", lambda t: {"route": route(t)})
    flow.add_edge(START, "interpret")
    flow.add_edge("interpret", "authorize")
    flow.add_edge("authorize", END)
    return flow.compile()


router = graph()


def handoff(db, c, t):
    discard(db, c, "handoff")
    c.phase = "queued"
    topic = t + " " + c.context.get("intent", "")
    dept = (
        "Cards"
        if has(topic, "card|credit|debit|कार्ड|action|atm")
        else "Loans"
        if has(topic, "loan|emi|ऋण")
        else "General"
    )
    c.context = {**c.context, "reason": t[:160], "department": dept}
    return answer(
        c,
        "help",
        say(
            c,
            f"I've queued a simulated {dept} request. No one has joined yet. You can wait here.",
            "सहायता का अनुरोध दर्ज है। अभी कोई प्रतिनिधि जुड़ा नहीं है। कृपया प्रतीक्षा करें।",
            "Help request queue mein hai. Abhi koi agent join nahi hua. Aap wait kar sakte hain.",
        ),
        "queue",
    )


def respond(db, c, t, metrics):
    previous = c.context.get("intent", "")
    prefix = re.split(r"\bsorry\b|actually|माफ़|—नहीं|—nahi|,\s*nahi\b", t)
    if len(prefix) > 1 and prefix[-1].strip(" ,—"):
        corrected = prefix[-1].strip(" ,—")
        if card_type(corrected) and "block" in prefix[0]:
            t = "block " + corrected
        elif re.search(r"\d{4}", corrected) and "balance" in prefix[0]:
            t = "balance " + corrected
        elif "credit card" in prefix[0] and has(corrected, "due|payment"):
            t = "credit card " + corrected
        else:
            t = corrected
    if (
        previous == "knowledge"
        and c.context.get("ask")
        and has(t, "domestic|घरेलू|below|under .*crore|regular|senior|वरिष्ठ|सामान्य")
        and not has(t, "block|card|कार्ड|balance|loan|help|agent")
    ):
        t = c.context["ask"] + " " + t
    elif c.context.get("ask") and not halt(t) and not has(t, "help|agent|human"):
        if re.fullmatch(
            r"(?:the |only |मेरे )?(?:debit|credit|डेबिट|क्रेडिट|temporary|permanent|अस्थायी|स्थायी|salary|regular|senior|\d{4})(?: card| one| वाला| only)?[.!। ]*",
            t,
        ):
            t = c.context["ask"] + " " + t
    turn = router.invoke(
        dict(text=t, context={"intent": previous}, metrics=metrics, verified=c.verified)
    )
    intent = turn["intent"]
    route = turn["route"]
    if route == "help" or route == "clarify" and c.context.get("misses", 0) >= 2:
        return handoff(db, c, t)
    if route == "verify":
        reply = answer(
            c,
            intent,
            say(
                c,
                "Use the secure panel to verify, then repeat your request. Never speak the code.",
                "सुरक्षित पैनल में पुष्टि करके दोबारा पूछें। कोड बोलें नहीं।",
                "Secure panel mein verify karke phir poochhein. Code mat boliye.",
            ),
            "verify",
        )
    elif route == "greeting":
        reply = answer(
            c,
            intent,
            say(c, "Hello, how can I help?", "नमस्ते, कैसे मदद करूँ?", "Namaste, kaise help karun?"),
        )
    elif route == "cancel":
        reply = answer(
            c,
            intent,
            say(
                c,
                "I've stopped. Completed changes still apply.",
                "रुक गया। पहले किए बदलाव लागू हैं।",
                "Ruk gaya. Pehle ke changes apply hain.",
            ),
            result=(c.receipt or None) if c.verified else None,
        )
    elif route == "knowledge":
        reply = lookup(db, c, t, metrics)
    elif route == "bank":
        if intent == "action" and halt(t):
            t = "block card"
        reply = read(db, c, t, intent)
    else:
        reply = clarify(
            c,
            intent,
            say(
                c,
                "Could you rephrase, or ask for a person?",
                "फिर से बताएं या प्रतिनिधि से बात करें।",
                "Dobara batayein ya human help lein.",
            ),
        )
    missed = reply.route == "clarify"
    c.context = {
        **c.context,
        "intent": intent if intent != "clarify" else previous,
        "misses": c.context.get("misses", 0) + 1 if missed else 0,
        "ask": t[:160]
        if missed and intent in ("action", "balance", "transactions", "knowledge")
        else "",
    }
    return reply


def dialogue(db, c, e, t, metrics):
    c.language = language(t, e.language)
    if e.kind == "confirm" or confirmed(t):
        if e.kind == "confirm":
            guard(not t, "Unexpected confirmation text")
        if e.proposal or e.kind == "confirm":
            return execute(db, c, e)
        return clarify(
            c,
            "confirm",
            say(
                c,
                "There is no confirmed change. Review a proposal first.",
                "पहले बदलाव का विवरण देखें।",
                "Pehle change ka summary dekhein.",
            ),
        )
    if e.kind == "cancel":
        check_action(db, c, e)
        t = "cancel"
    discard(db, c, "new request")
    c.version += 1
    c.generation = str(e.generation)
    parts = re.split(r"\s+(?:and then|then|and also|और फिर|phir)\s+", t, maxsplit=1)
    first = respond(db, c, parts[0], metrics)
    if len(parts) == 2 and first.route == "answer" and first.intent != "cancel":
        second = respond(db, c, parts[1], metrics)
        second.speech = first.speech + second.speech
        second.citations = first.citations + second.citations
        return second
    return first
