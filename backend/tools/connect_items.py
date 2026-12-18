"""connect_items draws an arrow between two items, a dependency unless told otherwise."""

from livekit.agents import function_tool

from backend.board import BoardError


def operate(board, session_id, from_id, to_id, label="", is_dependency=True):
    board.require_session(session_id)
    source = board.resolve_item(session_id, from_id, role="from_id")
    target = board.resolve_item(session_id, to_id, role="to_id")
    if source["id"] == target["id"]:
        raise BoardError(
            "from_id and to_id must be different items. Do not redraw the sketch.",
            notice="Choose two separate items to connect.",
        )

    # Retries after a transient failure should not pile up duplicate arrows.
    for edge in board.store.list_edges(session_id):
        if edge["from_id"] == source["id"] and edge["to_id"] == target["id"]:
            return {
                "edge": edge,
                "message": f"Already connected {source['id']} -> {target['id']}",
            }

    edge = board.store.add_edge(
        session_id,
        from_id=source["id"],
        to_id=target["id"],
        label=label.strip(),
        is_dependency=is_dependency,
    )
    return {
        "edge": edge,
        "message": (
            f"Connected {source['id']} ({source['title']}) -> "
            f"{target['id']} ({target['title']})"
        ),
    }


def summarize(result):
    e = result["edge"]
    return result.get("message") or f"Connected {e['from_id']} -> {e['to_id']}"


def build(runner, session_id):
    @function_tool
    async def connect_items(
        from_id: str,
        to_id: str,
        label: str = "",
        is_dependency: bool = True,
    ) -> dict:
        """Connect two whiteboard items with an arrow. Set is_dependency=True when to_id depends on from_id.

        from_id and to_id must be real item ids (n1, n2, ...) returned by
        add_item or inspect_board, never invented ids or titles.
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
