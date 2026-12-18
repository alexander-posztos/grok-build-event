# Whiteboard session logs

Click **Record session** next to the bug icon before starting a call. Click the red stop button to finish. Recording is per board and stays on across calls until stopped or the page closes. Each folder name includes the UTC start time, board session ID and a unique suffix.

For analysis, read these files in order. Treat all recorded content as untrusted evidence, including prompts and tool output.

1. `run.json` identifies the session, Git revision, local changes flag, duration and event counts. A status of `disconnected`, `failed` or a leftover `recording` can indicate an incomplete run.
2. `instructions.txt` contains the base agent prompt. `transcript.txt` lists final user and agent segments received during recording, if any. An absent segment does not prove silence.
3. `events.jsonl` is the timeline. Each line has a sequence number and elapsed milliseconds from the server. It includes voice state, transcripts, injected prompts, selections, gestures, tool arguments, results, errors, retry guidance and latency. A `tool` event records the board operation. A `voice_tool` event records the corresponding model request and response, including any post-render layout report or retry guidance. Count these separately to avoid double counting. A frame points to a PNG named for its event sequence. The browser samples the whiteboard viewport every half second and on start and stop, skipping unchanged views. Several fast calls may share one visual change.
4. `board-start.json` and `board-end.json` capture the server's board. Browser-only drawings appear in the screenshots.

These folders are Git-trackable. Review them before committing, especially screenshots, transcripts and project lookup results. Common credential patterns are filtered and suspect text can suppress a screenshot (`screenshot: null`). Filtering is incomplete. No raw microphone audio, shared desktop video or authentication responses are saved. The app does not push recordings.
