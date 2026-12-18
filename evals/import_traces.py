"""Imports historical whiteboard.sqlite3 tool_logs and recorded logs/<run>/ folders into eval trace format."""

import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from evals.scorers import check, classify_failure_mode, score_case_checks, summarize_run


def import_sqlite_logs(db_path, min_calls=1, limit_sessions=25):
    """Converts historical sessions in whiteboard.sqlite3 into the unified eval trace format."""
    db_path = Path(db_path)
    if not db_path.exists():
        raise FileNotFoundError(f"SQLite DB not found: {db_path}")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT s.id, s.title, s.created_at, count(t.id) AS call_count
            FROM sessions s
            JOIN tool_logs t ON t.session_id = s.id
            GROUP BY s.id
            HAVING call_count >= ?
            ORDER BY max(t.id) DESC
            LIMIT ?
            """,
            (min_calls, limit_sessions),
        ).fetchall()

        cases = []
        for sess in rows:
            sid = sess["id"]
            logs = conn.execute(
                "SELECT * FROM tool_logs WHERE session_id = ? ORDER BY id ASC", (sid,)
            ).fetchall()
            items = conn.execute(
                "SELECT id, title, kind, status, icon, spans FROM board_items WHERE session_id = ? ORDER BY created_at ASC",
                (sid,),
            ).fetchall()
            edges = conn.execute(
                "SELECT from_id, to_id, label FROM board_edges WHERE session_id = ?", (sid,)
            ).fetchall()

            if not logs:
                continue
            t0 = logs[0]["created_at"]
            spans = []
            trajectory = []
            errors = 0
            retries = 0
            prev_err_tool = None
            fm_counts = Counter()

            for log in logs:
                rel_ms = round(max(0.0, (log["created_at"] - t0) * 1000.0), 2)
                dur_ms = round(float(log["latency_ms"] or 0.0), 2)
                is_err = bool(log["is_error"])
                try:
                    args = json.loads(log["args_json"]) if log["args_json"] else {}
                except ValueError:
                    args = {"raw": log["args_json"]}
                fm = classify_failure_mode(log["tool_name"], log["result_summary"]) if is_err else None
                if is_err:
                    errors += 1
                    fm_counts[fm] += 1
                if prev_err_tool and prev_err_tool == log["tool_name"]:
                    retries += 1
                prev_err_tool = log["tool_name"] if is_err else None

                spans.append({
                    "name": log["tool_name"],
                    "kind": "tool_exec",
                    "start_ms": rel_ms,
                    "end_ms": round(rel_ms + dur_ms, 2),
                    "duration_ms": dur_ms,
                    "status": "error" if is_err else "ok",
                    "meta": {"args": args, "summary": log["result_summary"]},
                })
                trajectory.append({
                    "kind": "tool",
                    "ms": rel_ms,
                    "tool_name": log["tool_name"],
                    "args": args,
                    "output": log["result_summary"],
                    "is_error": is_err,
                    "error": log["result_summary"] if is_err else None,
                    "failure_mode": fm,
                    "exec_ms": dur_ms,
                    "total_ms": dur_ms,
                    "render_ms": 0.0,
                    "screen": None,
                })

            total_span_ms = round(spans[-1]["end_ms"], 2) if spans else 0.0
            checks = [
                check(
                    "zero_tool_errors",
                    "tool_discipline",
                    errors == 0,
                    detail="0 errors" if errors == 0 else f"{errors}/{len(logs)} calls failed ({dict(fm_counts)})",
                    failure_mode=fm_counts.most_common(1)[0][0] if fm_counts else None,
                    weight=2.0,
                ),
                check(
                    "zero_guessed_ids",
                    "tool_discipline",
                    fm_counts["guessed_id"] == 0,
                    detail="0 guessed IDs" if fm_counts["guessed_id"] == 0 else f"{fm_counts['guessed_id']} guessed-id errors",
                    failure_mode="guessed_id",
                    weight=1.5,
                ),
                check(
                    "produced_board_items",
                    "board_accuracy",
                    len(items) > 0,
                    detail=f"{len(items)} items, {len(edges)} edges",
                    failure_mode="missing_board_state",
                    weight=1.0,
                ),
            ]
            scored = score_case_checks(checks)
            cases.append({
                "id": f"session_{sid}",
                "name": f"{sess['title']} ({sid})",
                "category": "historical_sqlite",
                "kind": "historical",
                "description": f"Imported from {db_path.name} ({len(logs)} tool calls, {errors} errors).",
                "session_id": sid,
                **scored,
                "duration_ms": total_span_ms,
                "checks": checks,
                "spans": spans,
                "trajectory": trajectory,
                "metrics": {
                    "tool_calls": len(logs),
                    "tool_errors": errors,
                    "retries": retries,
                    "tokens_in": 0,
                    "tokens_out": 0,
                    "cost_usd": 0.0,
                },
                "layout_report": None,
                "screenshot": None,
                "board_summary": {
                    "items": [
                        {"id": r["id"], "title": r["title"], "kind": r["kind"], "status": r["status"], "icon": r["icon"], "spans": json.loads(r["spans"] or "[]")}
                        for r in items
                    ],
                    "edges": [{"from": e["from_id"], "to": e["to_id"], "label": e["label"]} for e in edges],
                    "strokes": [],
                },
            })
    finally:
        conn.close()

    footprint = {
        "system_prompt_chars": 0,
        "system_prompt_est_tokens": 0,
        "tool_count": 0,
        "tool_schema_chars": 0,
        "tool_schema_est_tokens": 0,
        "total_est_tokens": 0,
        "per_tool": [],
    }
    return {
        "version": 1,
        "run_id": f"sqlite-import-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}",
        "label": f"Historical SQLite ({db_path.name})",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "duration_ms": round(sum(c["duration_ms"] for c in cases), 2),
        "model": "historical-live-percept-1",
        "browser_rendered": False,
        "revision": None,
        "summary": summarize_run(cases, footprint),
        "cases": cases,
    }


def import_recording_dir(logs_dir):
    """Imports any recorded logs/<run>/ directories (events.jsonl + screenshots) into trace cases."""
    logs_dir = Path(logs_dir)
    if not logs_dir.is_dir():
        return []
    cases = []
    for run_path in sorted(logs_dir.iterdir(), reverse=True):
        events_file = run_path / "events.jsonl"
        run_meta_file = run_path / "run.json"
        if not (run_path.is_dir() and events_file.exists()):
            continue
        meta = json.loads(run_meta_file.read_text(encoding="utf-8")) if run_meta_file.exists() else {}
        events = [json.loads(line) for line in events_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        spans = []
        trajectory = []
        errors = 0
        tool_calls = 0
        fm_counts = Counter()
        last_shot = None

        for ev in events:
            kind = ev.get("type")
            ms = float(ev.get("ms") or 0.0)
            if kind in ("user", "agent"):
                trajectory.append({
                    "kind": "user" if kind == "user" else "assistant",
                    "ms": ms,
                    "text": ev.get("message", ""),
                })
            elif kind == "tool":
                t = ev.get("tool") or {}
                tool_calls += 1
                is_err = bool(t.get("is_error"))
                dur = round(float(t.get("latency_ms") or 0.0), 2)
                fm = classify_failure_mode(t.get("tool_name"), t.get("result_summary")) if is_err else None
                if is_err:
                    errors += 1
                    fm_counts[fm] += 1
                spans.append({
                    "name": t.get("tool_name", "tool"),
                    "kind": "tool_exec",
                    "start_ms": max(0.0, round(ms - dur, 2)),
                    "end_ms": ms,
                    "duration_ms": dur,
                    "status": "error" if is_err else "ok",
                    "meta": {"args": t.get("args"), "summary": t.get("result_summary")},
                })
                trajectory.append({
                    "kind": "tool",
                    "ms": ms,
                    "tool_name": t.get("tool_name"),
                    "args": t.get("args") or {},
                    "output": t.get("result") or t.get("result_summary"),
                    "is_error": is_err,
                    "error": t.get("result_summary") if is_err else None,
                    "failure_mode": fm,
                    "exec_ms": dur,
                    "total_ms": dur,
                    "render_ms": 0.0,
                    "screen": None,
                })
            elif kind == "frame" and ev.get("screenshot"):
                cand = run_path / ev["screenshot"]
                if cand.exists():
                    last_shot = str(cand.resolve())

        checks = [
            check(
                "recording_zero_errors",
                "tool_discipline",
                errors == 0,
                detail=f"{errors}/{tool_calls} tool errors",
                failure_mode=fm_counts.most_common(1)[0][0] if fm_counts else None,
                weight=2.0,
            ),
        ]
        scored = score_case_checks(checks)
        cases.append({
            "id": f"rec_{run_path.name}",
            "name": f"Recorded: {run_path.name}",
            "category": "recorded_live_session",
            "kind": "historical",
            "description": f"Live recording ({meta.get('status', 'unknown')}, {tool_calls} tool calls).",
            "session_id": meta.get("session_id"),
            **scored,
            "duration_ms": float(meta.get("duration_ms") or (events[-1].get("ms", 0) if events else 0)),
            "checks": checks,
            "spans": spans,
            "trajectory": trajectory,
            "metrics": {
                "tool_calls": tool_calls,
                "tool_errors": errors,
                "retries": 0,
                "tokens_in": 0,
                "tokens_out": 0,
                "cost_usd": 0.0,
            },
            "layout_report": None,
            "screenshot": last_shot,
            "board_summary": None,
        })
    return cases
