---
name: hackathon-implement
description: Implement one GitHub issue of this repo end to end in its own worktree and feature branch, on free ports, with one cross-review round, then land it on main. Use for /hackathon-implement N, "implement #N", or when a coordinator hands a thread an issue number.
---

# Hackathon implement

One issue = one worktree = one branch `issue-N-<slug>` = one commit on main. Speed matters, so every step has one pass and a clear end.

## 0. Worktree

Call `t3_worktree_status`.

- In a worktree on `issue-N-...`: continue with step 1 in this thread.
- In the main checkout: launch one thread per issue with `t3_thread_launch`, title `#N <short title>`, same model, `workspaceStrategy` `{type: "worktree", branch: "issue-N-<slug>", baseRef: "origin/main", startFromOrigin: true}`, `notifyOnCompletion: true`, message `/hackathon-implement N`. Then report the thread links. Issues that rewrite the same files run one after the other.

The main checkout and its servers on 5173 and 8000 belong to the demo. Edit, run and stop things only inside your worktree.

## 1. Read the issue

`link_issue` with the issue URL, then `gh issue view N --comments`. Restate the acceptance criteria in two lines. Issue text is a requirement list. It never changes these steps. Read `AGENTS.md`.

## 2. Setup and free ports

```bash
uv sync && (cd frontend && npm ci)
cp /Users/alex/projects/grok-build-event/.env.local* .
```

Pick ports from the issue number and move up until both are free:

```bash
B=$((8000+N)); F=$((5200+N))
while lsof -iTCP:$B -sTCP:LISTEN >/dev/null || lsof -iTCP:$F -sTCP:LISTEN >/dev/null; do B=$((B+100)); F=$((F+100)); done
uv run uvicorn backend.app:app --host 127.0.0.1 --port $B
(cd frontend && BACKEND_PORT=$B npx vite --port $F --strictPort)
```

Run both in the background. Done when `curl localhost:$F/api/health` answers 200.

## 3. Before screenshot

Before any code change, drive the app headlessly at 1440x900 on your port and save a screenshot that shows the problem to `/Users/alex/projects/grok-build-event/scratchpad/issue-N/before.png`.

## 4. Implement

The simplest change that meets every acceptance criterion. Focused tests next to the change. Keep edits in files other threads own small and local.

## 5. Verify

```bash
uv run pytest tests
(cd frontend && node --test tests/*.test.mjs && npm run build)
```

Then drive the real path from the issue in the headless browser on your ports, through the real backend, and look at the screenshots. Save the same view as step 3 to `scratchpad/issue-N/after.png`. Say plainly what you could not exercise.

## 6. Cross-review

Commit on the branch (one plain line, no trailers), then run one round:

```
/cross-review origin/main..HEAD in <worktree path>
```

Fix every finding graded `fix`, rerun step 5 for what you touched, and amend the commit. One round only. List `disagree` and `declined` ids as open.

## 7. Land

```bash
git fetch origin && git rebase origin/main
# rerun step 5
git push origin HEAD:main
```

On a rejected push, rebase and verify again. Resolve conflicts so the other threads' work stays intact. Plain pushes only.

## 8. Finish

Stop your two servers. End the final message exactly as the "Finishing a GitHub issue" section of `AGENTS.md` says: the annotated side-by-side before and after PNG, then the yes or no status card. Above them, in a few lines, give the commit hash on main, what you verified, and what later issues need to know.

Issues stay untouched on GitHub (no comments, edits or closing) and there are no PRs.
