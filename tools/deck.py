"""Build the submission deck from local fixture captures and actual evaluation runs."""

import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Inches, Pt

root = Path("artifacts")
team = json.loads(Path("tools/team.json").read_text())
fixture = json.loads((root / "fixture.json").read_text(encoding="utf8"))["summary"]
official = (
    json.loads((root / "official.json").read_text(encoding="utf8"))["summary"]
    if (root / "official.json").exists()
    else None
)
deck = Presentation()
deck.slide_width = Inches(13.333)
deck.slide_height = Inches(7.5)
navy = "102E43"
teal = "006D65"
mint = "9AE6CE"
cream = "F7F6F1"
grey = "486377"
white = "FFFFFF"


def shape(x, y, w, h, color, style=MSO_SHAPE.RECTANGLE):
    obj = slide.shapes.add_shape(style, Inches(x), Inches(y), Inches(w), Inches(h))
    obj.fill.solid()
    obj.fill.fore_color.rgb = RGBColor.from_string(color)
    obj.line.fill.background()
    obj.shadow.inherit = False
    return obj


def label(x, y, w, h, copy, size=19, color=navy, bold=False, face="Aptos"):
    obj = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = obj.text_frame
    tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    p = tf.paragraphs[0]
    p.text = copy
    p.font.name = face
    p.font.bold = bold
    p.font.size = Pt(size)
    p.font.color.rgb = RGBColor.from_string(color)
    return p


def page(section, title, dark=False):
    global slide
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor.from_string(navy if dark else cream)
    accent = mint if dark else teal
    label(0.7, 0.45, 12, 0.32, section.upper(), 13, accent, True)
    label(0.68, 0.95, 12, 0.82, title, 34, white if dark else navy, True)
    shape(0.7, 7, 11.9, 0.012, teal if dark else "CBDAD5")
    label(0.7, 7.1, 9, 0.24, "Kahiye    /    AUreka 2026    /    UC3", 10, accent)
    label(12.2, 7.1, 0.6, 0.24, str(len(deck.slides)), 10, accent)


def rows(items, dark=False):
    for n, (title, detail) in enumerate(items):
        y = 2.06 + n * 1.5
        shape(0.73, y, 0.055, 1.06, mint if dark else teal)
        label(1, y, 3.34, 1.3, title, 22, mint if dark else teal, True)
        label(4.56, y + 0.03, 7.64, 1.3, detail, 19, white if dark else navy)


def shot(section, title, name, items):
    page(section, title)
    for n, (term, copy) in enumerate(items):
        y = 2.17 + n * 1.53
        label(0.72, y, 4.2, 0.45, term, 18, teal, True)
        label(0.72, y + 0.4, 4.04, 1.06, copy, 16)
    image = slide.shapes.add_picture(
        str(root / (name + ".png")), Inches(5.02), Inches(1.82), width=Inches(7.6)
    )
    if image.height > Inches(4.82):
        image.width = int(image.width * Inches(4.82) / image.height)
        image.height = Inches(4.82)
        image.left = Inches(8.82) - image.width // 2
    label(
        5.03,
        6.72,
        7.5,
        0.25,
        "CHROME  /  VERCEL PRODUCTION"
        if name.startswith("vercel-")
        else "CHROME  /  LOCAL TEXT SESSION  /  INDEPENDENT FIXTURE",
        10,
        teal,
        True,
    )


def ratio(pair):
    return f"{pair[0]} / {pair[1]}"


page("AUreka 2026    /    Multilingual inbound voice agent", "", True)
label(0.72, 1.48, 7, 1.5, "Kahiye", 82, white, True)
label(0.8, 3.14, 6.5, 0.8, "कहिए", 40, mint, True, "Nirmala UI")
label(0.8, 4.18, 8, 1.2, "Banking conversations with explicit consent", 28, white)
for i, height in enumerate(
    [
        0.2,
        0.4,
        0.8,
        1.5,
        2.2,
        1.8,
        1,
        0.6,
        1.4,
        2.7,
        3.3,
        2.8,
        1.9,
        0.8,
        1.1,
        1.8,
        1.3,
        0.65,
        0.4,
        0.18,
    ]
):
    shape(8.15 + i * 0.218, 3.19 - height / 2, 0.072, height, mint)
label(
    0.8, 5.88, 11, 0.54, team["team"] + "    /    " + " & ".join(team["members"]), 20, white, True
)
label(0.8, 6.39, 9, 0.38, team["institution"], 15, mint)

