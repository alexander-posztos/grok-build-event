# Whiteboard Eval & Hill-Climbing Harness

End-to-end benchmark runner and visual trace analyzer for the voice-plus-whiteboard app. Every run executes through the real `SYSTEM_INSTRUCTIONS`, `ToolFeedback`, `AuditedToolRunner`, `VerifyLoop`, SQLite store, and live Excalidraw browser renderer (`checkLayout()` + canvas screenshots) on an isolated ephemeral server and SQLite database.

## Quick start

```bash
# 1. Build frontend/dist if you changed frontend/src
(cd frontend && npm run build)

# 2. Run the full baseline benchmark (7 live LLM cases + 3 deterministic cases + live Excalidraw renders)
uv run python -m evals.cli run --label baseline

# 3. Make one change (prompt, tool schema, layout router, or --instructions-file candidate.txt) and re-run
uv run python -m evals.cli run --label prompt-v2 --instructions-file path/to/prompt.txt

# 4. Generate a before/after hill-climbing comparison report with keep/revert verdict and screenshot diffs
uv run python -m evals.cli compare <baseline-run-id> <candidate-run-id>

# 5. Inspect historical live Percept-1 sessions from whiteboard.sqlite3 and logs/ in the same viewer
uv run python -m evals.cli import-logs --db whiteboard.sqlite3
```

## Useful flags

- `--deterministic-only` runs only the 3 deterministic cases (guardrails, Excalidraw layout stress, gesture classifier) without LLM calls.
- `--cases architecture_three_tier,ci_pipeline_frame` runs a subset of cases.
- `--model gpt-5.3-codex-spark` switches the `pi_ai` model (`gpt-6-luna` is the default).
- `--no-browser` skips headless Excalidraw rendering for fast backend-only iteration.
- `uv run python -m evals.cli list` prints a compact table of all saved runs under `evals/runs/`.
- `uv run python -m evals.cli cases` lists all 10 benchmark cases.

## Hill-climbing loop

1. Run a baseline and inspect `evals/runs/<run-id>/report.html` (check the failure-mode funnel, flame graph, and failing trajectories).
2. Change one variable at a time (a prompt line, a tool docstring/schema, or layout/routing logic).
3. Re-run with a new `--label` and run `compare`.
4. Keep the change only when the composite score improves (or holds steady while cutting tool errors, latency, or prompt/schema token footprint) with zero new regressions.
