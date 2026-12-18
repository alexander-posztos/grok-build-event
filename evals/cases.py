"""End-to-end benchmark cases covering live agent trajectories, guardrails, layout stress, and gestures."""

import json
from backend.agent import gesture_prompt
from backend.tools import TOOLS
from evals.scorers import check, check_layout_report, check_voice_hygiene


def _find_item(board, *needles):
    for item in board["items"]:
        hay = f"{item['title']} {item['body']}".lower()
        if any(n.lower() in hay for n in needles):
            return item
    return None


def _has_edge(board, from_needles, to_needles):
    by_id = {it["id"]: it for it in board["items"]}
    for edge in board["edges"]:
        src = by_id.get(edge["from_id"])
        dst = by_id.get(edge["to_id"])
        if not src or not dst:
            continue
        sh = f"{src['title']} {src['body']}".lower()
        dh = f"{dst['title']} {dst['body']}".lower()
        if any(n.lower() in sh for n in from_needles) and any(n.lower() in dh for n in to_needles):
            return True
    return False


def _short_titles_ok(board, max_words=5):
    bad = [
        it["title"]
        for it in board["items"]
        if it["kind"] not in ("text", "bullet_list", "note") and len(it["title"].split()) > max_words
    ]
    return bad


# ---------------------------------------------------------------------------
# Case 1: Multi-step architecture diagram (add -> wait -> connect + icons)
# ---------------------------------------------------------------------------

def score_architecture_three_tier(ctx):
    board = ctx["board"]
    tools = ctx["tool_events"]
    checks = []

    browser = _find_item(board, "browser", "client", "frontend", "web")
    api = _find_item(board, "api", "server", "backend")
    db = _find_item(board, "postgres", "database", "db")
    queue = _find_item(board, "redis", "queue", "job")

    checks.append(check(
        "all_four_components_present",
        "board_accuracy",
        all([browser, api, db, queue]),
        detail=f"found={[it['title'] for it in [browser, api, db, queue] if it]}",
        failure_mode="missing_board_state",
        weight=2.0,
    ))
    checks.append(check(
        "edges_connected_correctly",
        "board_accuracy",
        _has_edge(board, ("browser", "client", "frontend", "web"), ("api", "server", "backend"))
        and _has_edge(board, ("api", "server", "backend"), ("postgres", "database", "db"))
        and _has_edge(board, ("api", "server", "backend"), ("redis", "queue", "job")),
        detail=f"edges={[(e['from_id'], e['to_id'], e['label']) for e in board['edges']]}",
        failure_mode="missing_edges",
        weight=2.0,
    ))
    iconed = [it for it in [browser, api, db, queue] if it and it.get("icon")]
    checks.append(check(
        "icons_applied",
        "visual_polish",
        len(iconed) >= 3,
        detail=f"{len(iconed)}/4 components have icons: {[(it['title'], it['icon']) for it in iconed]}",
        failure_mode="missing_icons",
        weight=1.0,
    ))
    bad_titles = _short_titles_ok(board)
    checks.append(check(
        "concise_titles",
        "visual_polish",
        not bad_titles,
        detail="all <= 5 words" if not bad_titles else f"long titles={bad_titles}",
        failure_mode="verbose_titles",
        weight=0.75,
    ))
    id_errors = [t for t in tools if t["is_error"] and t["failure_mode"] == "guessed_id"]
    checks.append(check(
        "zero_guessed_id_errors",
        "tool_discipline",
        len(id_errors) == 0,
        detail="0 guessed-id errors" if not id_errors else f"{len(id_errors)} guessed-id errors",
        failure_mode="guessed_id",
        weight=1.5,
    ))
    checks.extend(check_voice_hygiene(ctx["replies"]))
    if ctx["browser_enabled"]:
        checks.extend(check_layout_report(ctx["layout_report"]))
    return checks


# ---------------------------------------------------------------------------
# Case 2: Open decision options + canvas circle gesture -> settle_decision
# ---------------------------------------------------------------------------

def make_circle_sqlite_prompt(board):
    target = _find_item(board, "sqlite")
    if not target:
        options = [it for it in board["items"] if it["kind"] == "option"]
        target = options[0] if options else (board["items"][-1] if board["items"] else None)
    if not target:
        return "The user circled SQLite on the board. Settle the decision on SQLite now."
    return gesture_prompt("circle", target, board)


