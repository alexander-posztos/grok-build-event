# Hackathon Learnings (Grok Build Vienna, 18 Dec 2026)

We built a strong voice-plus-whiteboard product and shipped ~40 GitHub issues in four hours across 52 threads (~495M tokens, 95.7% cache reads). We lost because we kept engineering until three minutes before the deadline and skipped the demo video, clear explanation, and landing page. Judges spend three to five minutes per project, so packaging carries as much weight as the product.

## What worked (keep next time)

- **The `hackathon-implement` loop.** One issue per worktree, free ports via `serve.sh`, shared `drive.mjs` + `seed.json` before/after screenshots, one cross-model review round, and the 4-tile status card kept parallel work fast and clean. Reuse `.agents/skills/hackathon-implement/` as a starting template on future hackathons.
- **Early bottleneck pass.** Pausing mid-afternoon to audit workflow bottlenecks paid off immediately. Splitting the four hot files (`#14`) unlocked parallel merges, writing `drive.mjs` once (`#15`) stopped agents from reinventing browser scripts, and skipping browser render-wait in pytest dropped backend tests to 4 seconds.
- **Fast GCP Cloud Run deployment.** Containerizing the app and deploying to Cloud Run took about 20 minutes and gave us a real HTTPS URL with pinned-commit `/api/health`. Do this again next time.

## What hurt us (fix next time)

- **Running the whole agent fleet on the local laptop.** Parallel worktrees, Vite/FastAPI servers, headless browsers, and test suites saturated Alex's machine and even hit macOS's 256 open-file limit under concurrent sessions. Next time, offload implementation and testing to a remote or cloud machine so the local laptop stays free for steering, live testing, and recording.
- **No feature freeze and no video.** The demo video plan thread got one script at 14:53 and was never revisited while commits kept landing until 17:57. Even after the 50-minute extension, we went back to tweaking features instead of recording.
- **No landing page or crisp story.** We had no landing page explaining the problem and why the product matters in the first 15 seconds.
- **Late meta-tooling and throwaway scope.** Starting a 200-item hill-climbing harness and a continuous QA bot two hours before submission did not pay off in a short sprint, and the hill-climb thread dirtied the live demo checkout before being moved to a worktree. Mermaid diagrams (`#33`) took 185 items to build and were reverted 30 minutes later. The coordinator cron also kept firing idle ticks hours after submission.

## Playbook for the next hackathon

1. **Offload coding and testing to a remote machine.** Keep all parallel worktrees, servers, and test runs on a cloud box so the local machine stays responsive.
2. **Bring 2 to 3 pre-built landing page templates.** Prepare clean, reusable templates ahead of time so an agent can drop in the product story, GIF, video, and live link in minutes.
3. **Write the 90-second demo script in hour 1.** Every GitHub issue must show up on screen in that script. Anything else goes straight to `backlog`.
4. **Record the demo video early.** Capture a working walkthrough as soon as the core loop runs, then polish and trim dead air after freeze instead of scrambling at the deadline.
5. **Enforce a hard feature freeze with 25% of the clock left.** Stop the issue coordinator cron at freeze, allow only demo-blocking fixes, deploy to Cloud Run, verify every link in an incognito browser, and submit 15 minutes early.
6. **Keep worker threads isolated.** Every coding or eval thread runs in its own worktree so the demo checkout never breaks, and skip heavy eval or QA infrastructure in sprints under a day.
