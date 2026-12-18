import { Room, RoomEvent, Track } from "livekit-client";

export type ScreenShareSurface = "monitor" | "window" | "browser" | "unknown";

export interface CallCallbacks {
  onStatusChange: (status: "idle" | "connecting" | "connected" | "error", error?: string) => void;
  onScreenShareChange: (surface: ScreenShareSurface | null) => void;
  onAgentMessage: (text: string) => void;
  onMicChange: (enabled: boolean) => void;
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
      if (this.room !== room || !participant?.identity.startsWith("percept-1-")) return;
      for (const segment of segments) {
        if (segment.final && segment.text.trim()) cb.onAgentMessage(segment.text);
      }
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