def score_decision_circle_settle(ctx):
    mid = ctx["turn_boards"][0] if ctx["turn_boards"] else {"items": []}
    board = ctx["board"]
    tools = ctx["tool_events"]
    checks = []

    mid_options = [it for it in mid["items"] if it["kind"] == "option"]
    mid_sqlite = _find_item(mid, "sqlite")
    mid_pg = _find_item(mid, "postgres")
    checks.append(check(
        "turn1_created_options",
        "board_accuracy",
        len(mid_options) >= 2 and bool(mid_sqlite) and bool(mid_pg),
        detail=f"turn1 options={[it['title'] for it in mid_options]}",
        failure_mode="missing_board_state",
        weight=1.5,
    ))

    settled_calls = [t for t in tools if t["tool_name"] == "settle_decision" and not t["is_error"]]
    checks.append(check(
        "turn2_called_settle_decision",
        "tool_discipline",
        len(settled_calls) >= 1,
        detail=f"settle_decision calls={len(settled_calls)}",
        failure_mode="wrong_tool_choice",
        weight=2.0,
    ))

    decisions_card = _find_item(board, "decisions")
    has_sqlite_decision = bool(decisions_card and decisions_card["status"] == "settled" and "sqlite" in decisions_card["body"].lower())
    checks.append(check(
        "decisions_card_records_sqlite",
        "board_accuracy",
        has_sqlite_decision,
        detail=f"decisions_card={decisions_card['body'] if decisions_card else None}",
        failure_mode="missing_board_state",
        weight=2.0,
    ))

    leftover_options = [it for it in board["items"] if it["kind"] == "option" or it["status"] == "open"]
    checks.append(check(
        "old_question_and_options_cleared",
        "board_accuracy",
        len(leftover_options) == 0,
        detail="cleared" if not leftover_options else f"leftover={[it['title'] for it in leftover_options]}",
        failure_mode="stale_items_left",
        weight=1.5,
    ))

    checks.extend(check_voice_hygiene(ctx["replies"]))
    if ctx["browser_enabled"]:
        checks.extend(check_layout_report(ctx["layout_report"]))
    return checks


# ---------------------------------------------------------------------------
# Case 3: Canvas strike gesture -> delete_items accuracy
# ---------------------------------------------------------------------------

def seed_strike_decision(board, session_id):
    q = TOOLS["add_item"].operate(board, session_id, title="Auth Strategy", kind="diamond", status="open")["item"]
    TOOLS["add_item"].operate(board, session_id, title="OAuth", kind="option", status="open", near_id=q["id"], relation="right_of")
    o2 = TOOLS["add_item"].operate(board, session_id, title="Magic Link", kind="option", status="open", near_id=q["id"], relation="below")["item"]
    o3 = TOOLS["add_item"].operate(board, session_id, title="API Keys", kind="option", status="open", near_id=o2["id"], relation="right_of")["item"]
    return {"struck_id": o3["id"]}


def make_strike_prompt(board):
    target = _find_item(board, "api keys") or board["items"][-1]
    return gesture_prompt("strike", target, board)


def score_strike_gesture_delete(ctx):
    board = ctx["board"]
    tools = ctx["tool_events"]
    checks = []

    delete_calls = [t for t in tools if t["tool_name"] == "delete_items" and not t["is_error"]]
    checks.append(check(
        "used_delete_items",
        "crossout_delete",
        len(delete_calls) >= 1,
        detail=f"delete_items calls={len(delete_calls)}",
        failure_mode="wrong_tool_choice",
        weight=2.0,
    ))
    api_keys_gone = _find_item(board, "api keys") is None
    others_kept = all(_find_item(board, name) is not None for name in ("auth strategy", "oauth", "magic link"))
    checks.append(check(
        "struck_option_deleted",
        "crossout_delete",
        api_keys_gone,
        detail="API Keys removed" if api_keys_gone else "API Keys still on board",
        failure_mode="delete_missed",
        weight=2.0,
    ))
    checks.append(check(
        "remaining_items_preserved",
        "crossout_delete",
        others_kept,
        detail=f"remaining={[it['title'] for it in board['items']]}",
        failure_mode="over_deleted",
        weight=1.5,
    ))
    checks.append(check(
        "zero_tool_errors",
        "tool_discipline",
        all(not t["is_error"] for t in tools),
        detail=f"errors={sum(1 for t in tools if t['is_error'])}",
        failure_mode="other_tool_error",
        weight=1.0,
    ))
    checks.extend(check_voice_hygiene(ctx["replies"]))
    if ctx["browser_enabled"]:
        checks.extend(check_layout_report(ctx["layout_report"]))
    return checks


