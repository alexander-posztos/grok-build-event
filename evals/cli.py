"""CLI entry point for running whiteboard evals, generating visual reports, and comparing runs."""

import argparse
import asyncio
import json
from pathlib import Path

from evals.cases import CASES
from evals.harness import DEFAULT_MODEL, ROOT, run_suite
from evals.import_traces import import_recording_dir, import_sqlite_logs
from evals.report import render_compare_report, render_run_report

RUNS_DIR = ROOT / "evals" / "runs"


def _load_run(ref):
    p = Path(ref)
    if p.is_dir():
        run_file = p / "run.json"
        run_dir = p
    elif p.is_file():
        run_file = p
        run_dir = p.parent
    else:
        cand = RUNS_DIR / ref
        run_file = cand / "run.json"
        run_dir = cand
    if not run_file.exists():
        raise FileNotFoundError(f"Run not found: {ref}")
    return run_dir, json.loads(run_file.read_text(encoding="utf-8"))


def _list_saved_runs():
    if not RUNS_DIR.is_dir():
        return []
    runs = []
    for child in sorted(RUNS_DIR.iterdir()):
        f = child / "run.json"
        if child.is_dir() and f.exists():
            try:
                runs.append((child, json.loads(f.read_text(encoding="utf-8"))))
            except ValueError:
                pass
    return runs


def cmd_run(args):
    instructions_override = None
    if args.instructions_file:
        instructions_override = Path(args.instructions_file).read_text(encoding="utf-8")

    case_ids = [c.strip() for c in args.cases.split(",") if c.strip()] if args.cases else None
    run_dir, payload = asyncio.run(
        run_suite(
            label=args.label,
            model_id=args.model,
            case_ids=case_ids,
            deterministic_only=args.deterministic_only,
            use_browser=not args.no_browser,
            instructions_override=instructions_override,
            on_progress=print,
        )
    )
    history = [r for _, r in _list_saved_runs() if r.get("model") != "historical-live-percept-1"]
    html_out = render_run_report(payload, run_dir=run_dir, history_runs=history)
    report_path = run_dir / "report.html"
    report_path.write_text(html_out, encoding="utf-8")

    s = payload["summary"]
    print()
    print(f"Run ID:      {payload['run_id']}")
    print(f"Score:       {s['score']}/100 ({s['cases_passed']}/{s['cases_total']} passed)")
    print(f"Tool Errors: {s['tool_errors']}/{s['tool_calls']} ({s['tool_error_rate']}%)")
    print(f"Layout:      {s['layout_clean']}/{s['layout_checked']} clean ({s['layout_clean_rate']}%)")
    print(f"Latency p50: llm={s['latency_ms']['llm_p50']:.0f}ms tool={s['latency_ms']['tool_p50']:.1f}ms render={s['latency_ms']['render_p50']:.0f}ms")
    print(f"Footprint:   ~{s['footprint']['total_est_tokens']} est. tokens ({s['footprint']['tool_count']} tools)")
    print(f"JSON trace:  {run_dir / 'run.json'}")
    print(f"HTML report: {report_path}")


def cmd_compare(args):
    dir_a, run_a = _load_run(args.run_a)
    dir_b, run_b = _load_run(args.run_b)
    history = [r for _, r in _list_saved_runs() if r.get("model") != "historical-live-percept-1"]
    html_out = render_compare_report(run_a, dir_a, run_b, dir_b, history_runs=history)
    out_path = Path(args.out) if args.out else (RUNS_DIR / f"compare-{run_a['run_id']}-vs-{run_b['run_id']}.html")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_out, encoding="utf-8")

    sa, sb = run_a["summary"], run_b["summary"]
    print(f"Before ({run_a['label']}): score={sa['score']} pass={sa['pass_rate']}% err={sa['tool_error_rate']}% p50={sa['latency_ms']['case_p50']:.0f}ms")
    print(f"After  ({run_b['label']}): score={sb['score']} pass={sb['pass_rate']}% err={sb['tool_error_rate']}% p50={sb['latency_ms']['case_p50']:.0f}ms")
    print(f"Delta: score={sb['score'] - sa['score']:+.1f} pass={sb['pass_rate'] - sa['pass_rate']:+.1f}% err={sb['tool_error_rate'] - sa['tool_error_rate']:+.1f}%")
    print(f"Comparison HTML: {out_path.resolve()}")


