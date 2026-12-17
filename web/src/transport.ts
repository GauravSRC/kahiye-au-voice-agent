import { useEffect } from "react";
import { Room, RoomEvent, Track, ConnectionState } from "livekit-client";
export const base =
  import.meta.env.VITE_API_BASE_URL ||
  (["localhost", "127.0.0.1"].includes(location.hostname)
    ? "http://127.0.0.1:8000"
    : "");
export type Media = { url: string; token: string };
export type Proposal = {
  id: string;
  summary: string;
  expires: number;
  checkpoint?: string;
};
export type Receipt = { reference: string; summary: string; state: string };
export type Reply = {
  degraded?: string;
  speech: string[];
  language: string;
  route: string;
  version: number;
  citations: string[];
  proposal?: Proposal;
  result?: Receipt;
};
export type State = {
  agent?: "starting" | "assigned" | "connected";
  attempt?: string;
  phase: string;
  language: string;
  version: number;
  verified: boolean;
  proposal?: Proposal;
  result?: Receipt;
  last?: Reply;
  error?: string;
  generation: string;
};
export type Call = { interaction: string; token: string; media?: Media };
export class SessionEnded extends Error {}
export async function request<T>(
  path: string,
  token?: string,
  body?: unknown,
): Promise<T> {
  if (!base) throw new Error("The hosted banking API is not connected yet.");
  const r = await fetch(base + path, {
    method: body ? "POST" : "GET",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: "Bearer " + token } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(path === "/ready" ? 95000 : 18000),
  });
  if (!r.ok) {
    const detail =
      (await r.json().catch(() => ({}))).detail ||
      "Service unavailable. Try again shortly.";
    if (r.status === 410) throw new SessionEnded(detail);
    throw new Error(detail);
  }
  return r.json();
}
export const message = (err: unknown) =>
  err instanceof Error &&
  (err.name === "NotAllowedError" || err.name === "PermissionDeniedError")
    ? "Allow microphone access in your browser, then reconnect."
    : err instanceof Error
      ? err.message
      : "Please reconnect.";
const playback = new WeakMap<Room, Map<string, HTMLMediaElement>>();

export async function resumeSound(room: Room) {
  await room.startAudio();
  await Promise.all(
    Array.from(playback.get(room)?.values() || []).map((el) => el.play()),
  );
}

export function useMediaReports(
  room: Room | undefined,
  id: string | undefined,
  token: string | undefined,
  attempt: string | undefined,
  operator = false,
) {
  useEffect(() => {
    if (!room || !id || !token || !attempt) return;
    let closed = false,
      pending = false;
    async function report() {
      if (closed || pending || !room) return;
      const element = playback
        .get(room)
        ?.get(operator ? "caller" : "operator-" + attempt);
      const ready =
        room.state === ConnectionState.Connected &&
        room.localParticipant.isMicrophoneEnabled &&
        room.canPlaybackAudio &&
        element &&
        !element.paused &&
        !element.muted &&
        element.readyState >= 2;
      pending = true;
      try {
        const status =
          room.state === ConnectionState.Disconnected
            ? "failed"
            : ready
              ? "ready"
              : "waiting";
        const result = await request<{ phase: string }>("/media/" + id, token, {
          attempt,
          status,
        });
        if (result.phase === "failed" && operator) void room.disconnect();
      } catch {
        // Both parties must continue reporting. The server expires stale connections.
      } finally {
        pending = false;
      }
    }
    void report();
    const timer = setInterval(report, 3000);
    room.on(RoomEvent.ConnectionStateChanged, report);
    return () => {
      closed = true;
      clearInterval(timer);
      room.off(RoomEvent.ConnectionStateChanged, report);
    };
  }, [room, id, token, attempt, operator]);
}

export async function connect(
  media: Media,
  alert: (s: string) => void,
  onAudio?: (track: MediaStreamTrack, local: boolean) => void,
  invalidate?: () => void,
) {
  const room = new Room();
  let joined = false;
  const elements = new Map<string, HTMLMediaElement>();
  playback.set(room, elements);
  room.on(RoomEvent.TrackSubscribed, (track, _, participant) => {
    if (track.kind !== Track.Kind.Audio) return;
    const el = track.attach();
    document.body.appendChild(el);
    elements.set(participant.identity, el);
    onAudio?.(track.mediaStreamTrack, false);
    el.play().catch(() => alert("Playback paused. Select Enable sound."));
  });
  room.on(RoomEvent.TrackUnsubscribed, (track, _, participant) => {
    elements.delete(participant.identity);
    track.detach().forEach((el) => el.remove());
  });
  room.on(RoomEvent.LocalTrackPublished, (p) => {
    if (p.track) onAudio?.(p.track.mediaStreamTrack, true);
  });
  room.on(RoomEvent.Disconnected, () => {
    elements.forEach((el) => el.remove());
    elements.clear();
    if (!joined) return;
    invalidate?.();
    alert("Media disconnected. Rejoin or start a new call.");
  });
  room.on(RoomEvent.Reconnecting, () => {
    invalidate?.();
    alert("Reconnecting…");
  });
  room.on(RoomEvent.Reconnected, () => alert(""));
  try {
    await room.connect(media.url, media.token);
    let timer: number | undefined;
    const mic = await Promise.race([
      room.localParticipant.setMicrophoneEnabled(true),
      new Promise<never>((_, reject) => {
        timer = window.setTimeout(
          () =>
            reject(
              new Error(
                "Microphone permission timed out. Allow access and retry.",
              ),
            ),
          25000,
        );
      }),
    ]).finally(() => clearTimeout(timer));
    if (!mic) throw new Error("Microphone did not connect.");
    await resumeSound(room).catch(() =>
      alert("Playback paused. Select Enable sound."),
    );
    joined = true;
    return room;
  } catch (error) {
    await room.disconnect();
    throw error;
  }
}

export function audioTiming(record: (key: string, ms: number) => void) {
  const context = new AudioContext();
  let lastLocal = 0,
    lastRemote = 0,
    waiting = false,
    interrupted = 0;
  const interval: number[] = [];
  function attach(track: MediaStreamTrack, local: boolean) {
    const input = context.createMediaStreamSource(new MediaStream([track]));
    const analyser = context.createAnalyser();
    analyser.fftSize = 1024;
    input.connect(analyser);
    const buffer = new Float32Array(1024);
    interval.push(
      window.setInterval(() => {
        analyser.getFloatTimeDomainData(buffer);
        const voiced = buffer.some((n) => Math.abs(n) > 0.045);
        const now = performance.now();
        if (local && voiced) {
          if (now - lastRemote < 90 && !interrupted && now - lastLocal > 300)
            interrupted = now;
          lastLocal = now;
          waiting = true;
        } else if (!local && voiced) {
          if (waiting && now - lastLocal > 180 && !interrupted) {
            record("client_ms", now - lastLocal);
            waiting = false;
          }
          lastRemote = now;
        } else if (!local && interrupted && now - lastRemote > 130) {
          record("stop_ms", Math.max(0, lastRemote - interrupted));
          interrupted = 0;
        }
      }, 25),
    );
  }
  return {
    attach,
    close() {
      interval.forEach(clearInterval);
      void context.close();
    },
  };
}
