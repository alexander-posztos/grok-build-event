import test from "node:test";
import assert from "node:assert/strict";
import { LiveKitCall, screenShareFailureMessage } from "../src/livekitCall.ts";

test("screenShareFailureMessage treats plain cancels and expired auto-prompt gestures silently", () => {
  assert.equal(
    screenShareFailureMessage(new DOMException("Permission denied", "NotAllowedError"), false),
    null,
  );
  assert.equal(
    screenShareFailureMessage(
      new DOMException("The request is not allowed by the user agent or the platform in the current context.", "NotAllowedError"),
      true,
    ),
    null,
  );
  assert.equal(
    screenShareFailureMessage(
      new DOMException("getDisplayMedia requires transient activation from a user gesture.", "InvalidStateError"),
      true,
    ),
    null,
  );
});

test("screenShareFailureMessage returns a short reason for permission blocks and capture errors", () => {
  assert.equal(
    screenShareFailureMessage(new DOMException("Permission denied by system", "NotAllowedError"), false),
    "Screen share blocked by system permission.",
  );
  assert.equal(
    screenShareFailureMessage(new DOMException("Disallowed by permissions policy", "NotAllowedError"), false),
    "Screen share blocked by browser policy.",
  );
  assert.equal(
    screenShareFailureMessage(new DOMException("Starting videoinput failed", "AbortError"), false),
    "Could not capture screen. Check system permissions.",
  );
  assert.equal(
    screenShareFailureMessage(new DOMException("Hardware error", "NotReadableError"), false),
    "Could not capture screen. Check system permissions.",
  );
  assert.equal(
    screenShareFailureMessage(new DOMException("No source", "NotFoundError"), false),
    "No screen available to share.",
  );
  assert.equal(
    screenShareFailureMessage(
      new DOMException("getDisplayMedia requires transient activation from a user gesture.", "InvalidStateError"),
      false,
    ),
    "Screen share failed.",
  );
  const unsupported = new Error("getDisplayMedia not supported");
  unsupported.name = "DeviceUnsupportedError";
  assert.equal(
    screenShareFailureMessage(unsupported, false),
    "Screen sharing is not supported in this browser.",
  );
});

test("toggleScreenShare requests preferCurrentTab and works while paused or after Mute All", async () => {
  const call = new LiveKitCall();
  const calls = [];
  const local = {
    isMicrophoneEnabled: true,
    async setMicrophoneEnabled(on) { this.isMicrophoneEnabled = on; },
    async setScreenShareEnabled(enabled, opts) { calls.push({ enabled, opts }); },
  };
  call.room = { localParticipant: local };

  await call.setPaused(true);
  await call.toggleScreenShare(true);
  await call.setPaused(false);
  await call.toggleScreenShare(false);

  assert.deepEqual(calls, [
    { enabled: true, opts: { audio: false, preferCurrentTab: true } },
    { enabled: false, opts: { audio: false, preferCurrentTab: true } },
  ]);
});
