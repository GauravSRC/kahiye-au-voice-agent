import { Room, RoomEvent, Track } from "livekit-client";
export const base =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";
export type Media = { url: string; token: string };
export type Proposal = {
  id: string;
  summary: string;
  expires: number;
  checkpoint?: string;
};
export type Receipt = { reference: string; summary: string; state: string };
export type Reply = {
  speech: string[];
  language: string;
  route: string;
  version: number;
  citations: string[];
  proposal?: Proposal;
  result?: Receipt;
};
export type State = {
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
export async function request<T>(
  path: string,
  token?: string,
  body?: unknown,
): Promise<T> {
  const r = await fetch(base + path, {
    method: body ? "POST" : "GET",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: "Bearer " + token } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(18000),
  });
  if (!r.ok) throw new Error((await r.json()).detail || "Service unavailable");
  return r.json();
}
export const message = (err: unknown) =>
  err instanceof DOMException && err.name === "NotAllowedError"
    ? "Allow microphone access in your browser, then reconnect."
    : err instanceof Error
      ? err.message
      : "Please reconnect.";
export async function connect(
  media: Media,
  alert: (s: string) => void,
  onAudio?: (track: MediaStreamTrack, local: boolean) => void,
  operatorAudio?: (active: boolean) => void,
) {
  const room = new Room();
  const elements = new Set<HTMLMediaElement>();
  room.on(RoomEvent.TrackSubscribed, (track, _, participant) => {
    if (track.kind !== Track.Kind.Audio) return;
    if (participant.identity.startsWith("operator-")) operatorAudio?.(true);
    const el = track.attach();
    document.body.appendChild(el);
    elements.add(el);
    onAudio?.(track.mediaStreamTrack, false);
    el.play().catch(() => alert("Playback paused. Select Enable sound."));
  });
  room.on(RoomEvent.TrackUnsubscribed, (track, _, participant) => {
    if (participant.identity.startsWith("operator-")) operatorAudio?.(false);
    track.detach().forEach((el) => {
      el.remove();
      elements.delete(el);
    });
  });
  room.on(RoomEvent.LocalTrackPublished, (p) => {
    if (p.track) onAudio?.(p.track.mediaStreamTrack, true);
  });
  room.on(RoomEvent.Disconnected, () => {
    elements.forEach((el) => el.remove());
    alert("Disconnected. End this session and reconnect.");
  });
  room.on(RoomEvent.Reconnecting, () => alert("Reconnecting…"));
  room.on(RoomEvent.Reconnected, () => alert(""));
  try {
    await room.connect(media.url, media.token);
    await room.localParticipant.setMicrophoneEnabled(true);
    await room
      .startAudio()
      .catch(() => alert("Playback paused. Select Enable sound."));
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
