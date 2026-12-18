"""disconnect_items removes the arrow between two items and leaves both items on the board."""

from livekit.agents import function_tool

from backend.board import BoardError, edge_listing


def operate(board, session_id, from_id, to_id):
    session = board.require_session(session_id)
    arrows = lambda: f"Current arrows: {edge_listing(board.store.list_edges(session_id))}."
    try:
        source = board.resolve_item(session_id, from_id, role="from_id")
        target = board.resolve_item(session_id, to_id, role="to_id")
    except BoardError as exc:
        raise BoardError(f"{exc} {arrows()}") from exc
    if not board.store.delete_edges(session_id, source["id"], target["id"]):
        raise BoardError(f"No arrow from {source['id']} to {target['id']}. Nothing was changed. {arrows()}")
    # A removed arrow stops being selected, so redrawing it later starts unselected.
    pair = {"from": source["id"], "to": target["id"]}
    if pair in session["selected_edges"]:
        kept = [e for e in session["selected_edges"] if e != pair]
        board.store.set_selection(session_id, session["selected_ids"], kept)
    return pair


def summarize(result):
    return f"Disconnected {result['from']} -> {result['to']}"


def build(runner, session_id):
    @function_tool
    async def disconnect_items(from_id: str, to_id: str) -> dict:
        """Remove the arrow from from_id to to_id. Both items stay on the board.

        An arrow is named by its two item ids (n1, n2, ...), as listed in
        inspect_board edges or selected_edges. To change an arrow's label
        instead, call connect_items with the same ids and the new label.
        """
        args = {"from_id": from_id, "to_id": to_id}
        return await runner.run(
            session_id,
            "disconnect_items",
            args,
            lambda: operate(runner.board, session_id, **args),
        )

    return disconnect_items