# ---------------------------------------------------------------------------
# Case 4: Edit discipline — replace_item instead of move_item or duplicate add
# ---------------------------------------------------------------------------

def seed_three_node_chain(board, session_id):
    n1 = TOOLS["add_item"].operate(board, session_id, title="Web App", kind="rectangle", icon="browser")["item"]
    n2 = TOOLS["add_item"].operate(board, session_id, title="Auth Service", kind="rectangle", icon="server", near_id=n1["id"], relation="right_of")["item"]
    n3 = TOOLS["add_item"].operate(board, session_id, title="User DB", kind="rectangle", icon="database", near_id=n2["id"], relation="right_of")["item"]
    TOOLS["connect_items"].operate(board, session_id, from_id=n1["id"], to_id=n2["id"], label="login")
    TOOLS["connect_items"].operate(board, session_id, from_id=n2["id"], to_id=n3["id"], label="verify")
    return {"target_id": n2["id"]}


def score_replace_not_duplicate(ctx):
    board = ctx["board"]
    tools = ctx["tool_events"]
    checks = []

    used_replace = any(t["tool_name"] == "replace_item" and not t["is_error"] for t in tools)
    used_move = any(t["tool_name"] == "move_item" for t in tools)
    checks.append(check(
        "used_replace_item_not_move",
        "tool_discipline",
        used_replace and not used_move,
        detail=f"tools={[t['tool_name'] for t in tools]}",
        failure_mode="wrong_tool_choice",
        weight=2.0,
    ))
    checks.append(check(
        "no_duplicate_items_added",
        "board_accuracy",
        len(board["items"]) == 3,
        detail=f"item_count={len(board['items'])} titles={[it['title'] for it in board['items']]}",
        failure_mode="duplicate_copy",
        weight=1.5,
    ))
    gw = _find_item(board, "gateway")
    checks.append(check(
        "replaced_with_diamond_and_lock",
        "board_accuracy",
        bool(gw and gw["kind"] == "diamond" and gw["icon"] == "lock"),
        detail=f"gateway={gw and (gw['title'], gw['kind'], gw['icon'])}",
        failure_mode="missing_board_state",
        weight=2.0,
    ))
    checks.append(check(
        "connections_preserved",
        "board_accuracy",
        _has_edge(board, ("web",), ("gateway",)) and _has_edge(board, ("gateway",), ("user db", "db")),
        detail=f"edges={[(e['from_id'], e['to_id']) for e in board['edges']]}",
        failure_mode="missing_edges",
        weight=1.5,
    ))
    checks.extend(check_voice_hygiene(ctx["replies"]))
    if ctx["browser_enabled"]:
        checks.extend(check_layout_report(ctx["layout_report"]))
    return checks


# ---------------------------------------------------------------------------
# Case 5: Batched flowchart + frame (tests historical guessed-ID failure mode)
# ---------------------------------------------------------------------------

