import { Room, RoomEvent, Track } from "livekit-client";

export type ScreenShareSurface = "monitor" | "window" | "browser" | "unknown";

// Returns a short banner reason when screen sharing fails for a cause other than
// a plain user cancel (or an expired user gesture on the automatic start-of-call prompt).
export function screenShareFailureMessage(err: unknown, autoPrompt = false): string | null {
  const name = err instanceof Error ? err.name : "";
  const message = err instanceof Error ? err.message : String(err ?? "");

  if (autoPrompt && (name === "InvalidStateError" || /gesture|activation/i.test(message))) {
    return null;
  }
  if (name === "NotAllowedError") {
    if (/system/i.test(message)) return "Screen share blocked by system permission.";
    if (/policy/i.test(message)) return "Screen share blocked by browser policy.";
    return null;
  }
  if (name === "NotFoundError") {
    return "No screen available to share.";
  }
  if (name === "NotReadableError" || name === "AbortError") {
    return "Could not capture screen. Check system permissions.";
  }
  if (name === "DeviceUnsupportedError" || /not supported/i.test(message)) {
    return "Screen sharing is not supported in this browser.";
  }
  return "Screen share failed.";
}

export interface CallCallbacks {
  onStatusChange: (status: "idle" | "connecting" | "connected" | "error", error?: string) => void;
  onScreenShareChange: (surface: ScreenShareSurface | null) => void;
  onTranscript: (speaker: "agent" | "user", text: string, segmentId: string) => void;
  onMicChange: (enabled: boolean) => void;
}

export function forwardTranscripts(
  segments: { id: string; text: string; final: boolean }[],
  identity: string | undefined, local: string, receive: CallCallbacks["onTranscript"],
) {
  if (!identity) return;
  const speaker = identity === local ? "user" : identity.startsWith("percept-1-") ? "agent" : null;
  if (!speaker) return;
  for (const segment of segments) {
    if (segment.final && segment.text.trim()) receive(speaker, segment.text, segment.id);
  }
}

// LiveKit publishes and unpublishes tracks even when sharing stops via browser controls.
export class LiveKitCall {
  private room: Room | null = null;
  private audioElements: HTMLAudioElement[] = [];
  private paused = false;
  private micBeforePause = true;

  async connect(url: string, token: string, cb: CallCallbacks) {
    cb.onStatusChange("connecting");
    const room = new Room({ adaptiveStream: true, dynacast: true });
    this.room = room;

    room.on(RoomEvent.TranscriptionReceived, (segments, participant) => {
      if (this.room !== room) return;
      forwardTranscripts(segments, participant?.identity, room.localParticipant.identity, cb.onTranscript);
    });

    room.on(RoomEvent.TrackSubscribed, (track) => {
      if (track.kind === Track.Kind.Audio) {
        const el = track.attach() as HTMLAudioElement;
        el.autoplay = true;
        el.muted = this.paused;
        document.body.appendChild(el);
        this.audioElements.push(el);
      }
    });

    room.on(RoomEvent.LocalTrackPublished, (pub) => {
      if (pub.source !== Track.Source.ScreenShare) return;
      const surface = pub.track?.mediaStreamTrack.getSettings().displaySurface;
      cb.onScreenShareChange(
        surface === "monitor" || surface === "window" || surface === "browser" ? surface : "unknown",
      );
    });

    room.on(RoomEvent.LocalTrackUnpublished, (pub) => {
      if (pub.source === Track.Source.ScreenShare) {
        cb.onScreenShareChange(null);
      }
    });

    room.on(RoomEvent.Disconnected, () => {
      for (const el of this.audioElements) {
        el.remove();
      }
      this.audioElements = [];
      if (this.room === room) {
        this.room = null;
      }
      cb.onStatusChange("idle");
      cb.onScreenShareChange(null);
      cb.onMicChange(false);
    });

    try {
      await room.connect(url, token);
      await room.localParticipant.setMicrophoneEnabled(true);
      cb.onMicChange(true);
      cb.onStatusChange("connected");
    } catch (err) {
      await this.disconnect();
      const msg = err instanceof Error ? err.message : String(err);
      cb.onStatusChange("error", msg);
      throw err;
    }
  }

  async toggleMic(enabled: boolean) {
    if (!this.room) return;
    await this.room.localParticipant.setMicrophoneEnabled(enabled);
  }

  // Mute All. Silences both directions in the browser and returns whether the mic is live
  // afterwards. Resuming restores the mic to what it was before the pause.
  async setPaused(paused: boolean) {
    this.paused = paused;
    for (const el of this.audioElements) el.muted = paused;
    if (!this.room) return false;
    const local = this.room.localParticipant;
    if (paused) this.micBeforePause = local.isMicrophoneEnabled;
    const mic = !paused && this.micBeforePause;
    await local.setMicrophoneEnabled(mic);
    return mic;
  }

  async toggleScreenShare(enabled: boolean) {
    if (!this.room) return;
    await this.room.localParticipant.setScreenShareEnabled(enabled, {
      audio: false,
      preferCurrentTab: true,
    } as any);
  }

  async disconnect() {
    this.paused = false;
    for (const el of this.audioElements) {
      el.remove();
    }
    this.audioElements = [];
    if (this.room) {
      await this.room.disconnect();
      this.room = null;
    }
  }
}
