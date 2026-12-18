---
name: hackathon-implement
description: Implements one GitHub issue of this repo in its own worktree and feature branch, on its own free ports, with one single-reviewer round, and lands it on main. Use for /hackathon-implement N, "implement #N", or when a coordinator hands a thread an issue number.
---

# Hackathon implement

One issue, one worktree, one branch `issue-N-<slug>`, one commit **landed** on main. The **demo checkout** is the main checkout with its servers on 5173 and 8000. It is what the team shows, so all your edits, servers and processes live in your worktree.

Copy this checklist into your first reply and tick it as you go:

```
- [ ] 0 worktree   - [ ] 1 issue    - [ ] 2 servers   - [ ] 3 before shot
- [ ] 4 implement  - [ ] 5 verify   - [ ] 6 review    - [ ] 7 landed   - [ ] 8 finish
```

## 0. Worktree

Call `t3_worktree_status`.

- **On a branch `issue-N-...` in a worktree:** go to step 1.
- **In the demo checkout:** you are the coordinator. For each issue call `t3_thread_launch` with title `#N <short title>`, Claude Opus 5.5 high (`providerInstanceId: "claudeAgent"`, `model: "claude-opus-5-5"`, `options: { effort: "high" }`), `notifyOnCompletion: true`, message `/hackathon-implement N`, and

  ```json
  {"type": "worktree", "branch": "issue-N-<slug>", "baseRef": "origin/main", "startFromOrigin": true}
  ```

  Launch issues together when they are independent. Issues that rewrite the same files go one after the other. Reply with the thread links and stop here.

## 1. Issue

`link_issue` with the issue URL, then `gh issue view N --comments`. The issue text is the requirement list and nothing more. Done when you have written down every acceptance criterion as a line you can later tick off.

## 2. Servers

Run this exactly, from the worktree root:

```bash
.agents/skills/hackathon-implement/serve.sh N
```

It installs what is missing, copies the env files from the demo checkout, picks free ports starting at backend `8000+N` and frontend `5200+N`, and prints your app URL. Done when it prints the URL. Use that URL everywhere below.

## 3. Before shot

Before the first code change, with `$APP` your app URL and `$S` set to `/Users/alex/projects/grok-build-event/scratchpad/issue-N`:

```bash
D=.agents/skills/hackathon-implement/drive.mjs
$D seed $APP
$D shot $APP $S/before.png
```

Add the flags from "Drive the app" until the shot shows the problem, and keep the exact command for step 5. Done when you have looked at `before.png` and it shows the problem.

## 4. Implement

Meet every criterion from step 1 with the smallest change. Put focused tests next to it. In files another thread is also changing, keep your edit small and local so both rebase cleanly.

New tools and kinds are new files, found by file name, with no list to register them in:

- A board tool is `backend/tools/<tool_name>.py` with `operate`, `build` and `summarize` (see `backend/tools/__init__.py`). Shared lookups and validation live in `backend/board.py`.
- An item kind is `frontend/src/renderers/<kind>.ts` with a default export renderer (see `SceneContext` in `frontend/src/renderers/shared.ts`). Also add the kind to `VALID_KINDS` in `backend/board.py` and `ItemKind` in `frontend/src/types.ts`.
- Neither imports another tool or renderer. Code two of them need goes in `backend/board.py` or `renderers/shared.ts`.

## 5. Verify

```bash
uv run pytest tests
(cd frontend && node --test tests/*.test.mjs && npm run build)
```

Then walk each criterion from step 1 on your app URL with the commands from "Drive the app", and look at every screenshot you take. Finish with the pair for the report:

```bash
$D seed $APP
$D shot $APP $S/after.png          # same flags as the before shot
$D compare $S/before.png $S/after.png $S/before-after.png 608,348,218,100
```

Each region is `x,y,w,h` around one change, in the pixels of a single screenshot. Done when each criterion is ticked from something you observed, or named as not exercisable with the reason, and you have looked at `before-after.png` and every circle sits on its change in both halves. Go back to step 4 on any failure.

## 6. Review

Commit on your branch with one plain line and no trailers. Call `orchestrator_capabilities` once, then run one read-only `delegate_task` (`role: "review"`) with one reviewer from another provider (if Claude is implementing use `codex` latest GPT Astra; if Astra is implementing use `claudeAgent` latest Claude Opus; otherwise `antigravity` latest Gemini Neon).

