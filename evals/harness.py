"""End-to-end eval harness: isolated server, live Excalidraw browser, ToolFeedback, and pi_ai agent driver."""

import asyncio
import json
import os
import re
import socket
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import uvicorn
from fastapi.staticfiles import StaticFiles
from livekit.plugins.mazed._tools import tool_schemas
from pi_ai import (
    Context,
    FileCredentialStore,
    TextContent,
    Tool,
    ToolCall,
    ToolResultMessage,
    UserMessage,
    create_models,
)
from pi_ai.providers.openai_codex import openai_codex_provider

from backend.agent import SYSTEM_INSTRUCTIONS
from backend.app import create_app
from backend.recording import revision
from backend.tool_errors import ToolFeedback
from evals.cases import CASES
from evals.scorers import (
    check,
    classify_failure_mode,
    measure_footprint,
    score_case_checks,
    summarize_run,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = "gpt-6-luna"
MAX_LLM_ROUNDS = 12


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _slug(value):
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", (value or "").strip()).strip("-").lower() or "run"


def _to_pi_tools(raw_schemas):
    return [
        Tool(
            name=s["name"],
            description=s.get("description") or "",
            parameters=s.get("parameters") or {"type": "object", "properties": {}},
        )
        for s in raw_schemas
    ]


class BrowserDriver:
    """Drives one headless Chromium tab via playwright-cli against the eval server for real Excalidraw renders."""

    def __init__(self, base_url, session_name):
        self.base_url = base_url.rstrip("/")
        self.session_name = session_name
        self.opened = False

    async def _run(self, *args, timeout=30):
        proc = await asyncio.create_subprocess_exec(
            "playwright-cli",
            f"-s={self.session_name}",
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            raise RuntimeError(f"playwright-cli timed out: {args}")
        if proc.returncode != 0:
            raise RuntimeError(f"playwright-cli failed ({proc.returncode}): {err.decode(errors='replace') or out.decode(errors='replace')}")
        return out.decode(errors="replace")

    async def open_session(self, session_id, hub):
        url = f"{self.base_url}/?session={session_id}"
        if not self.opened:
            await self._run("open", url)
            await self._run("resize", "1280", "800")
            self.opened = True
        else:
            await self._run("goto", url)

        # Wait until the browser's WebSocket actually attaches to this session.
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if hub.sockets.get(session_id):
                break
            await asyncio.sleep(0.05)
        # Allow Excalidraw's canvas mount + initial scene paint to settle.
        await asyncio.sleep(0.45)

    async def screenshot(self, path):
        if not self.opened:
            return None
        path = Path(path).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        await self._run("screenshot", f"--filename={path}")
        return path if path.exists() else None

    async def close(self):
        if self.opened:
            try:
                await self._run("close", timeout=10)
            except Exception:
                pass
            self.opened = False


class EvalServer:
    """In-process FastAPI + built frontend/dist server backed by an isolated per-run SQLite DB."""

    def __init__(self, db_path, static_dir=None):
        self.db_path = Path(db_path)
        self.static_dir = Path(static_dir) if static_dir else (ROOT / "frontend" / "dist")
        self.port = _free_port()
        self.app = create_app(db_path=self.db_path, enable_live_voice=False)
        if self.static_dir.is_dir():
            self.app.mount("/", StaticFiles(directory=str(self.static_dir), html=True), name="static")
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._server = None
        self._task = None
        self.latest_reports = {}

        # Tap VerifyLoop.report so we always capture the exact raw LayoutReport per session.
        orig_report = self.app.state.runner.verify.report

        def _capture_report(session_id, log_id, report):
            self.latest_reports[session_id] = {
                "log_id": log_id,
                "boxes": report.get("boxes") or {},
                "overlaps": report.get("overlaps") or [],
                "crossings": report.get("crossings") or [],
                "clipped": report.get("clipped") or [],
                "off_screen": report.get("off_screen") or [],
                "failed": report.get("failed") or [],
            }
            return orig_report(session_id, log_id, report)

        self.app.state.runner.verify.report = _capture_report

    async def start(self):
        config = uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning")
        self._server = uvicorn.Server(config)
        self._server.install_signal_handlers = lambda: None
        self._task = asyncio.create_task(self._server.serve())
        deadline = time.monotonic() + 10.0
        while not self._server.started and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        if not self._server.started:
            raise RuntimeError("EvalServer failed to start")

    async def stop(self):
        if self._server:
            self._server.should_exit = True
        if self._task:
            await asyncio.gather(self._task, return_exceptions=True)


class PiModelClient:
    """Thin wrapper around pi_ai openai-codex matching backend/local_agent.py credentials."""

    def __init__(self, model_id=DEFAULT_MODEL, reasoning="none"):
        directory = Path(os.getenv("PI_CODING_AGENT_DIR") or "~/.pi/agent").expanduser()
        self.models = create_models(credentials=FileCredentialStore(directory / "auth.json"))
        self.provider = openai_codex_provider()
        self.models.set_provider(self.provider)
        self.model = self.models.get_model(self.provider.id, model_id)
        self.model_id = model_id
        self.reasoning = reasoning

    async def complete(self, system_prompt, pi_tools, messages):
        ctx = Context(system_prompt=system_prompt, tools=pi_tools, messages=messages)
        return await self.models.complete(self.model, ctx, {"reasoning": self.reasoning})


async def _run_gesture_case(case):
    """Runs evals/gesture_probe.mjs against frontend/src/gestures.ts."""
    t0 = time.perf_counter()
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(ROOT / "evals" / "gesture_probe.mjs"),
        cwd=str(ROOT),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    if proc.returncode != 0:
        raise RuntimeError(f"gesture_probe failed: {err.decode(errors='replace')}")
    data = json.loads(out.decode())
    circle = data["circle"]
    strike = data["strike"]

    checks = [
        check(
            "circle_gesture_f1",
            "crossout_delete",
            circle["f1"] == 1.0,
            detail=f"precision={circle['precision']} recall={circle['recall']} f1={circle['f1']}",
            failure_mode="gesture_misclassified",
            weight=1.5,
        ),
        check(
            "strike_gesture_f1",
            "crossout_delete",
            strike["f1"] == 1.0,
            detail=f"precision={strike['precision']} recall={strike['recall']} f1={strike['f1']}",
            failure_mode="gesture_misclassified",
            weight=1.5,
        ),
        check(
            "zero_false_positives",
            "crossout_delete",
            circle["fp"] == 0 and strike["fp"] == 0,
            detail=f"circle_fp={circle['fp']} strike_fp={strike['fp']} ({data['passed']}/{data['total']} exact)",
            failure_mode="gesture_false_positive",
            weight=1.5,
        ),
    ]
    spans = []
    cursor = 0.0
    for sample in data["samples"]:
        dur = sample["latency_ms"]
        spans.append({
            "name": sample["id"],
            "kind": "gesture_eval",
            "start_ms": round(cursor, 2),
            "end_ms": round(cursor + dur, 2),
            "duration_ms": dur,
            "status": "ok" if sample["passed"] else "error",
            "meta": {"expected": sample["expected"], "actual": sample["actual"]},
        })
        cursor += dur
    scored = score_case_checks(checks)
    return {
        "id": case["id"],
        "name": case["name"],
        "category": case["category"],
        "kind": case["kind"],
        "description": case["description"],
        **scored,
        "duration_ms": elapsed_ms,
        "checks": checks,
        "spans": spans,
        "trajectory": [
            {
                "kind": "gesture_batch",
                "ms": elapsed_ms,
                "summary": f"{data['passed']}/{data['total']} strokes exact (circle F1={circle['f1']}, strike F1={strike['f1']})",
                "samples": data["samples"],
            }
        ],
        "metrics": {
            "tool_calls": 0,
            "tool_errors": 0,
            "retries": 0,
            "tokens_in": 0,
            "tokens_out": 0,
            "cost_usd": 0.0,
            "gesture_accuracy": data["accuracy"],
            "circle_f1": circle["f1"],
            "strike_f1": strike["f1"],
        },
        "layout_report": None,
        "screenshot": None,
        "board_summary": None,
    }


def _make_instrumented_dispatch(server, session_id, feedback, case_t0, spans, trajectory, tool_events):
    """Wraps ToolFeedback.dispatch to separate pure backend latency from Excalidraw render/layout wait."""
    store = server.app.state.store

    async def dispatch(name, args_dict, call_id=None):
        raw_args = json.dumps(args_dict, ensure_ascii=False)
        before_logs = store.list_logs(session_id)
        before_top_id = before_logs[0]["id"] if before_logs else 0

        start_ms = round((time.perf_counter() - case_t0) * 1000, 2)
        t_call = time.perf_counter()
        result = await feedback.dispatch({"name": name, "arguments": raw_args})
        total_ms = round((time.perf_counter() - t_call) * 1000, 2)
        end_ms = round((time.perf_counter() - case_t0) * 1000, 2)

        after_logs = store.list_logs(session_id)
        new_log = after_logs[0] if (after_logs and after_logs[0]["id"] > before_top_id) else None
        exec_ms = round(float(new_log["latency_ms"]), 2) if new_log else total_ms

        parsed_out = None
        try:
            parsed_out = json.loads(result["output"])
        except (ValueError, TypeError):
            parsed_out = result["output"]

        screen = parsed_out.get("screen") if isinstance(parsed_out, dict) else None
        is_error = bool(result["error"])
        error_text = (
            parsed_out.get("error") if (is_error and isinstance(parsed_out, dict)) else (result["output"] if is_error else None)
        )
        fm = classify_failure_mode(name, error_text) if is_error else None

        # Split span into backend execution and browser Excalidraw render+checkLayout wait when browser responded.
        exec_end = round(min(end_ms, start_ms + exec_ms), 2)
        spans.append({
            "name": name,
            "kind": "tool_exec",
            "start_ms": start_ms,
            "end_ms": exec_end,
            "duration_ms": round(max(0.0, exec_end - start_ms), 2),
            "status": "error" if is_error else "ok",
            "meta": {"args": args_dict, "error": error_text},
        })
        if screen is not None and end_ms > exec_end + 1.0:
            render_ms = round(end_ms - exec_end, 2)
            defects = any(screen.get(k) for k in ("overlaps", "crossings", "clipped", "off_screen", "failed"))
            spans.append({
                "name": f"render:{name}",
                "kind": "browser_render",
                "start_ms": exec_end,
                "end_ms": end_ms,
                "duration_ms": render_ms,
                "status": "warn" if defects else "ok",
                "meta": {k: screen.get(k) for k in ("overlaps", "crossings", "clipped", "off_screen", "failed") if screen.get(k)},
            })

        event = {
            "kind": "tool",
            "ms": start_ms,
            "tool_name": name,
            "call_id": call_id,
            "args": args_dict,
            "output": parsed_out,
            "is_error": is_error,
            "error": error_text,
            "failure_mode": fm,
            "exec_ms": exec_ms,
            "total_ms": total_ms,
            "render_ms": round(max(0.0, total_ms - exec_ms), 2) if screen is not None else 0.0,
            "screen": screen,
        }
        trajectory.append(event)
        tool_events.append(event)
        return result

    return dispatch


async def _run_board_case(case, server, browser, client, instructions, run_dir):
    """Runs one deterministic or live-agent board case with optional real Excalidraw browser rendering."""
    store = server.app.state.store
    board_service = server.app.state.board
    runner = server.app.state.runner
    hub = server.app.state.hub

    session = store.create_session(title=f"Eval: {case['name']}")
    sid = session["id"]
    tools = runner.build_tools(sid)
    feedback = ToolFeedback(runner, sid, tools)

    if case.get("seed"):
        case["seed"](board_service, sid)

    browser_enabled = browser is not None
    if browser_enabled:
        await browser.open_session(sid, hub)

    case_t0 = time.perf_counter()
    spans = []
    trajectory = []
    tool_events = []
    replies = []
    turn_boards = []
    tokens_in = 0
    tokens_out = 0
    cost_usd = 0.0

    dispatch = _make_instrumented_dispatch(server, sid, feedback, case_t0, spans, trajectory, tool_events)

    if case["kind"] in ("guardrail", "layout_stress"):
        env = {
            "session_id": sid,
            "store": store,
            "board": board_service,
            "runner": runner,
            "feedback": feedback,
            "dispatch": dispatch,
            "browser_enabled": browser_enabled,
            "layout_report": None,
        }
        checks = await case["run"](env)
        # Re-read latest browser layout report if captured after calls.
        if browser_enabled:
            await asyncio.sleep(0.15)
            env["layout_report"] = server.latest_reports.get(sid)
            if case["kind"] == "layout_stress":
                # Recompute checks now that layout_report is finalized.
                from evals.scorers import check_layout_report
                checks = [c for c in checks if c["dimension"] != "layout_quality"]
                checks.extend(check_layout_report(env["layout_report"]))
        layout_report = env["layout_report"]
    else:
        pi_tools = _to_pi_tools(tool_schemas(tools))
        messages = []
        for turn_idx, turn_spec in enumerate(case["turns"]):
            feedback.new_turn()
            board_now = store.get_board(sid)
            prompt_text = turn_spec(board_now) if callable(turn_spec) else turn_spec
            trajectory.append({
                "kind": "user",
                "turn": turn_idx + 1,
                "ms": round((time.perf_counter() - case_t0) * 1000, 2),
                "text": prompt_text,
            })
            messages.append(UserMessage(content=[TextContent(text=prompt_text)]))

            for round_idx in range(MAX_LLM_ROUNDS):
                llm_start = round((time.perf_counter() - case_t0) * 1000, 2)
                t_llm = time.perf_counter()
                assistant_msg = await client.complete(instructions, pi_tools, messages)
                llm_dur = round((time.perf_counter() - t_llm) * 1000, 2)
                llm_end = round((time.perf_counter() - case_t0) * 1000, 2)

                usage = getattr(assistant_msg, "usage", None)
                if usage:
                    tokens_in += int(getattr(usage, "input", 0) or 0)
                    tokens_out += int(getattr(usage, "output", 0) or 0)
                    cost_obj = getattr(usage, "cost", None)
                    if cost_obj:
                        cost_usd += float(getattr(cost_obj, "total", 0.0) or 0.0)

                messages.append(assistant_msg)
                tool_calls = [c for c in assistant_msg.content if isinstance(c, ToolCall)]
                text_parts = [c.text.strip() for c in assistant_msg.content if isinstance(c, TextContent) and c.text.strip()]
                reply_text = "\n".join(text_parts)

                stop_reason = str(getattr(assistant_msg, "stop_reason", ""))
                llm_err = getattr(assistant_msg, "error_message", None)
                spans.append({
                    "name": f"llm:t{turn_idx + 1}.r{round_idx + 1}",
                    "kind": "llm_turn",
                    "start_ms": llm_start,
                    "end_ms": llm_end,
                    "duration_ms": llm_dur,
                    "status": "error" if (stop_reason == "error" or llm_err) else "ok",
                    "meta": {
                        "tool_calls": [tc.name for tc in tool_calls],
                        "stop_reason": stop_reason,
                        **({"error": llm_err} if llm_err else {}),
                    },
                })
                if llm_err:
                    trajectory.append({
                        "kind": "assistant",
                        "turn": turn_idx + 1,
                        "round": round_idx + 1,
                        "ms": llm_end,
                        "text": f"[LLM error: {llm_err}]",
                    })
                if reply_text:
                    replies.append(reply_text)
                    trajectory.append({
                        "kind": "assistant",
                        "turn": turn_idx + 1,
                        "round": round_idx + 1,
                        "ms": llm_end,
                        "text": reply_text,
                    })

                if not tool_calls:
                    break

                for tc in tool_calls:
                    res = await dispatch(tc.name, tc.arguments or {}, call_id=tc.id)
                    messages.append(
                        ToolResultMessage(
                            tool_call_id=tc.id,
                            tool_name=tc.name,
                            content=[TextContent(text=res["output"])],
                            is_error=bool(res["error"]),
                            timestamp=int(time.time() * 1000),
                        )
                    )

            turn_boards.append(store.get_board(sid))

        # Wait briefly for any trailing Excalidraw layout report and capture final board.
        if browser_enabled:
            await asyncio.sleep(0.25)
        layout_report = server.latest_reports.get(sid)
        final_board = store.get_board(sid)
        checks = case["score"]({
            "board": final_board,
            "turn_boards": turn_boards,
            "tool_events": tool_events,
            "replies": replies,
            "layout_report": layout_report,
            "browser_enabled": browser_enabled,
        })

    duration_ms = round((time.perf_counter() - case_t0) * 1000, 2)
    screenshot_rel = None
    if browser_enabled:
        shot_path = run_dir / "screenshots" / f"{case['id']}.png"
        saved = await browser.screenshot(shot_path)
        if saved:
            screenshot_rel = f"screenshots/{case['id']}.png"

    final_board = store.get_board(sid)
    scored = score_case_checks(checks)

    # Count retries (consecutive calls to the same tool after an error).
    retries = 0
    for idx in range(1, len(tool_events)):
        if tool_events[idx - 1]["is_error"] and tool_events[idx]["tool_name"] == tool_events[idx - 1]["tool_name"]:
            retries += 1

    return {
        "id": case["id"],
        "name": case["name"],
        "category": case["category"],
        "kind": case["kind"],
        "description": case["description"],
        "session_id": sid,
        **scored,
        "duration_ms": duration_ms,
        "checks": checks,
        "spans": spans,
        "trajectory": trajectory,
        "metrics": {
            "tool_calls": len(tool_events),
            "tool_errors": sum(1 for t in tool_events if t["is_error"]),
            "retries": retries,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cost_usd": round(cost_usd, 6),
        },
        "layout_report": layout_report,
        "screenshot": screenshot_rel,
        "board_summary": {
            "items": [
                {"id": it["id"], "title": it["title"], "kind": it["kind"], "status": it["status"], "icon": it.get("icon", ""), "spans": it.get("spans", [])}
                for it in final_board["items"]
            ],
            "edges": [
                {"from": e["from_id"], "to": e["to_id"], "label": e["label"]}
                for e in final_board["edges"]
            ],
            "strokes": [
                {"id": s["id"], "gesture": s["gesture"], "target_id": s["target_id"], "label": s["label"]}
                for s in final_board.get("strokes", [])
            ],
        },
    }


async def run_suite(
    label="baseline",
    model_id=DEFAULT_MODEL,
    case_ids=None,
    deterministic_only=False,
    use_browser=True,
    instructions_override=None,
    runs_root=None,
    on_progress=None,
):
    """Runs the selected benchmark cases, writes run.json + report.html, and returns the run payload."""
    selected = list(CASES)
    if deterministic_only:
        selected = [c for c in selected if c["kind"] != "agent"]
    if case_ids:
        wanted = set(case_ids)
        selected = [c for c in selected if c["id"] in wanted]
    if not selected:
        raise ValueError("No benchmark cases matched selection")

    runs_dir = Path(runs_root) if runs_root else (ROOT / "evals" / "runs")
    now = datetime.now(timezone.utc)
    run_id = f"{now:%Y%m%dT%H%M%SZ}-{_slug(label)}-{uuid.uuid4().hex[:5]}"
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    instructions = instructions_override if instructions_override is not None else SYSTEM_INSTRUCTIONS
    server = EvalServer(db_path=run_dir / "eval.sqlite3")
    await server.start()

    # Measure prompt and tool schema footprint using the exact production tool schemas.
    probe_sid = server.app.state.store.create_session(title="footprint-probe")["id"]
    raw_schemas = tool_schemas(server.app.state.runner.build_tools(probe_sid))
    footprint = measure_footprint(instructions, raw_schemas)

    has_agent_cases = any(c["kind"] == "agent" for c in selected)
    client = PiModelClient(model_id=model_id) if has_agent_cases else None

    browser = None
    if use_browser and server.static_dir.is_dir():
        browser = BrowserDriver(server.base_url, session_name=f"eval-{uuid.uuid4().hex[:6]}")
    elif use_browser and not server.static_dir.is_dir():
        if on_progress:
            on_progress("frontend/dist missing, running without browser Excalidraw rendering")

    results = []
    suite_t0 = time.perf_counter()
    try:
        for idx, case in enumerate(selected, 1):
            if on_progress:
                on_progress(f"[{idx}/{len(selected)}] Running {case['id']} ({case['kind']})...")
            if case["kind"] == "gesture":
                res = await _run_gesture_case(case)
            else:
                res = await _run_board_case(case, server, browser, client, instructions, run_dir)
            results.append(res)
            if on_progress:
                status = "PASS" if res["passed"] else "FAIL"
                on_progress(f"  -> {status} {res['score']}/100 ({res['duration_ms']:.0f}ms, tools={res['metrics']['tool_calls']}, err={res['metrics']['tool_errors']})")
    finally:
        if browser:
            await browser.close()
        await server.stop()

    summary = summarize_run(results, footprint)
    payload = {
        "version": 1,
        "run_id": run_id,
        "label": label,
        "started_at": now.isoformat(),
        "duration_ms": round((time.perf_counter() - suite_t0) * 1000, 2),
        "model": f"openai-codex/{model_id}" if has_agent_cases else "deterministic",
        "browser_rendered": browser is not None,
        "revision": revision(),
        "summary": summary,
        "cases": results,
    }
    (run_dir / "run.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (run_dir / "instructions.txt").write_text(instructions + "\n", encoding="utf-8")
    return run_dir, payload