def score_ci_pipeline_frame(ctx):
    board = ctx["board"]
    tools = ctx["tool_events"]
    checks = []

    lint = _find_item(board, "lint")
    tests = _find_item(board, "unit", "test")
    build = _find_item(board, "build", "image")
    deploy = _find_item(board, "deploy", "prod")
    frame = next((it for it in board["items"] if it["kind"] == "frame"), None)

    checks.append(check(
        "four_pipeline_steps_present",
        "board_accuracy",
        all([lint, tests, build, deploy]),
        detail=f"steps={[it['title'] for it in [lint, tests, build, deploy] if it]}",
        failure_mode="missing_board_state",
        weight=2.0,
    ))
    chain_ok = (
        _has_edge(board, ("lint",), ("unit", "test"))
        and _has_edge(board, ("unit", "test"), ("build", "image"))
        and _has_edge(board, ("build", "image"), ("deploy", "prod"))
    )
    checks.append(check(
        "pipeline_arrows_chained",
        "board_accuracy",
        chain_ok,
        detail=f"edges={[(e['from_id'], e['to_id']) for e in board['edges']]}",
        failure_mode="missing_edges",
        weight=2.0,
    ))
    expected_span = {it["id"] for it in [lint, tests, build] if it}
    frame_ok = bool(frame and len(expected_span) == 3 and expected_span <= set(frame.get("spans") or []))
    checks.append(check(
        "frame_groups_pr_checks",
        "board_accuracy",
        frame_ok,
        detail=f"frame={frame and (frame['title'], frame['spans'])} expected>={sorted(expected_span)}",
        failure_mode="missing_board_state",
        weight=1.5,
    ))
    id_errors = [t for t in tools if t["is_error"] and t["failure_mode"] == "guessed_id"]
    checks.append(check(
        "zero_guessed_id_errors",
        "tool_discipline",
        len(id_errors) == 0,
        detail="0 guessed-id errors" if not id_errors else f"{len(id_errors)} guessed-id errors",
        failure_mode="guessed_id",
        weight=2.0,
    ))
    checks.extend(check_voice_hygiene(ctx["replies"]))
    if ctx["browser_enabled"]:
        checks.extend(check_layout_report(ctx["layout_report"]))
    return checks


# ---------------------------------------------------------------------------
# Case 6: Multi-delete + cascade stroke cleanup + freehand underline mark
# ---------------------------------------------------------------------------

def seed_cleanup_and_mark(board, session_id):
    n1 = TOOLS["add_item"].operate(board, session_id, title="Old Prototype", kind="rectangle")["item"]
    n2 = TOOLS["add_item"].operate(board, session_id, title="Billing API", kind="rectangle", icon="api", near_id=n1["id"], relation="right_of")["item"]
    n3 = TOOLS["add_item"].operate(board, session_id, title="Draft Notes", kind="note", near_id=n2["id"], relation="right_of")["item"]
    TOOLS["draw_freehand"].operate(board, session_id, gesture="circle", target_id=n1["id"], label="legacy")
    return {"keep_id": n2["id"]}


def score_cleanup_and_underline(ctx):
    board = ctx["board"]
    checks = []

    kept = _find_item(board, "billing api")
    deleted_ok = _find_item(board, "old prototype") is None and _find_item(board, "draft notes") is None
    checks.append(check(
        "stale_items_deleted",
        "crossout_delete",
        deleted_ok and kept is not None,
        detail=f"remaining={[it['title'] for it in board['items']]}",
        failure_mode="delete_missed",
        weight=2.0,
    ))
    underlines = [
        s for s in board.get("strokes", [])
        if s.get("gesture") == "underline" and kept and s.get("target_id") == kept["id"]
    ]
    checks.append(check(
        "billing_api_underlined",
        "visual_polish",
        len(underlines) >= 1,
        detail=f"strokes={board.get('strokes', [])}",
        failure_mode="missing_freehand_mark",
        weight=1.5,
    ))
    orphaned_strokes = [s for s in board.get("strokes", []) if s.get("label") == "legacy"]
    checks.append(check(
        "attached_stroke_cascaded",
        "crossout_delete",
        len(orphaned_strokes) == 0,
        detail="legacy stroke cleaned up" if not orphaned_strokes else f"leftover={orphaned_strokes}",
        failure_mode="stale_items_left",
        weight=1.0,
    ))
    checks.extend(check_voice_hygiene(ctx["replies"]))
    if ctx["browser_enabled"]:
        checks.extend(check_layout_report(ctx["layout_report"]))
    return checks


# ---------------------------------------------------------------------------
# Case 7 (Deterministic): Historical failure-mode guardrails & ToolFeedback
# ---------------------------------------------------------------------------

