"""strike_item crosses out an item and flags everything downstream of it."""

from collections import deque

from livekit.agents import function_tool

from backend.board import BoardError


def operate(board, session_id, item_id, reason=""):
    """Strike an item and propagate flagged state to downstream dependency nodes."""
    board.require_session(session_id)
    target = board.resolve_item(session_id, item_id)
    item_id = target["id"]
    if target["status"] == "struck":
        raise BoardError("Item already crossed out.", notice="That item is already crossed out.")

    strike_reason = reason.strip() or f"Crossed out {item_id}"
    struck = board.store.update_item(
        session_id,
        item_id,
        status="struck",
        flag_reason=strike_reason,
    )

    edges = board.store.list_edges(session_id)
    adjacency = {}
    for edge in edges:
        if edge["is_dependency"]:
            adjacency.setdefault(edge["from_id"], []).append(edge["to_id"])

    flagged = []
    visited = {item_id}
    queue = deque([item_id])
    while queue:
        current = queue.popleft()
        for child_id in adjacency.get(current, []):
            if child_id in visited:
                continue
            visited.add(child_id)
            queue.append(child_id)
            child = board.store.get_item(session_id, child_id)
            if child and child["status"] != "struck":
                updated_child = board.store.update_item(
                    session_id,
                    child_id,
                    status="flagged",
                    flag_reason=f"Depends on crossed-out {item_id} ({target['title']})",
                )
                flagged.append(updated_child)

    all_items = board.store.list_items(session_id)
    untouched_ids = [
        it["id"]
        for it in all_items
        if it["id"] != item_id and all(f["id"] != it["id"] for f in flagged)
    ]
    return {
        "struck": struck,
        "flagged_dependents": flagged,
        "untouched_ids": untouched_ids,
    }


def summarize(result):
    flagged = ", ".join(f["id"] for f in result["flagged_dependents"]) or "none"
    return f"Struck {result['struck']['id']}; flagged {flagged}"


def build(runner, session_id):
    @function_tool
    async def strike_item(item_id: str, intent: str, reason: str = "") -> dict:
        """Cross out an item and flag every downstream item that depends on it.

        Set intent to the user's goal: "reject" or "cross_out". This leaves the
        drawing visible. Never substitute this for deleting, clearing or editing.
        """
        args = {"item_id": item_id, "intent": intent, "reason": reason}

        def _call():
            if intent not in {"reject", "cross_out"}:
                raise BoardError(
                    "Crossing out leaves the item visible. It cannot erase or edit it.",
                    notice="Crossing out keeps drawings visible. The board is unchanged.",
                )
            return operate(runner.board, session_id, item_id, reason=reason)

        return await runner.run(
            session_id,
            "strike_item",
            args,
            _call,
        )

    return strike_item