page("Customer need", "A caller may change course mid-sentence")
rows(
    [
        (
            "Conversation",
            "A caller can mix Hindi with English banking terms, correct an account number or interrupt a card request.",
        ),
        (
            "Control",
            "A phone connection alone cannot establish who may see a balance or change a card. The API checks identity and explicit consent.",
        ),
        (
            "Continuity",
            "A specialist needs the unresolved request and verified outcomes so that a caller can continue from the last step.",
        ),
    ]
)
shot(
    "Caller experience",
    "Start in the caller’s preferred language",
    "caller",
    [
        ("Choice", "English, Hindi and Hinglish share a single workspace."),
        ("Private steps", "Verification stays in a dedicated simulated inbox."),
        (
            "Readiness",
            "Live speech requires configured providers. Screens show the tested text path.",
        ),
    ],
)

page("System design", "Server policy authorizes every banking action", True)
for x, title, body in [
    (0.7, "Browser", "React + TypeScript\nCaller or operator"),
    (4.89, "Voice worker", "LiveKit Agents\nSarvam STT and TTS"),
    (9.08, "FastAPI", "Dialogue graph\nPolicy and audit"),
]:
    shape(x, 2.14, 3.52, 1.93, "1D4658")
    label(x + 0.21, 2.39, 3, 0.4, title, 21, mint, True)
    label(x + 0.21, 3, 3.1, 0.94, body, 17, white)
for x in (4.32, 8.51):
    label(x, 2.85, 0.58, 0.53, "↔", 24, mint)
label(
    0.72,
    4.31,
    12,
    0.6,
    "LiveKit Cloud carries audio. Text turns go directly to the same API.",
    18,
    white,
)
shape(0.72, 5.08, 11.88, 1.37, mint)
label(
    0.99,
    5.29,
    11.3,
    0.4,
    "API only     /     Policy · Approved keyword search · Gemini interpretation and staged embeddings",
    17,
    navy,
    True,
)
label(
    0.99,
    5.85,
    11.3,
    0.45,
    "Vercel serves React. Render runs FastAPI. Supabase stores mock records in a private schema.",
    16,
)

shot(
    "Journey 1    /    General information",
    "Which account has no minimum balance?",
    "knowledge",
    [
        ("Understand the need", "Resolve the question to an approved product feature."),
        ("Check conditions", "The organizer path checks BSBDA eligibility against CASA+TD KB."),
        ("Show evidence", "The source panel identifies the record used for the answer."),
    ],
)
shot(
    "Journey 2    /    Personal information",
    "“Mera balance 4512 batao”",
    "balance",
    [
        ("Verify once", "The server checks the customer, call, expiry and attempts."),
        ("Resolve the account", "Ask for the last four digits when several accounts match."),
        ("Render the balance", "Read the owned account and format its integer paise value."),
    ],
)
shot(
    "Journey 3    /    Controlled action",
    "Review the exact debit card and channel",
    "proposal",
    [
        ("Prepare", "Bind the proposed ATM change to one card, call and state version."),
        ("Present", "On a call, review the visible change. Draining speech cannot authorize it."),
        ("Confirm", "Confirm the current summary on screen. New speech cancels it."),
    ],
)
shot(
    "Journey 3    /    Verified result",
    "A receipt follows the simulated change",
    "receipt",
    [
        ("Apply once", "PostgreSQL locks serialize competing confirmation and cancellation."),
        (
            "Check the result",
            "Read the updated state and record the outcome in the same transaction.",
        ),
        ("Recover", "Use the original operation reference after a lost response."),
    ],
)
shot(
    "Journey 4    /    Assisted service",
    "Pass the unresolved request to an operator",
    "operator",
    [
        ("Queue", "Cards, loans and general support share a protected desk."),
        ("Accept", "The operator sees masked actions, references and the audit timeline."),
        (
            "Media recovery",
            "Two local contexts tested denial and rejoin. Human audio remains unverified.",
        ),
    ],
)

page("Evidence boundaries", "What the supplied records can answer")
if official:
    rows(
        [
            (
                "100 customers",
                "The workbook joins 1,742 transactions to 177 accounts. It contains 67 aggregate FD records and 52 loans.",
            ),
            (
                "79 debit cards",
                "82 credit cards were imported. The workbook omits the variant for 25 of them. Block status starts unknown.",
            ),
            (
                "Dated pricing",
                "Use the supplied 23 April 2026 snapshot for supported terms. Ask for missing qualifiers. A due date alone cannot prove a debit.",
            ),
        ]
    )
