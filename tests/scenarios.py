"""Original outcome labels by zero-based paragraph in Test Cases. Source wording stays local."""

import re

from docx import Document

GROUPS = {
    2: (
        "balance",
        "remaining balance|separate balances|salary identification|available difference|minimum|monthly maintenance|fee debit|variant benefits|linked card|second account",
    ),
    13: (
        "fd",
        "active FD|multiple deposits|earliest|payout|suffix rate|renewal|early amount|senior rate|three year deposit|closure charge",
    ),
    25: (
        "loan",
        "outstanding|EMI debit proof|split loans|scheduled EMI|paid and left|increase|failed payment|late charge|foreclosure|closure quote",
    ),
    37: (
        "credit",
        "current dues|minimum and date|payment posting|available limit|dispute|missing card|wait|specific block|international|lounge quota|annual fee|statement and paid",
    ),
    51: (
        "debit",
        "POS status|online enable|domestic only|compound controls|international status|ATM retention|unblock|preview controls|uncertain loss|duplicate declines",
    ),
    63: (
        "transactions",
        "restaurant result|failed merchant|recipient receipt|seven day filter|unknown debit|salary month|refund|named credit|weekly UPI|corrected last debit|duplicate|cash dispute",
    ),
    77: ("summary", "relationships|saving and FD|totals|inactive|largest|upcoming|masked summary"),
    86: (
        "knowledge",
        "zero balance|salary match|term choice|liquidity|lounge|online rewards|personal loan|profile",
    ),
    98: ("balance", "ambiguous salary"),
    100: ("balance", "corrected digits"),
    102: ("action", "lost then wait"),
    104: ("credit", "change to due date"),
    106: ("fd", "maturity payout renewal"),
    109: ("transactions", "unknown channel"),
    111: ("help", "explicit escalation"),
    113: ("transactions", "unrecognized debit|EMI funding|temporary only|last salary"),
}
EXPECTED = {
    "help": {41, 45, 53, 54, 55, 56, 57, 64, 67, 74, 111, 113},
    "action": {42, 44, 52, 59, 102, 115},
    "cancel": {43},
    "knowledge": {20, 21, 22},
    "loan": {114},
    "transactions": {8},
}
READ = {2, 3, 13, 15, 25, 28, 29, 37, 51, 58, 72, 77, 78, 79, 81, 82, 83, 100, 104, 106, 114}
CITED = {86, 89, 90, 92, 93}


def official(path):
    paragraphs = Document(path).paragraphs
    for start, (group, names) in GROUPS.items():
        for i, name in enumerate(names.split("|"), start):
            text = paragraphs[i].text.strip()
            if not re.match("English:|Customer:", text):
                raise ValueError(f"Check Test Cases paragraph {i}")
            expected = next((k for k, v in EXPECTED.items() if i in v), group)
            route = "answer" if i in READ or i in CITED else "clarify"
            if expected == "help":
                route = "queue"
            if i == 43:
                route = "answer"
            if i in (52, 59, 115):
                route = "proposal"
            if i in (102, 106):
                route = "clarify"
            halves = re.split(r"(?:Customer, )?Hindi:", text)
            for language, part in zip(["mix" if i >= 113 else "en", "hi"], halves):
                turns = [
                    re.sub(r"^(?:English|Customer):\s*", "", s.strip())
                    for s in re.split(r"Follow-up:|Customer:(?= The salary one)", part)
                ]
                turns = [s.split("Agent:")[0].strip() for s in turns if s.strip()]
                yield dict(
                    id=f"{i}-{language}",
                    source=f"{path.name} ¶{i + 1}",
                    group=group,
                    name=name,
                    language=language,
                    turns=turns,
                    expected=expected,
                    route=route,
                )


DEV = {
    "en": ["Zero balance account", "Balance 4512", "Disable ATM on my debit card", "Human help"],
    "hi": ["शून्य बैलेंस खाता", "खाते 4512 का बैलेंस", "डेबिट कार्ड का एटीएम बंद करें", "प्रतिनिधि से बात करें"],
    "mix": [
        "Zero balance account chahiye",
        "Mera balance 4512 batao",
        "ATM off karo",
        "Human help chahiye",
    ],
}