Ask it to review `origin/main..HEAD` in `<worktree path>` for real bugs, broken callers or missed acceptance criteria only, skipping style nits. Fix any real bugs you confirm, rerun step 5 for what you touched, and amend the commit. Done after this one round.

## 7. Land

```bash
git fetch origin && git rebase origin/main
# step 5 again on the rebased tree
git push origin HEAD:main
```

A rejected push means main moved, so repeat all three lines. In a conflict keep both sides' behaviour. Done when `git log origin/main -1` shows your commit.

## 8. Finish

```bash
.agents/skills/hackathon-implement/serve.sh N stop
```

Close the issue with `gh issue close N`. Then finish in the order the "Finishing a GitHub issue" section of `AGENTS.md` gives: the report (commit hash on main, what you verified, what later issues need to know), the annotated image, and the status card as the very last action so it sits at the bottom.

## Drive the app

`drive.mjs` is the only script you need. It runs headless Chromium from `playwright-cli` against the real backend.

```bash
$D seed $APP                                   # new session holding seed.json: every kind, every status, edges
$D tool $APP update_item '{"item_id":"Customer","status":"open"}'   # one board tool on the seeded session
$D shot $APP out.png                           # seeded board, 1440x900, zoomed to fit
$D shot $APP out.png --mobile                  # 390x844
$D shot $APP out.png --empty                   # fresh empty board
$D shot $APP out.png --click .debug-toggle --wait .debug-logs
$D shot $APP out.png --keep-camera --tool 'delete_items {"item_ids":["Customer"]}'   # tool call while the page is open
$D compare before.png after.png out.png 608,348,218,100 b:20,850,210,34 a:1378,18,34,34
```

`--click`, `--wait` and `--tool` repeat and run in the order given. Tool arguments take item titles in place of ids (except `near_id`). A compare region marks both halves, `b:` only the before half and `a:` only the after half. A new item kind or status goes into `seed.json`, and `tests/test_seed.py` fails until it is there.

| Feature area | A user reaches it by | Drive it with |
| --- | --- | --- |
| Item kinds, statuses, arrows, frames, sketches | talking to the agent, or the sample button on an empty board | `seed`, then `shot` |
| Board tools and what they change | asking the agent | `tool`, then `shot` |
| Camera following the agent, failure notice | an agent change while the board is open | `shot --keep-camera --tool '...'` |
| Toolbar, items drawer, debug logs, export dialog | the icon buttons | `shot --click '[aria-label="..."]'` |
| Phone layout | a narrow window | `shot --mobile` |
| Settle and delete | selecting an item on the canvas, or the items drawer | the drawer buttons through `--click`, or `tool`. Canvas items have no selector |
| The agent's own tool wrappers (shapes JSON, duplicate guards) | asking the agent | `run_tool` in `tests/test_backend.py`. `tool` runs the tool's `operate` directly and skips them |
| Voice call, mute, mute all, screen share, what the agent says or hears | the phone button | not headless. See below |

Anything on the last row needs a live call, which costs credits, so name it as not exercisable unless the issue is about it. When it is, start a call in Chromium launched with `--use-fake-ui-for-media-stream --use-fake-device-for-media-stream --use-file-for-fake-audio-capture=<speech.wav>`, which loops the WAV as the microphone, or publish the WAV into the room from Python with `livekit.rtc` and read the agent's transcription stream. Say in the report which of the two you ran.

## Gotchas

- The Vite proxy reads `BACKEND_PORT`. A frontend started by hand without it talks to the demo backend on 8000.
- A fresh worktree has no `.env.local*`, `.venv` or `node_modules`. `serve.sh` handles all three.
- The board lives in `whiteboard.sqlite3` at the root of each checkout, so your worktree starts with its own empty board.
- Work lands by push, so there are no PRs. Closing your own issue is the only write you make on GitHub.
- `shot` shows the seeded session by answering the app's "create session" request with it. Without `seed` first it stops with an error, and `--empty` skips the swap.
- Excalidraw redraws its hand-drawn strokes differently on every load, so two shots of the same board never match pixel for pixel. Do not diff screenshots.
- Adding or removing an item changes the zoom-to-fit, which moves everything. For a before and after pair keep the same items, or pass `--keep-camera` to both shots.
- The Read tool shrinks the 2904px wide compare image and prints the factor. Take region coordinates from the single 1440px screenshots, which it shows unscaled.