else:
    rows(
        [
            (
                "Fixture profiles",
                "Two synthetic customers exercise overlapping card and account endings.",
            ),
            (
                "Dated pricing",
                "Organizer pricing requires private ingestion and matching qualifiers.",
            ),
            ("Missing detail", "A due date alone cannot prove a successful debit."),
        ]
    )

page("Evaluation    /    Local development data", "Measured text outcomes", True)
for i, (value, title) in enumerate(
    [
        (ratio(fixture["outcomes"]), "Fixture journeys and edge cases"),
        (ratio(fixture["audit"]), "Fixture audit checks"),
        (
            ratio(official["outcomes"]) if official else "Pending",
            "Organizer intent + route matches",
        ),
    ]
):
    x = 0.72 + 4.02 * i
    label(x, 2.08, 3.9, 0.85, value, 36, mint, True)
    label(x, 3, 3.83, 1, title, 16, white)
timing = fixture["timing_ms"]
label(
    0.74,
    4.1,
    12,
    0.7,
    f"Fixture API   ·   {timing['n']} samples   ·   p50 {timing['p50']} ms   ·   p95 {timing['p95']} ms",
    23,
    white,
    True,
)
label(
    0.74,
    5.07,
    11.7,
    0.9,
    "In-process request and state fetch on local PostgreSQL. Small development set. Voice latency, speech recognition accuracy and human ratings remain unmeasured.",
    18,
    white,
)
label(
    0.74,
    6.38,
    11.7,
    0.4,
    fixture["date"][:10]
    + "    /    "
    + "Development run"
    + "    /    Lexical retrieval, no paid provider calls",
    13,
    mint,
)

page("Cold starts and coverage", "What the demo can verify")
rows(
    [
        (
            "Startup",
            "The Render command override is cleared. The API binds to the assigned port, then reports database, index and voice readiness separately.",
        ),
        (
            "Search",
            "Keyword search covers 2,484 chunks. Gemini indexing paused at 1,976. The remaining 508 need more free quota.",
        ),
        (
            "Speech",
            "LiveKit Cloud hosts the Mumbai worker. Named dispatch starts the job. A short lease detects lost workers. Verify two-way sound separately.",
        ),
    ]
)
page("Trust and limitations", "What still needs live validation")
rows(
    [
        (
            "Media",
            "Sarvam processed generated speech through LiveKit. People still need to check audio in both directions on the hosted system.",
        ),
        (
            "Coverage",
            "Some utterances still need clarification or human help. The test matrix measures routing separately from factual correctness.",
        ),
        (
            "Potential impact",
            "A verified session could reduce repeated questions. Measure repeat verification, resolution time and successful transfers in a pilot.",
        ),
    ]
)
if (root / "vercel-caller.png").is_file():
    shot(
        "Deployment    /    Hosted application",
        "From a public URL to a private record",
        "vercel-caller",
        [
            (
                "Public routes",
                "Caller and operator pages loaded without a Vercel account, including on reload.",
            ),
            (
                "Service status",
                "Render serves the API with a restricted Supabase login. The first request may take a minute.",
            ),
            (
                "Remaining checks",
                "Check the voice agent and remaining allowance before a live call. Verify handoff with two people.",
            ),
        ],
    )
    label(0.72, 6.68, 4.15, 0.28, "Open the hosted application", 12, teal, True).runs[
        0
    ].hyperlink.address = "https://kahiye-au-voice-agent.vercel.app"

page("Demonstration", "Try the hosted demo")
rows(
    [
        (
            "Reproduce",
            "Open the caller link. Allow time for Render to wake up. Use only the mock profiles and keep codes out of speech.",
        ),
        (
            "Try the journeys",
            "Ask about zero balance. Verify Demo 001, select a savings account, request a temporary debit block and confirm.",
        ),
        (
            "Review",
            "Request human help. Sign in privately on the operator page and accept the request. Inspect the action and its audit trail.",
        ),
    ]
)
for x, text, url in [
    (0.74, "Caller workspace", "https://kahiye-au-voice-agent.vercel.app"),
    (4.86, "Operator desk", "https://kahiye-au-voice-agent.vercel.app/operator"),
    (9.02, "Repository address", "https://github.com/GauravSRC/kahiye-au-voice-agent"),
]:
    run = label(x, 6.55, 3.8, 0.4, text, 14, mint, True).runs[0]
    run.hyperlink.address = url
target = root / "Kahiye.pptx"
deck.save(target)
assert target.stat().st_size < 50_000_000
print(len(Presentation(target).slides), "slides", target.stat().st_size, "bytes")
