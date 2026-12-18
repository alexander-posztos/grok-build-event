"""inspect_board returns a compact read of the whole board and the user's selection."""

from livekit.agents import function_tool

from backend.board import BoardError, fill_name


def operate(board, session_id):
    state = board.store.get_board(session_id)
    if not state:
        raise BoardError(f"Unknown session: {session_id}")
    compact_items = [
        {
            "id": it["id"],
            "title": it["title"],
            "body": it["body"],
            "kind": it["kind"],
            "status": it["status"],
            "recommendation": it["recommendation"],
            "flip_condition": it["flip_condition"],
            "flag_reason": it["flag_reason"],
            "spans": it["spans"],
            **({"shapes": it["shapes"]} if it["kind"] == "sketch" else {}),
            **({"mermaid": it["mermaid"]} if it["kind"] == "diagram" else {}),
            **({"icon": it["icon"]} if it["icon"] else {}),
            **({"fill": fill_name(it["fill"])} if it["fill"] else {}),
        }
        for it in state["items"]
    ]
    compact_edges = [
        {
            "from": e["from_id"],
            "to": e["to_id"],
            "label": e["label"],
            "is_dependency": e["is_dependency"],
        }
        for e in state["edges"]
    ]
    # Only arrows still on the board count as selected.
    pairs = {(e["from"], e["to"]) for e in compact_edges}
    selected_edges = [e for e in state["session"]["selected_edges"] if (e.get("from"), e.get("to")) in pairs]
    return {
        "session_id": session_id,
        "selected_ids": state["session"]["selected_ids"],
        "selected_edges": selected_edges,
        "items": compact_items,
        "edges": compact_edges,
        "strokes": [
            {k: s[k] for k in ("id", "gesture", "target_id", "label")} for s in state["strokes"]
        ],
    }


def summarize(result):
    edges = [f"{e['from']}->{e['to']}" for e in result["selected_edges"]]
    return f"Inspected {len(result['items'])} items, selection={result['selected_ids'] + edges}"


def build(runner, session_id):
    @function_tool
    async def inspect_board() -> dict:
        """Read all items, freehand strokes, arrows, and what the user has selected: ids in selected_ids, arrows in selected_edges as {from, to}."""
        return await runner.run(
            session_id,
            "inspect_board",
            {},
            lambda: operate(runner.board, session_id),
        )

    return inspect_board
