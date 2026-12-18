"""Focused tests for the eval harness scorers, deterministic cases, and HTML report generators."""

import asyncio
import json

from evals.harness import run_suite
from evals.import_traces import import_sqlite_logs
from evals.report import render_compare_report, render_run_report
from evals.scorers import (
    check_layout_report,
    check_voice_hygiene,
    classify_failure_mode,
    measure_footprint,
)


def test_failure_mode_taxonomy_and_voice_hygiene():
    assert classify_failure_mode("connect_items", "Unknown from_id 'n0'. Nothing was changed.") == "guessed_id"
    assert classify_failure_mode("add_item", "Invalid arguments for add_item. title: missing.") == "invalid_arg_or_schema"
    assert classify_failure_mode("cross_out", "Unknown tool 'cross_out'.") == "unknown_tool"
    assert classify_failure_mode("add_item", "Sketch n3 already has these shapes.") == "duplicate_copy"
    assert classify_failure_mode("add_item", "Step limit reached. You took 8 board steps.") == "step_limit"

    clean = check_voice_hygiene(["Postgres is on the board next to the API server."])
    assert all(c["passed"] for c in clean)

    leaky = check_voice_hygiene(["I'm adding a box n1 using add_item now."])
    assert not any(c["passed"] for c in leaky)


def test_layout_report_and_footprint_metrics():
    ok_checks = check_layout_report({"overlaps": [], "crossings": [], "clipped": [], "off_screen": [], "failed": []})
    assert all(c["passed"] for c in ok_checks)

    bad_checks = check_layout_report({"overlaps": [["n1", "n2"]], "crossings": [], "clipped": ["n1"], "off_screen": [], "failed": [["n3", "syntax error"]]})
    failed_ids = {c["id"] for c in bad_checks if not c["passed"]}
    assert failed_ids == {"layout_no_overlaps", "layout_no_clipped_text", "layout_no_failed_diagrams"}

    fp = measure_footprint("Keep replies short.", [{"name": "add_item", "description": "Add box", "parameters": {"properties": {"title": {"type": "string"}}}}])
    assert fp["tool_count"] == 1
    assert fp["total_est_tokens"] > 0


def test_deterministic_eval_run_and_reports(tmp_path):
    run_dir, payload = asyncio.run(
        run_suite(
            label="unit-det",
            deterministic_only=True,
            use_browser=False,
            runs_root=tmp_path,
        )
    )
    assert (run_dir / "run.json").exists()
    assert payload["summary"]["cases_total"] == 3
    assert payload["summary"]["cases_passed"] == 3
    assert payload["summary"]["score"] == 100.0

    html_single = render_run_report(payload, run_dir=run_dir, history_runs=[payload, payload])
    assert "Latency Flame Graph" in html_single
    assert "guardrail_error_recovery" in html_single

    html_cmp = render_compare_report(payload, run_dir, payload, run_dir, history_runs=[payload, payload])
    assert "Hill-Climbing Comparison" in html_cmp
    assert "Per-Case Before / After" in html_cmp

    # Importing the run's own isolated eval.sqlite3 exercises the historical trace importer too.
    imported = import_sqlite_logs(run_dir / "eval.sqlite3", limit_sessions=10)
    assert imported["summary"]["tool_calls"] > 0
    assert json.loads((run_dir / "run.json").read_text(encoding="utf-8"))["run_id"] == payload["run_id"]
