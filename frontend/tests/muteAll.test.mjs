import test from "node:test";
import assert from "node:assert/strict";
import { LiveKitCall } from "../src/livekitCall.ts";

test("mute all silences mic and agent audio, and resuming restores the earlier mic state", async () => {
  const call = new LiveKitCall();
  const local = {
    isMicrophoneEnabled: true,
    async setMicrophoneEnabled(on) { this.isMicrophoneEnabled = on; },
  };
  const speaker = { muted: false };
  call.room = { localParticipant: local };
  call.audioElements = [speaker];

  assert.equal(await call.setPaused(true), false);
  assert.deepEqual([local.isMicrophoneEnabled, speaker.muted], [false, true]);
  assert.equal(await call.setPaused(false), true);
  assert.deepEqual([local.isMicrophoneEnabled, speaker.muted], [true, false]);

  // A mic the user had already muted stays muted after resuming.
  local.isMicrophoneEnabled = false;
  await call.setPaused(true);
  assert.equal(await call.setPaused(false), false);
  assert.equal(local.isMicrophoneEnabled, false);
});
