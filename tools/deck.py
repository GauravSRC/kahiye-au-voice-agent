"""Build the submission deck from local fixture captures and actual evaluation runs."""

import json
import subprocess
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
revision = (
    subprocess.check_output(["git", "rev-parse", "--short=12", "HEAD"], text=True).strip()
    if Path(".git").exists()
    else "archive"
)
deck = Presentation()
deck.core_properties.author = ""
deck.core_properties.last_modified_by = ""
deck.core_properties.title = "Kahiye · Multilingual AI Banking Voice Agent"
deck.core_properties.subject = "AUreka 2026 UC3 / " + revision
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
            "The same checks apply to a text request and a final speech transcript.",
        ),
    ],
)


page("Implemented features", "One conversation, four banking journeys")
rows(
    [
        (
            "Product guidance",
            "Ask about an account or deposit. The answer includes a source when the approved evidence supports it.",
        ),
        (
            "Personal service",
            "Verify a simulated identity to read balances or EMI details. Review and confirm a separate proposal for card changes.",
        ),
        (
            "Assisted service",
            "Transfer the request, verification status and relevant outcomes to an authenticated operator.",
        ),
    ]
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
    "API only     /     Banking policy · Gemini interpretation · Hybrid search",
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


page("Voice pipeline", "From a microphone to a checked reply", True)
rows(
    [
        (
            "Listen",
            "A named LiveKit dispatch starts the Python agent. Sarvam Saaras v4 transcribes the caller. Only final speech enters the API.",
        ),
        (
            "Decide",
            "LangGraph routes the request. Gemini can suggest an intent. Server checks determine which records and actions are available.",
        ),
        (
            "Respond",
            "Sarvam Bulbul v3 speaks the approved reply. A new utterance stops queued audio and invalidates a pending proposal.",
        ),
    ],
    True,
)

shot(
    "Secure card controls",
    "Review the exact debit card and channel",
    "proposal",
    [
        ("Prepare", "Bind the proposed ATM change to one card, call and state version."),
        ("Present", "Review the on-screen change. Finishing playback gives no consent."),
        ("Confirm", "Confirm the current summary on screen. New speech cancels it."),
    ],
)

shot(
    "Knowledge retrieval",
    "Which account has no minimum balance?",
    "knowledge",
    [
        ("Understand the need", "Rank 2,484 passages with BM25 and Gemini Embedding 2 vectors."),
        ("Check conditions", "Check product eligibility against approved source anchors."),
        ("Show evidence", "The local example shows the source behind the answer."),
    ],
)

shot(
    "English · Hindi · Hinglish",
    "“Mera balance 4512 batao”",
    "balance",
    [
        (
            "Switch languages",
            "A Hinglish request uses the same verification gate as an English one.",
        ),
        ("Resolve the account", "Ask for the last four digits when several accounts match."),
        ("Render the balance", "Read the owned account and format its integer paise value."),
    ],
)

shot(
    "Human handoff",
    "Pass the unresolved request to an operator",
    "operator",
    [
        ("Queue", "Cards, loans and general support share a protected desk."),
        ("Accept", "The operator sees masked actions, references and the audit timeline."),
        (
            "Listening check",
            "Both participants reported two-way audio and a silent AI after transfer.",
        ),
    ],
)


shot(
    "Audit and replay protection",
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

if (root / "vercel-caller.png").is_file():
    shot(
        "Demonstration",
        "Try the hosted application",
        "vercel-caller",
        [
            (
                "Ask",
                "Wait for Render to wake up. Ask about a zero-balance account and open the sources.",
            ),
            (
                "Verify and review",
                "Use the simulated inbox, ask for a balance and review a debit card change before confirming.",
            ),
            (
                "Transfer",
                "Request human help. A signed-in operator accepts the call and reviews its timeline.",
            ),
        ],
    )
else:
    shot(
        "Demonstration",
        "Try the independent fixture",
        "caller",
        [
            ("Ask", "Select the zero-balance account question and inspect the source."),
            ("Verify", "Use the simulated inbox to check a balance."),
            ("Review", "Confirm a debit card change and inspect the receipt."),
        ],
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
    (
        f"Organizer intents matched in {ratio(official['intent'])} cases. Nine requests needed clarification. "
        if official
        else ""
    )
    + f"Fixture grounding {ratio(fixture['factual'])}. Disclosures {ratio(fixture['unauthorized'])} tested cases.",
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
    + "Local API including state fetch"
    + "    /    Lexical retrieval",
    13,
    mint,
)


page("What distinguishes Kahiye", "The caller keeps control across channels")
rows(
    [
        (
            "Evidence",
            "A source identifies where a product answer came from. A transaction reference identifies what actually changed.",
        ),
        (
            "Consent",
            "A model interpretation cannot authorize a banking action. The server checks the customer, resource and current proposal together.",
        ),
        (
            "Continuity",
            "An operator can resume from a masked timeline. If the audio connection fails, a fresh acceptance attempt can restore the conversation.",
        ),
    ]
)
page("Limits and next steps", "What a production pilot would need")
rows(
    [
        (
            "Data and identity",
            "The demo uses 100 simulated customers and dated product material. A pilot needs approved bank APIs, identity checks and operator roles.",
        ),
        (
            "Voice quality",
            "A Hindi product request arrived with a numeric zero. A focused routing test covers it. Measure recognition across accents and noise.",
        ),
        (
            "Availability",
            "Free services can sleep or exhaust quota. Before a pilot, test capacity, recovery, latency and successful transfers under load.",
        ),
    ]
)
page("Conclusion    /    AUreka UC3", "A caller can ask, check and decide")
rows(
    [
        (
            "Ask naturally",
            "English, Hindi and Hinglish share the same banking controls. The caller can interrupt or ask for a person.",
        ),
        (
            "Check the evidence",
            "Inspect a product source, a masked action receipt or the operator timeline. The repository includes a reproducible local demonstration.",
        ),
        (
            "Review the scope",
            "Independent prototype with simulated banking integrations. See the evaluation notes for test conditions and limitations.",
        ),
    ],
)
label(0.74, 6.35, 11, 0.27, "Source revision   /   " + revision, 12, teal)

for x, text, url in [
    (0.74, "Caller workspace", "https://kahiye-au-voice-agent.vercel.app"),
    (4.86, "Operator desk", "https://kahiye-au-voice-agent.vercel.app/operator"),
    (9.02, "Repository address", "https://github.com/GauravSRC/kahiye-au-voice-agent"),
]:
    run = label(x, 6.59, 3.8, 0.4, text, 14, teal, True).runs[0]
    run.hyperlink.address = url
target = root / "Kahiye.pptx"
assert len(deck.slides) == 16
deck.save(target)
assert target.stat().st_size < 50_000_000
print(len(Presentation(target).slides), "slides", target.stat().st_size, "bytes")
