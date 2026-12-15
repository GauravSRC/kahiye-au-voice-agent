import { useState, useEffect, useRef } from "react";
import { Headphones, LogIn, PhoneOff } from "lucide-react";
import { type Room, RoomEvent } from "livekit-client";
import {
  base,
  connect,
  request,
  message,
  resumeSound,
  useMediaReports,
  type Media,
} from "./transport";

type Entry = {
  id: string;
  phase: string;
  department: string;
  language: string;
  verified: boolean;
  reason: string;
  voice: boolean;
  actions: { summary: string; state: string; ref: string }[];
};
type Audit = {
  at: string;
  kind: string;
  intent?: string;
  route?: string;
  metrics?: { backend_ms: number };
  reason?: string;
  outcome?: string;
  citations?: string[];
};
export function Operator() {
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [queue, setQueue] = useState<Entry[]>([]);
  const [active, setActive] = useState<Entry>();
  const [events, setEvents] = useState<Audit[]>([]);
  const room = useRef<Room | null>(null);
  const [media, setMedia] = useState<{ room: Room; attempt: string }>();
  const [taking, setTaking] = useState(false);
  useMediaReports(media?.room, active?.id, token, media?.attempt, true);
  async function login(form: HTMLFormElement) {
    const secret = String(new FormData(form).get("secret"));
    form.reset();
    try {
      setToken(
        (await request<{ token: string }>("/login", "", { secret })).token,
      );
      setError("");
    } catch (e) {
      setError(message(e));
    }
  }
  useEffect(() => {
    if (!token) return;
    let mounted = true;
    async function load() {
      try {
        const result = await request<Entry[]>("/queue", token);
        if (mounted) setQueue(result);
        if (
          active?.voice &&
          mounted &&
          !result.some(
            (c) =>
              c.id === active.id &&
              ["connecting", "connected"].includes(c.phase),
          )
        ) {
          setMedia(undefined);
          setActive(undefined);
          setEvents([]);
          await room.current?.disconnect();
          room.current = null;
          return;
        }
        if (active) {
          const log = await request<Audit[]>("/timeline/" + active.id, token);
          if (mounted) setEvents(log);
          if (log.at(-1)?.kind === "ended") void room.current?.disconnect();
        }
      } catch (e) {
        if (mounted) setError(message(e));
      }
    }
    void load();
    const timer = setInterval(load, 2400);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [active, token]);
  async function take(id: string) {
    if (taking || media) return;
    setTaking(true);
    let attempt: string | undefined;
    try {
      const data = await request<{
        media?: Media;
        context: Entry;
        attempt?: string;
      }>("/take/" + id, token, {});
      attempt = data.attempt;
      setError("");
      setEvents([]);
      if (data.media && attempt) {
        const current = attempt;
        room.current = await connect(data.media, setError);
        room.current.once(RoomEvent.Disconnected, () => {
          void request("/media/" + id, token, {
            attempt: current,
            status: "failed",
          }).catch(() => {});
          setMedia(undefined);
          setActive(undefined);
          setEvents([]);
        });
        setMedia({ room: room.current, attempt });
      }
      setActive(data.context);
    } catch (e) {
      if (attempt)
        await request("/media/" + id, token, {
          attempt,
          status: "failed",
        }).catch(() => {});
      setError(message(e));
    } finally {
      setTaking(false);
    }
  }
  const timings = events
    .filter((x) => x.kind === "turn" && x.metrics)
    .map((x) => x.metrics!.backend_ms);
  return (
    <main>
      <h1>Operator desk</h1>
      {error && (
        <div role="alert">
          {error}{" "}
          <button
            onClick={() => {
              if (room.current)
                void resumeSound(room.current)
                  .then(() => setError(""))
                  .catch((e) => setError(message(e)));
            }}
          >
            Enable sound
          </button>
        </div>
      )}
      {!token ? (
        <form
          className="panel login"
          onSubmit={(e) => {
            e.preventDefault();
            void login(e.currentTarget);
          }}
        >
          {!base && (
            <p role="alert">
              Preview only. Operator sign-in requires the hosted API.
            </p>
          )}
          <h2>
            <Headphones />
            Operator sign in
          </h2>
          <label>
            Private access key
            <input
              disabled={!base}
              required
              name="secret"
              type="password"
              autoComplete="off"
            />
          </label>
          <button className="primary" disabled={!base}>
            <LogIn />
            Sign in
          </button>
        </form>
      ) : (
        <div className="grid desk">
          <section className="panel">
            <h2>Call queue · {queue.length}</h2>
            {!queue.length && <p>No calls waiting.</p>}
            {queue.map((c) => (
              <article key={c.id}>
                <strong>
                  {c.department} · {c.language} · {c.voice ? "Voice" : "Text"}
                </strong>
                <p>{c.reason}</p>
                <small>
                  {c.verified ? "Verified" : "Unverified"} · {c.id.slice(0, 8)}
                </small>
                <button
                  className="primary"
                  disabled={
                    taking ||
                    !!media ||
                    ["connecting", "connected"].includes(c.phase)
                  }
                  onClick={() => take(c.id)}
                >
                  {c.phase === "connected"
                    ? "Media connected"
                    : c.phase === "connecting"
                      ? "Connecting…"
                      : c.phase === "operator" || c.phase === "failed"
                        ? "Rejoin"
                        : "Accept"}
                </button>
              </article>
            ))}
          </section>
          <section className="panel">
            <h2>Interaction timeline</h2>
            {active ? (
              <>
                <p>
                  {active.department} ·{" "}
                  {active.voice ? "Voice session" : "Text simulation"} ·{" "}
                  {active.verified ? "Verified at acceptance" : "Unverified"}
                </p>
                {active.actions.map((a) => (
                  <article key={a.ref}>
                    {a.summary} · {a.state}
                    <br />
                    <small>{a.ref}</small>
                  </article>
                ))}
                {active.voice && (
                  <button onClick={() => room.current?.disconnect()}>
                    <PhoneOff />
                    Leave audio
                  </button>
                )}
                <p>
                  {timings.length} turns ·{" "}
                  {timings.length
                    ? Math.round(
                        timings.reduce((s, n) => s + n, 0) / timings.length,
                      ) + " ms mean backend time"
                    : "Waiting for timings"}
                </p>
                {events.map((e, i) => (
                  <div key={i} className="log">
                    <small>{new Date(e.at).toLocaleTimeString()}</small>
                    <b>{e.kind}</b>
                    <span>
                      {[e.intent, e.route, e.outcome, e.reason]
                        .filter(Boolean)
                        .join(" · ")}{" "}
                      {e.citations?.join(" ")}
                    </span>
                  </div>
                ))}
              </>
            ) : (
              <p>Accept a call to review its context and events.</p>
            )}
          </section>
        </div>
      )}
    </main>
  );
}
