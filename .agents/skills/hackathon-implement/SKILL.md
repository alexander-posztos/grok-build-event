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

Before the first code change, drive your app URL headlessly at 1440x900 and save a screenshot that shows the problem to `/Users/alex/projects/grok-build-event/scratchpad/issue-N/before.png`.

## 4. Implement

Meet every criterion from step 1 with the smallest change. Put focused tests next to it. In files another thread is also changing, keep your edit small and local so both rebase cleanly.

## 5. Verify

```bash
uv run pytest tests
(cd frontend && node --test tests/*.test.mjs && npm run build)
```

Then walk each criterion from step 1 in the headless browser on your app URL, through the real backend, and look at every screenshot you take. Save the same view as step 3 to `scratchpad/issue-N/after.png`. Done when each criterion is ticked from something you observed, or named as not exercisable (for example anything that needs a live call) with the reason. Go back to step 4 on any failure.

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

## Gotchas

- The Vite proxy reads `BACKEND_PORT`. A frontend started by hand without it talks to the demo backend on 8000.
- A fresh worktree has no `.env.local*`, `.venv` or `node_modules`. `serve.sh` handles all three.
- The board lives in `whiteboard.sqlite3` at the root of each checkout, so your worktree starts with its own empty board.
- Work lands by push, so there are no PRs. Closing your own issue is the only write you make on GitHub.
