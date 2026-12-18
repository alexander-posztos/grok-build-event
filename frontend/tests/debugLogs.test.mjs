import test from "node:test";
import assert from "node:assert/strict";
import { displayDetail, filterEvents, mergeTools } from "../src/logEvents.ts";

test("repeated snapshots keep each call's live result and interleaved session events", () => {
  const first = { id: 1, tool_name: "add_item", created_at: 20, args: { title: "Plan" }, is_error: false };
  const failed = { ...first, id: 2, created_at: 22, is_error: true, result_summary: "Invalid status" };
  const result = { item: { id: "n1" } };
  const session = { id: "connected", kind: "session", time: 21, message: "Connected", error: false };
  const live = mergeTools([session], [{ ...first, result }]);
  const events = mergeTools(mergeTools(live, [failed, first]), [first]);
  assert.deepEqual(events.map(e => e.kind), ["tool", "session", "tool"]);
  assert.equal(events[0].error, true);
  assert.equal(events[0].tool.result_summary, "Invalid status");
  assert.deepEqual(events[2].tool.result, result);
});


test("credentials in structured details, errors and transcripts never reach the drawer", () => {
  const args = { title: "Keep me", nested: [{ accessToken: "private", LIVEKIT_API_SECRET: "private",
    "X-API-Key": "private", password: "private", authorization: "private", credentials: ["private"] }] };
  const rendered = displayDetail(args);
  assert.match(rendered, /Keep me/);
  assert.doesNotMatch(rendered, /private/);
  assert.equal(args.nested[0].accessToken, "private");
  for (const text of [
    "Error: Bearer private", "https://foo:private@host", "wss://host?access_token=private",
    "eyJprivate.eyJprivate.signature", 'data: {"password":"private stuff"}', "MAZED_API_KEY=private",
    "my API key is private", "sk-proj-private123456", "ghp_private123456",
  ]) assert.doesNotMatch(displayDetail(text), /private/);
});

test("selected categories combine and errors only narrows them without hiding failed tools", () => {
  const events = [
    { kind: "tool", error: false }, { kind: "agent", error: false },
    { kind: "tool", error: true }, { kind: "session", error: true },
  ];
  assert.deepEqual(filterEvents(events, ["tool"], false), [events[0], events[2]]);
  assert.deepEqual(filterEvents(events, ["agent", "tool"], true), [events[2]]);
  assert.deepEqual(filterEvents(events, [], true), events.slice(2));
  assert.deepEqual(filterEvents(events, [], false), events);
});

test("redacts CLI flags, environment assignments, and credentials separated by whitespace", () => {
  for (const value of [
    "MAZED_API_KEY private", "--api-key private", "my token private", {access_key: "private"},
    "password private", { clientSecret: "private" }, "api key private", "Authorization Basic private",
    "my credential is private", "credentials private", "credentials: private",
  ]) assert.doesNotMatch(displayDetail(value), /private/);
  assert.equal(displayDetail("Voice credentials missing in backend."), "Voice credentials missing in backend.");
});

test("only final transcripts from the local user and Percept reach the recording", async () => {
  const { forwardTranscripts } = await import("../src/livekitCall.ts");
  const received = [];
  const segments = [
    { id: "1", text: "half", final: false },
    { id: "1", text: "complete", final: true },
    { id: "2", text: "  ", final: true },
  ];
  for (const identity of ["user-42", "percept-1-123", "host-42", "user-99", undefined]) {
    forwardTranscripts(segments, identity, "user-42", (...args) => received.push(args));
  }
  assert.deepEqual(received, [["user", "complete", "1"], ["agent", "complete", "1"]]);
});
