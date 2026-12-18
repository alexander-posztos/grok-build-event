"""inspect_board returns a compact read of the whole board and the user's selection."""

from livekit.agents import function_tool

from backend.board import BoardError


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
    return {
        "session_id": session_id,
        "selected_ids": state["session"]["selected_ids"],
        "items": compact_items,
        "edges": compact_edges,
        "strokes": [
            {k: s[k] for k in ("id", "gesture", "target_id", "label")} for s in state["strokes"]
        ],
    }


def summarize(result):
    return f"Inspected {len(result['items'])} items, selection={result['selected_ids']}"


def build(runner, session_id):
    @function_tool
    async def inspect_board() -> dict:
        """Read all items, freehand strokes, dependency edges, and the user's selected IDs."""
        return await runner.run(
            session_id,
            "inspect_board",
            {},
            lambda: operate(runner.board, session_id),
        )

    return inspect_board
