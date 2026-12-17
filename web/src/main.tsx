import React, { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  AudioLines,
  Headphones,
  Phone,
  PhoneOff,
  Mic,
  MicOff,
  Send,
  LockKeyhole,
  ShieldCheck,
  Check,
  ReceiptText,
  BookOpen,
  ArrowUpRight,
  MessageSquare,
  ChevronDown,
  Languages,
} from "lucide-react";
import type { Room } from "livekit-client";
import { Operator } from "./operator";
import {
  base,
  audioTiming,
  resumeSound,
  useMediaReports,
  connect,
  request,
  SessionEnded,
  message,
  type State,
  type Reply,
  type Call,
} from "./transport";
import "@fontsource-variable/dm-sans";
import "@fontsource-variable/noto-sans-devanagari";
import "./style.css";

type Ready = {
  live: boolean;
  voice_eligible: boolean;
  lexical_only: boolean;
  official: boolean;
  profiles: number;
  imported: boolean;
  worker?: { path: string; model: string };
};
type Line = { user?: string; body: string; sources?: string[] };
const operator = location.pathname === "/operator";
const labels = {
  en: [
    "Hello, how can I help you today?",
    "Zero balance account",
    "My balance",
    "Debit card status",
  ],
  hi: [
    "नमस्ते, मैं आपकी कैसे मदद करूँ?",
    "शून्य बैलेंस खाता",
    "मेरा बैलेंस",
    "डेबिट कार्ड की स्थिति",
  ],
  mix: [
    "Namaste, aaj main kaise help karun?",
    "Zero balance account",
    "Mera balance batao",
    "Debit card status kya hai?",
  ],
};