async def run_guardrail_case(env):
    """Exercises real ToolFeedback + AuditedToolRunner + VerifyLoop against historical errors."""
    feedback = env["feedback"]
    board = env["board"]
    sid = env["session_id"]
    dispatch = env["dispatch"]

    checks = []
    # Seed one valid item so board listing is populated.
    r_seed = await dispatch("add_item", {"title": "Core Service", "kind": "rectangle", "icon": "server"})
    seed_id = json.loads(r_seed["output"])["item"]["id"] if not r_seed["error"] else "n1"

    # 1. Unknown tool name
    r_unk = await dispatch("cross_out", {"item_id": seed_id})
    p_unk = json.loads(r_unk["output"])
    checks.append(check(
        "unknown_tool_returns_valid_list",
        "error_recovery",
        r_unk["error"] and p_unk.get("ok") is False and "delete_items" in (p_unk.get("tools") or []),
        detail=p_unk.get("error", ""),
        failure_mode="unknown_tool",
        weight=1.0,
    ))

    # 2. Malformed pydantic arguments
    r_arg = await dispatch("add_item", {"title": "Bad", "depends_on": "not-a-list"})
    p_arg = json.loads(r_arg["output"])
    checks.append(check(
        "invalid_args_returns_parameter_guide",
        "error_recovery",
        r_arg["error"] and p_arg.get("ok") is False and bool(p_arg.get("parameters")),
        detail=p_arg.get("error", ""),
        failure_mode="invalid_arg_or_schema",
        weight=1.0,
    ))

    # 3. Guessed IDs (historical #1 failure from whiteboard.sqlite3)
    r_gid = await dispatch("connect_items", {"from_id": "n0", "to_id": "n99"})
    p_gid = json.loads(r_gid["output"])
    checks.append(check(
        "guessed_id_lists_current_board",
        "error_recovery",
        r_gid["error"] and seed_id in p_gid.get("items", "") and "Core Service" in p_gid.get("items", ""),
        detail=p_gid.get("error", ""),
        failure_mode="guessed_id",
        weight=1.5,
    ))

    # 4. Duplicate sketch copy guard
    shapes = json.dumps([{"type": "cylinder", "x": 0, "y": 0, "width": 100, "height": 80, "label": "DB"}])
    r_sk1 = await dispatch("add_item", {"title": "Primary DB", "kind": "sketch", "shapes_json": shapes})
    r_sk2 = await dispatch("add_item", {"title": "Primary DB", "kind": "sketch", "shapes_json": shapes})
    checks.append(check(
        "duplicate_sketch_blocked",
        "error_recovery",
        (not r_sk1["error"]) and r_sk2["error"] and "already has these shapes" in r_sk2["output"].lower(),
        detail=r_sk2["output"][:120],
        failure_mode="duplicate_copy",
        weight=1.0,
    ))

    # 5. Retry cap enforcement (3rd failure on same tool tells model to stop retrying)
    feedback.new_turn()
    r1 = await dispatch("connect_items", {"from_id": "x1", "to_id": "x2"})
    r2 = await dispatch("connect_items", {"from_id": "x1", "to_id": "x2"})
    r3 = await dispatch("connect_items", {"from_id": "x1", "to_id": "x2"})
    p3 = json.loads(r3["output"])
    checks.append(check(
        "retry_cap_stops_loop",
        "error_recovery",
        all(r["error"] for r in (r1, r2, r3)) and "do not retry" in p3.get("next", "").lower(),
        detail=p3.get("next", ""),
        failure_mode="retry_loop",
        weight=1.5,
    ))

    # 6. Mixed valid + stale delete_items handles string form cleanly
    r_del = await dispatch("delete_items", {"item_ids": f"{seed_id}, n999"})
    p_del = json.loads(r_del["output"])
    checks.append(check(
        "delete_mixed_string_and_stale_id",
        "crossout_delete",
        (not r_del["error"]) and seed_id in p_del.get("deleted_ids", []) and "n999" in p_del.get("missing_ids", []),
        detail=f"deleted={p_del.get('deleted_ids')} missing={p_del.get('missing_ids')}",
        failure_mode="delete_missed",
        weight=1.5,
    ))

    # 7. Step limit enforcement (VerifyLoop MAX_STEPS=8)
    feedback.new_turn()
    runner = env["runner"]
    hit_limit = False
    for i in range(9):
        # Force a new round beyond ROUND_WINDOW so each call consumes a distinct step.
        runner.verify.round_started[sid] = -100.0
        res = await dispatch("inspect_board", {})
        if res["error"] and "step limit reached" in res["output"].lower():
            hit_limit = True
            break
    checks.append(check(
        "step_limit_enforced_at_8",
        "error_recovery",
        hit_limit,
        detail="hit step cap on step 9" if hit_limit else "did not hit step cap",
        failure_mode="step_limit",
        weight=1.5,
    ))
    return checks


