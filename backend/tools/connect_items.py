"""connect_items draws an arrow between two items, a dependency unless told otherwise, or relabels an existing one."""

from livekit.agents import function_tool

from backend.board import SPAN_KINDS, BoardError, edge_ref


def operate(board, session_id, from_id, to_id, label="", is_dependency=True):
    board.require_session(session_id)
    source = board.resolve_item(session_id, from_id, role="from_id")
    target = board.resolve_item(session_id, to_id, role="to_id")
    if source["kind"] in SPAN_KINDS or target["kind"] in SPAN_KINDS:
        listing = "; ".join(f"{it['id']}: {it['title']}" for it in board.store.list_items(session_id))
        raise BoardError(
            f"Arrows connect shapes or text, not lines or frames. Nothing was changed. "
            f"Use a shape or text id (current board: {listing})."
        )
    if source["id"] == target["id"]:
        raise BoardError(
            "from_id and to_id must be different items. Do not redraw the sketch.",
            notice="Choose two separate items to connect.",
        )
    label = label.strip()
    pair = f"{source['id']} -> {target['id']}"

    # Retries after a transient failure should not pile up duplicate arrows,
    # and a new label on an existing arrow relabels it.
    for edge in board.store.list_edges(session_id):
        if edge["from_id"] == source["id"] and edge["to_id"] == target["id"]:
            if label and label != edge["label"]:
                board.store.relabel_edges(session_id, source["id"], target["id"], label)
                return {"edge": edge_ref({**edge, "label": label}), "message": f"Relabelled {pair}: {label}"}
            return {"edge": edge_ref(edge), "message": f"Already connected {pair}"}

    edge = board.store.add_edge(
        session_id,
        from_id=source["id"],
        to_id=target["id"],
        label=label,
        is_dependency=is_dependency,
    )
    return {
        "edge": edge_ref(edge),
        "message": f"Connected {source['id']} ({source['title']}) -> {target['id']} ({target['title']})",
    }


def summarize(result):
    return result["message"]


def build(runner, session_id):
    @function_tool
    async def connect_items(
        from_id: str,
        to_id: str,
        label: str = "",
        is_dependency: bool = True,
    ) -> dict:
        """Connect two whiteboard items with an arrow. Set is_dependency=True when to_id depends on from_id.

        from_id and to_id must be real item ids (n1, n2, ...) returned by an
        earlier add_item or inspect_board result in this conversation, never
        invented ids or titles. Arrows connect
        shapes or text, never lines or frames. Arrows are named by these two
        ids. To relabel an existing arrow, call this again with the same
        from_id and to_id and the new label. To remove an arrow, use
        disconnect_items.
        """
        args = {
            "from_id": from_id,
            "to_id": to_id,
            "label": label,
            "is_dependency": is_dependency,
        }
        return await runner.run(
            session_id,
            "connect_items",
            args,
            lambda: operate(runner.board, session_id, **args),
        )

    return connect_items