function Caller() {
  const [status, setStatus] = useState<Ready>();
  const [lang, setLang] = useState<keyof typeof labels>("en");
  const [call, setCall] = useState<Call>();
  const [state, setState] = useState<State>();
  const [lines, setLines] = useState<Line[]>([]);
  const [input, setInput] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [alias, setAlias] = useState("Demo 001");
  const [inbox, setInbox] = useState("");
  const [muted, setMuted] = useState(false);
  const [mediaRoom, setMediaRoom] = useState<Room>();
  const [invalidated, setInvalidated] = useState<string>();
  useMediaReports(mediaRoom, call?.interaction, call?.token, state?.attempt);
  const [show, setShow] = useState(true);
  const room = useRef<Room | null>(null);
  const timing = useRef<ReturnType<typeof audioTiming> | null>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const seen = useRef(-1);
  const session = useRef<Call | undefined>(undefined);
  const voice = !!call?.media;
  const pending =
    state?.proposal?.id === invalidated ? undefined : state?.proposal;
  const receipt = state?.result;
  const bot = !state || state.phase === "bot";
  const verified = state?.verified;
  const [welcome, ...topics] = labels[lang];

  useEffect(() => {
    request<Ready>("/ready")
      .then(setStatus)
      .catch((e) =>
        setError(
          base
            ? message(e) + " Reload to retry."
            : "Preview only. The hosted banking API is not connected yet.",
        ),
      );
  }, []);
  useEffect(() => {
    if (transcript.current)
      transcript.current.scrollTop = transcript.current.scrollHeight;
  }, [lines, show]);
  function append(reply: Reply) {
    if (!reply.speech?.length || reply.version <= seen.current) return;
    seen.current = reply.version;
    if (reply.degraded) setError(reply.degraded);
    setLines((list) => [
      ...list,
      { body: reply.speech.join(" "), sources: reply.citations },
    ]);
  }
  async function refresh(c: Call) {
    const next = await request<State>("/state", c.token);
    if (session.current === c) {
      setState((prev) => (prev && prev.version > next.version ? prev : next));
      if (c.media && next.last?.speech) append(next.last);
      if (next.error) setError(next.error);
    }
    return next;
  }
  useEffect(() => {
    if (!call || busy) return;
    const id = setInterval(
      () =>
        refresh(call).catch(async (e) => {
          if (session.current !== call) return;
          if (e instanceof SessionEnded) await end(false);
          setError(message(e));
        }),
      voice ? 1100 : 3000,
    );
    return () => clearInterval(id);
  }, [call, busy]);
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  async function start(live: boolean) {
    if (session.current) return session.current;
    const c = await request<Call>("/calls", "", {
      voice: live,
      language: lang,
    });
    session.current = c;
    setCall(c);
    const initial = await refresh(c);
    if (c.media) {
      timing.current = audioTiming((key, ms) => {
        void request<State>("/state", c.token)
          .then((s) => sendEvent(c, s, "metrics", "", { [key]: ms }))
          .catch(() => {});
      });
      try {
        room.current = await connect(
          c.media,
          (s) => {
            if (session.current === c) setError(s);
          },
          timing.current.attach,
          () => {
            if (session.current !== c) return;
            void refresh(c)
              .then((s) => {
                if (s.phase !== "bot") return;
                if (s.proposal) setInvalidated(s.proposal.id);
                return sendEvent(c, s, "invalidate");
              })
              .catch(() =>
                setError("Connection interrupted. End and restart the call."),
              );
          },
        );
        setMediaRoom(room.current);
      } catch (e) {
        session.current = undefined;
        timing.current.close();
        timing.current = null;
        setCall(undefined);
        setState(undefined);
        await sendEvent(c, initial, "end").catch(() => {});
        throw e;
      }
    }
    return c;
  }
  async function sendEvent(
    c: Call,
    s: State,
    kind: string,
    transcript = "",
    metrics = {},
  ) {
    const reply = await request<Reply>("/events", c.token, {
      kind,
      transcript,
      metrics,
      language: lang,
      version: s.version,
      interaction: c.interaction,
      event: crypto.randomUUID(),
      generation: kind === "turn" ? crypto.randomUUID() : s.generation,
      proposal: s.proposal?.id,
      checkpoint: s.proposal?.checkpoint,
    });
    if (!["end", "metrics"].includes(kind)) {
      append(reply);
      await refresh(c);
    }
    return reply;
  }
  async function send(text: string) {
    if (!text.trim()) return;
    setInput("");
    const c = await start(false);
    const s = await refresh(c);
    setLines((l) => [
      ...l,
      {
        user: "You",
        body: /\d(?:[\d, .-])*\d{4}|otp|pin\b|code/i.test(text)
          ? "Private input hidden"
          : text,
      },
    ]);
    await sendEvent(c, s, "turn", text);
  }
  useEffect(() => {
    if (!call || !state || voice || !pending || pending.checkpoint || busy)
      return;
    const timer = setTimeout(
      () =>
        void run(async () => {
          await sendEvent(call, state, "present");
        }),
      350,
    );
    return () => clearTimeout(timer);
  }, [pending?.id, busy, voice]);
  async function end(notify = true) {
    session.current = undefined;
    timing.current?.close();
    timing.current = null;
    await room.current?.disconnect();
    room.current = null;
    setInbox("");
    setCall(undefined);
    setState(undefined);
    setLines([]);
    setInput("");
    setMuted(false);
    setMediaRoom(undefined);
    setInvalidated(undefined);
    setError("");
    seen.current = -1;
    if (notify && call && state) await sendEvent(call, state, "end");
  }
  async function issue() {
    const c = await start(false);
    const data = await request<{ inbox: string }>("/challenge", c.token, {
      alias,
    });
    setInbox(data.inbox);
    setLines([]);
    await refresh(c);
  }
  async function verify(el: HTMLFormElement) {
    const code = new FormData(el).get("code");
    el.reset();
    const data = await request<{ verified: boolean; retry: boolean }>(
      "/verify",
      call!.token,
      { code },
    );
    if (!data.retry) setInbox("");
    if (!data.verified)
      setError(
        data.retry ? "Incorrect code. Try again." : "Request a new code.",
      );
    await refresh(call!);
  }
  async function confirm(kind: string) {
    try {
      await sendEvent(call!, state!, kind);
    } catch (e) {
      const check = await request<{ state: string }>(
        "/results/" + pending!.id,
        call!.token,
      ).catch(() => null);
      await refresh(call!);
      if (check?.state !== "executed")
        setError(
          check
            ? message(e)
            : "Outcome unknown. Check the receipt before trying again.",
        );
    }
  }
  const help = () =>
    run(async () => {
      if (voice) {
        await request("/help", call!.token, {});
        await refresh(call!);
      } else await send("Human help");
    });
  return (
    <main>
      <div className="title">
        <div>
          <h1>Banking assistant</h1>
          <p>Ask in English, Hindi or Hinglish.</p>
        </div>
        <label className="select">
          <Languages />
          <select
            aria-label="Conversation language"
            value={lang}
            onChange={(e) => setLang(e.target.value as keyof typeof labels)}
          >
            <option value="en">English</option>
            <option value="hi">हिन्दी</option>
            <option value="mix">Hinglish</option>
          </select>
          <ChevronDown />
        </label>
      </div>
      {error && (
        <div role="alert">
          {error}{" "}
          {voice && (
            <button
              onClick={() =>
                run(async () => {
                  if (room.current) await resumeSound(room.current);
                })
              }
            >
              Enable sound
            </button>
          )}
        </div>
      )}
      <div className="grid">
        <section className="conversation panel">
          <div className="hero">
            <div>
              <span className="indicator">
                <i className={voice ? "live" : ""} />
                {call
                  ? voice
                    ? muted
                      ? "Muted"
                      : "Voice call"
                    : "Text session"
                  : status?.imported
                    ? "Ready for a question"
                    : !error && base
                      ? "Connecting to the API… Allow up to 90 seconds."
                      : "Service unavailable"}
              </span>
              <h2>
                {voice
                  ? bot
                    ? state?.error
                      ? "Call interrupted"
                      : state?.agent === "connected"
                        ? muted
                          ? "Muted"
                          : "Listening…"
                        : "Connecting voice…"
                    : "Support request"
                  : call
                    ? "Chat with Kahiye"
                    : "Talk to Kahiye"}
              </h2>
              <div className="controls">
                {call ? (
                  <>
                    <button className="end" onClick={() => run(end)}>
                      <PhoneOff />
                      {voice ? "End call" : "End session"}
                    </button>
                    {voice && (
                      <button
                        aria-label="Toggle microphone"
                        onClick={() =>
                          run(async () => {
                            await room.current?.localParticipant.setMicrophoneEnabled(
                              muted,
                            );
                            setMuted(!muted);
                          })
                        }
                      >
                        {muted ? <MicOff /> : <Mic />}
                      </button>
                    )}
                  </>
                ) : (
                  <button
                    disabled={busy || !status?.voice_eligible}
                    className="start"
                    onClick={() =>
                      run(async () => {
                        if (!status?.voice_eligible)
                          throw new Error(
                            "Voice is offline. Start the configured speech worker and live API, or use text below.",
                          );
                        await start(true);
                      })
                    }
                  >
                    <Phone /> Start call
                  </button>
                )}
              </div>
            </div>
            <div className="wave" aria-hidden="true">
              {Array.from({ length: 47 }, (_, i) => (
                <i
                  key={i}
                  style={{
                    height:
                      8 +
                      Math.pow(Math.sin(i * 0.24), 2) *
                        (22 + 84 * Math.pow(Math.sin(i * 0.109), 4)) +
                      8 * Math.sin(i * 2.9),
                    animationDelay: i * 0.06 + "s",
                  }}
                />
              ))}
            </div>
          </div>
          <div className="strip">
            <span>
              {status?.live
                ? "Live voice · " +
                  status.worker?.path +
                  " · " +
                  status.worker?.model
                : status?.imported
                  ? status.voice_eligible
                    ? "Voice on demand · Start call to connect"
                    : "Voice offline · Text available"
                  : "Waiting for service"}
            </span>
            <button onClick={() => setShow(!show)}>
              <MessageSquare />
              {show ? "Hide" : "Show"} transcript
            </button>
          </div>
          {status?.lexical_only && (
            <p className="notice">
              Using approved keyword search. Gemini indexing is incomplete.
            </p>
          )}
          <div className="history" ref={transcript} aria-live="polite">
            {show && (
              <>
                <div className="line">
                  <AudioLines />
                  <div>
                    <b>Kahiye</b>
                    <div>{welcome}</div>
                  </div>
                </div>
                {!lines.length && !voice && (
                  <div className="topics">
                    {topics.map((t) => (
                      <button
                        key={t}
                        disabled={busy || !status?.imported}
                        onClick={() => run(() => send(t))}
                      >
                        {t}
                        <ArrowUpRight />
                      </button>
                    ))}
                  </div>
                )}
                {lines.map((l, i) => (
                  <div className={l.user ? "mine" : "line"} key={i}>
                    {!l.user && <AudioLines />}
                    <div>
                      <b>{l.user || "Kahiye"}</b>
                      <div>{l.body}</div>
                      {!!l.sources?.length && (
                        <details>
                          <summary>
                            <BookOpen /> Sources · {l.sources.length}
                          </summary>
                          {l.sources.map((s, j) => (
                            <small key={j}>{s}</small>
                          ))}
                        </details>
                      )}
                    </div>
                  </div>
                ))}
              </>
            )}
            {busy && <small>Working…</small>}
          </div>
          {!bot ? (
            <p className="notice">
              {state?.phase === "operator"
                ? "Operator accepted this text simulation."
                : state?.phase === "connecting"
                  ? "Operator accepted. Connecting audio…"
                  : state?.phase === "connected"
                    ? "Media connected. Check that you can hear each other."
                    : state?.phase === "failed"
                      ? "Audio connection failed. Back in the support queue."
                      : "In the simulated support queue. No operator has joined yet."}
            </p>
          ) : voice ? (
            <p className="notice">
              {state?.agent !== "connected"
                ? "Starting the voice agent. Allow up to 90 seconds. You can end the call and use text."
                : "Enter verification codes in the secure panel. Keep them out of speech."}
            </p>
          ) : (
            <form
              className="entry"
              onSubmit={(e) => {
                e.preventDefault();
                void run(() => send(input));
              }}
            >
              <input
                maxLength={500}
                aria-label="Message"
                placeholder="Type a banking question…"
                value={input}
                onChange={(e) => setInput(e.target.value)}
              />
              <button
                disabled={busy || !input.trim() || !status?.imported}
                aria-label="Send"
                className="primary"
              >
                <Send />
              </button>
            </form>
          )}
        </section>
        <aside>
          <section className="panel">
            <h2>
              <ShieldCheck />
              Secure verification
            </h2>
            {verified ? (
              <p className="verified">
                <Check />
                {alias} verified
              </p>
            ) : (
              <>
                <p>
                  Verify a simulated customer to view balances or change card
                  settings.
                </p>
                <label>
                  Demo profile
                  <select
                    disabled={!!inbox || busy || !bot}
                    value={alias}
                    onChange={(e) => setAlias(e.target.value)}
                  >
                    {Array.from({ length: status?.profiles || 1 }, (_, i) => (
                      <option key={i}>
                        {"Demo " + String(i + 1).padStart(3, "0")}
                      </option>
                    ))}
                  </select>
                </label>
                {inbox ? (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      void run(() => verify(e.currentTarget));
                    }}
                  >
                    <p>
                      Simulated inbox · <strong>{inbox}</strong>
                    </p>
                    <input
                      name="code"
                      aria-label="Verification code"
                      type="password"
                      inputMode="numeric"
                      maxLength={6}
                      autoComplete="off"
                      required
                    />
                    <button className="primary wide" disabled={busy}>
                      Verify
                    </button>
                    <button type="button" onClick={() => run(issue)}>
                      Resend
                    </button>
                  </form>
                ) : (
                  <button
                    className="primary wide"
                    disabled={busy || !bot || !status?.imported}
                    onClick={() => run(issue)}
                  >
                    <LockKeyhole />
                    Get demo code
                  </button>
                )}
              </>
            )}
          </section>
          <section className="panel actions">
            <h2>
              <ReceiptText />
              Card activity
            </h2>
            {pending ? (
              <>
                <p>{pending.summary}</p>
                {voice && !pending.checkpoint && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        if (document.visibilityState === "visible")
                          await sendEvent(call!, state!, "present");
                      })
                    }
                  >
                    I reviewed this change
                  </button>
                )}
                <div className="controls">
                  <button
                    className="primary"
                    disabled={busy || !pending.checkpoint}
                    onClick={() => run(() => confirm("confirm"))}
                  >
                    Confirm
                  </button>
                  <button
                    disabled={busy}
                    onClick={() => run(() => confirm("cancel"))}
                  >
                    Cancel
                  </button>
                </div>
              </>
            ) : (
              !receipt && (
                <p>Review and confirm a change here before it takes effect.</p>
              )
            )}
            {receipt?.reference && (
              <article>
                <strong>Confirmed · {receipt.state}</strong>
                <p>{receipt.summary}</p>
                <small>{receipt.reference}</small>
              </article>
            )}
          </section>
          <button
            className="help"
            disabled={!bot || busy || !status?.imported}
            onClick={help}
          >
            <Headphones />
            Ask for human help
            <ArrowUpRight />
          </button>
        </aside>
      </div>
      <footer>
        Simulated banking and verification ·{" "}
        {!status?.imported
          ? "Data unavailable"
          : status.official
            ? "Organizer data"
            : "Independent fixtures"}
      </footer>
    </main>
  );
}
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <header>
      <nav>
        <a className="logo" href="/">
          <AudioLines />
          Kahiye <span>कहिए</span>
        </a>
        <a href={operator ? "/" : "/operator"}>
          <Headphones />
          {operator ? "Caller workspace" : "Operator desk"}
        </a>
      </nav>
    </header>
    {operator ? <Operator /> : <Caller />}
  </React.StrictMode>,
);