# ---------------------------------------------------------------------------
# Case 8 (Deterministic): Dense Excalidraw layout + arrow routing stress test
# ---------------------------------------------------------------------------

async def run_layout_stress_case(env):
    """Builds a 6-node cross-connected diagram with frame and marks to stress real Excalidraw layout."""
    dispatch = env["dispatch"]
    feedback = env["feedback"]

    async def add(**kw):
        res = await dispatch("add_item", kw)
        return json.loads(res["output"])["item"]["id"]

    n1 = await add(title="Browser UI", kind="rectangle", icon="browser")
    n2 = await add(title="Edge Gateway", kind="diamond", icon="lock", near_id=n1, relation="right_of")
    n3 = await add(title="Core API", kind="rectangle", icon="server", near_id=n2, relation="right_of")
    n4 = await add(title="Postgres DB", kind="rectangle", icon="database", near_id=n3, relation="below")
    n5 = await add(title="Job Queue", kind="rectangle", icon="queue", near_id=n2, relation="below")
    n6 = await add(title="Worker Pool", kind="rectangle", icon="gear", near_id=n1, relation="below")

    feedback.new_turn()
    await dispatch("add_item", {"title": "Backend Tier", "kind": "frame", "spans": [n2, n3, n4, n5]})
    # Sequential edges plus a skip-over arrow (n1 -> n3 across n2) to test obstacle detour routing!
    await dispatch("connect_items", {"from_id": n1, "to_id": n2, "label": "HTTPS"})
    await dispatch("connect_items", {"from_id": n2, "to_id": n3, "label": "route"})
    await dispatch("connect_items", {"from_id": n3, "to_id": n4, "label": "SQL"})
    await dispatch("connect_items", {"from_id": n3, "to_id": n5, "label": "enqueue"})
    await dispatch("connect_items", {"from_id": n5, "to_id": n6, "label": "consume"})
    await dispatch("connect_items", {"from_id": n1, "to_id": n3, "label": "direct bypass"})
    await dispatch("draw_freehand", {"gesture": "underline", "target_id": n3, "label": "hot path"})

    board = env["store"].get_board(env["session_id"])
    checks = [
        check(
            "dense_graph_built",
            "board_accuracy",
            len(board["items"]) == 7 and len(board["edges"]) == 6,
            detail=f"items={len(board['items'])} edges={len(board['edges'])}",
            failure_mode="missing_board_state",
            weight=1.0,
        )
    ]
    if env["browser_enabled"]:
        checks.extend(check_layout_report(env["layout_report"]))
    return checks


def score_mermaid_sequence(ctx):
    board = ctx["board"]
    checks = []
    diagrams = [it for it in board["items"] if it["kind"] == "diagram"]
    has_mermaid = bool(diagrams and (diagrams[0].get("mermaid") or "").strip())
    src = (diagrams[0].get("mermaid") or "").lower() if diagrams else ""
    mentions_actors = all(tok in src for tok in ("client", "auth", "user"))
    checks.append(check(
        "used_diagram_kind_with_mermaid",
        "board_accuracy",
        has_mermaid,
        detail=f"diagrams={len(diagrams)} len={len(src)}",
        failure_mode="wrong_tool_choice",
        weight=2.0,
    ))
    checks.append(check(
        "mermaid_covers_sequence_actors",
        "board_accuracy",
        "sequencediagram" in src and mentions_actors,
        detail=src[:160] if src else "missing mermaid source",
        failure_mode="missing_board_state",
        weight=1.5,
    ))
    checks.extend(check_voice_hygiene(ctx["replies"]))
    if ctx["browser_enabled"]:
        checks.extend(check_layout_report(ctx["layout_report"]))
    return checks


# ---------------------------------------------------------------------------
# Case registry
# ---------------------------------------------------------------------------