def cmd_import_logs(args):
    payload = import_sqlite_logs(args.db, limit_sessions=args.limit)
    rec_cases = import_recording_dir(args.logs_dir)
    if rec_cases:
        from evals.scorers import summarize_run
        payload["cases"] = rec_cases + payload["cases"]
        payload["summary"] = summarize_run(payload["cases"], payload["summary"]["footprint"])
    out_dir = RUNS_DIR / payload["run_id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "run.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report_path = out_dir / "report.html"
    report_path.write_text(render_run_report(payload, run_dir=out_dir), encoding="utf-8")
    s = payload["summary"]
    print(f"Imported {len(payload['cases'])} sessions ({s['tool_calls']} tool calls, {s['tool_errors']} errors)")
    print(f"Failure modes: {s['failure_modes']}")
    print(f"HTML report:   {report_path.resolve()}")


def cmd_list(_args):
    runs = _list_saved_runs()
    if not runs:
        print("No saved runs yet in", RUNS_DIR)
        return
    print(f"{'RUN ID':<34} {'LABEL':<18} {'SCORE':>6} {'PASS':>8} {'ERR%':>6} {'P50ms':>8}  MODEL")
    for _, r in runs:
        s = r["summary"]
        print(
            f"{r['run_id']:<34} {r['label'][:18]:<18} {s['score']:>6.1f} "
            f"{s['cases_passed']}/{s['cases_total']:<6} {s['tool_error_rate']:>5.1f}% "
            f"{s['latency_ms']['case_p50']:>7.0f}ms  {r.get('model')}"
        )


def main():
    parser = argparse.ArgumentParser(prog="python -m evals.cli", description="Whiteboard eval & hill-climbing harness")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="Run benchmark suite and generate visual trace report")
    p_run.add_argument("--label", default="baseline", help="Short label for this run (e.g. baseline, prompt-v2)")
    p_run.add_argument("--model", default=DEFAULT_MODEL, help=f"pi_ai openai-codex model id (default: {DEFAULT_MODEL})")
    p_run.add_argument("--cases", default="", help="Comma-separated case ids to run (default: all)")
    p_run.add_argument("--deterministic-only", action="store_true", help="Skip live LLM cases")
    p_run.add_argument("--no-browser", action="store_true", help="Skip headless Excalidraw browser rendering")
    p_run.add_argument("--instructions-file", default="", help="Optional path to alternate system prompt file for A/B testing")
    p_run.set_defaults(func=cmd_run)

    p_cmp = sub.add_parser("compare", help="Compare two saved runs side by side")
    p_cmp.add_argument("run_a", help="Baseline run id or directory")
    p_cmp.add_argument("run_b", help="Candidate run id or directory")
    p_cmp.add_argument("--out", default="", help="Optional output HTML file path")
    p_cmp.set_defaults(func=cmd_compare)

    p_imp = sub.add_parser("import-logs", help="Import whiteboard.sqlite3 and logs/ into trace visualizer")
    p_imp.add_argument("--db", default=str(ROOT / "whiteboard.sqlite3"), help="Path to whiteboard.sqlite3")
    p_imp.add_argument("--logs-dir", default=str(ROOT / "logs"), help="Path to recorded logs/ folder")
    p_imp.add_argument("--limit", type=int, default=25, help="Max SQLite sessions to import")
    p_imp.set_defaults(func=cmd_import_logs)

    p_ls = sub.add_parser("list", help="List saved eval runs")
    p_ls.set_defaults(func=cmd_list)

    p_cases = sub.add_parser("cases", help="List available benchmark cases")
    p_cases.set_defaults(func=lambda _: print("\n".join(f"{c['id']:<30} [{c['kind']:<13}] {c['name']}" for c in CASES)))

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
