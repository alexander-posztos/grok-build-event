"""delete_items removes items with their arrows, the lines that ran to them, and emptied frames."""

from livekit.agents import function_tool

from backend.board import BoardError


def operate(board, session_id, item_ids):
    """Frames drop the deleted items and go away with their last one."""
    board.require_session(session_id)
    if not item_ids:
        raise BoardError("item_ids is required")
    # Resolve everything first, so an unknown id leaves the board untouched.
    doomed = {board.resolve_item(session_id, ref)["id"] for ref in item_ids}
    deleted = set(doomed)
    shrunk = {}
    for item in board.store.list_items(session_id):
        if item["id"] in deleted or not doomed.intersection(item["spans"]):
            continue
        left = [i for i in item["spans"] if i not in doomed]
        if item["kind"] == "line" or not left:
            deleted.add(item["id"])
        else:
            shrunk[item["id"]] = left
    for frame_id, spans in shrunk.items():
        board.store.update_item(session_id, frame_id, spans=spans)
    ordered = [it["id"] for it in board.store.list_items(session_id) if it["id"] in deleted]
    removed_edges = board.store.delete_items(session_id, ordered)
    selected = board.store.get_session(session_id)["selected_ids"]
    if deleted.intersection(selected):
        board.store.set_selection(session_id, [i for i in selected if i not in deleted])
    return {"deleted_ids": ordered, "removed_edges": removed_edges}


def summarize(result):
    edges = result["removed_edges"]
    return f"Deleted {', '.join(result['deleted_ids'])}; removed {edges} connection{'s' if edges != 1 else ''}"


def build(runner, session_id):
    @function_tool
    async def delete_items(item_ids: list[str]) -> dict:
        """Remove one or more items from the whiteboard, with the arrows attached to them.

        Use it when the user wants something gone or redrawn. Use strike_item
        instead when they reject an idea that should stay visible, crossed out.
        item_ids must be real ids (n1, n2, ...) from add_item or inspect_board.
        """
        args = {"item_ids": item_ids}
        return await runner.run(
            session_id,
            "delete_items",
            args,
            lambda: operate(runner.board, session_id, item_ids),
        )

    return delete_items