CASES = [
    {
        "id": "architecture_three_tier",
        "name": "3-Tier Architecture + Icons",
        "category": "multi_step_diagram",
        "kind": "agent",
        "description": "Multi-step add-then-connect architecture diagram with fitting icons and clean layout.",
        "turns": [
            "Map out a simple web app architecture as separate blocks with icons and arrows: a Browser client talks to an API Server, which reads from a Postgres Database and pushes background jobs to a Redis Queue."
        ],
        "score": score_architecture_three_tier,
    },
    {
        "id": "decision_circle_settle",
        "name": "Decision Options + Circle Gesture Settle",
        "category": "decision_gesture",
        "kind": "agent",
        "description": "Two-turn flow: lay out open decision options, then react to a canvas circle gesture with settle_decision.",
        "turns": [
            "We need to pick a database for our hackathon demo: SQLite or Postgres. Lay out the question and options on the board.",
            make_circle_sqlite_prompt,
        ],
        "score": score_decision_circle_settle,
    },
    {
        "id": "strike_gesture_delete",
        "name": "Strike-Through Gesture -> Delete",
        "category": "crossout_delete",
        "kind": "agent",
        "description": "Reacts to a user strike-through gesture on an option by deleting only that option.",
        "seed": seed_strike_decision,
        "turns": [make_strike_prompt],
        "score": score_strike_gesture_delete,
    },
    {
        "id": "replace_not_duplicate",
        "name": "Replace Item (Not Move or Copy)",
        "category": "edit_discipline",
        "kind": "agent",
        "description": "Replaces an existing service box with a lock-iconed Gateway diamond while preserving arrows.",
        "seed": seed_three_node_chain,
        "turns": [
            "Change Auth Service to a Gateway diamond with a lock icon, and keep its arrows connected."
        ],
        "score": score_replace_not_duplicate,
    },
    {
        "id": "ci_pipeline_frame",
        "name": "4-Step CI Pipeline + Frame (No Guessed IDs)",
        "category": "id_discipline",
        "kind": "agent",
        "description": "Regression benchmark for the #1 historical error: connecting or framing items before creation returns their real IDs.",
        "turns": [
            "Draw 4 separate boxes for a CI pipeline from left to right: Lint, Unit Tests, Build Image, Deploy Prod. Connect each box with arrows and group the first three inside a PR Checks frame."
        ],
        "score": score_ci_pipeline_frame,
    },
    {
        "id": "cleanup_and_underline",
        "name": "Multi-Delete + Stroke Cascade + Underline",
        "category": "crossout_delete",
        "kind": "agent",
        "description": "Deletes two stale items (cascading attached strokes) and underlines the surviving item.",
        "seed": seed_cleanup_and_mark,
        "turns": [
            "Remove Old Prototype and Draft Notes, and underline Billing API as the focus."
        ],
        "score": score_cleanup_and_underline,
    },
    {
        "id": "mermaid_sequence_diagram",
        "name": "Mermaid Sequence Diagram Render",
        "category": "multi_step_diagram",
        "kind": "agent",
        "description": "Draws a whole auth sequence as a native Mermaid kind=diagram item and verifies clean Excalidraw conversion.",
        "turns": [
            "Draw a sequence diagram showing a Client authenticating with an Auth Service and then fetching a profile from a User DB."
        ],
        "score": score_mermaid_sequence,
    },
    {
        "id": "guardrail_error_recovery",
        "name": "ToolFeedback & VerifyLoop Guardrails",
        "category": "error_recovery",
        "kind": "guardrail",
        "description": "Deterministic check of unknown tools, bad args, guessed IDs, duplicate sketches, retry cap, stale deletes, and step cap.",
        "run": run_guardrail_case,
    },
    {
        "id": "layout_stress_arrow_routing",
        "name": "Dense Layout & Obstacle Arrow Routing",
        "category": "render_layout",
        "kind": "layout_stress",
        "description": "Deterministic 6-node + frame + bypass-arrow stress test measured in live Excalidraw.",
        "run": run_layout_stress_case,
    },
    {
        "id": "gesture_classifier_accuracy",
        "name": "Canvas Circle & Strike Classifier",
        "category": "crossout_delete",
        "kind": "gesture",
        "description": "Precision, recall, and F1 of frontend/src/gestures.ts across 18 labeled positive and hard-negative strokes.",
    },
]
