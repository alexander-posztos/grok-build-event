"""replace_item swaps an item for a fresh one in a single write, keeping its id and spot."""

from livekit.agents import function_tool

from backend.board import (
    SPAN_KINDS,
    VALID_KINDS,
    VALID_STATUSES,
    BoardError,
    normalize_text,
    parse_shapes_json,
    validate_icon,
    validate_mermaid,
    validate_shapes,
)


def operate(
    board,
    session_id,
    item_id,
    title,
    kind="rectangle",
    body="",
    status="assumed",
    recommendation="",
    flip_condition="",
    shapes=None,
    near_id="",
    relation="",
    between=None,
    keep_connections=True,
    icon="",
    mermaid="",
):
    """Every field the call leaves out goes back to its default, as on a new item.

    The id stays, so the canvas keeps the spot the user left it at, frames keep
    spanning it and arrows keep pointing at it unless keep_connections is false.
    Marks drawn on the old item go with it. Everything is checked first, then written in one transaction.
    """
    board.require_session(session_id)
    old = board.resolve_item(session_id, item_id)
    if not title or not title.strip():
        raise BoardError("title is required")
    kind = "rectangle" if kind == "card" else (kind or "rectangle")
    if kind not in VALID_KINDS:
        raise BoardError(f"kind must be one of {sorted(VALID_KINDS)}")
    if SPAN_KINDS & {kind, old["kind"]}:
        raise BoardError("Lines and frames follow the items they span. Delete and add them instead.")
    if status not in VALID_STATUSES:
        raise BoardError(f"status must be one of {sorted(VALID_STATUSES)}")
    if kind == "sketch":
        shapes = validate_shapes(shapes)
    elif shapes:
        raise BoardError('shapes are only allowed with kind="sketch"')
    mermaid = validate_mermaid(mermaid, kind)
    icon = validate_icon(icon, kind)
    placement = board.resolve_placement(session_id, near_id, relation, between)
    fields = {
        "title": title.strip(),
        "kind": kind,
        "body": normalize_text(body, kind),
        "status": status,
        "recommendation": recommendation.strip(),
        "flip_condition": flip_condition.strip(),
        "flag_reason": "",
        "shapes": shapes or [],
        "icon": icon,
        "mermaid": mermaid,
    }
    if placement:
        fields["placement"] = board.stamp_placement(old, placement)
    if all(old[key] == value for key, value in fields.items()) and keep_connections:
        raise BoardError(
            "No change. The replacement matches the item. Inspect it before retrying.",
            notice="Nothing changed. That already matches the item.",
        )

    marks, removed_edges = board.store.replace_item(session_id, old["id"], fields, drop_edges=not keep_connections)
    item = board.store.get_item(session_id, old["id"])
    return {"item": item, "replaced": old["title"], "removed_marks": marks, "removed_edges": removed_edges}


def summarize(result):
    it = result["item"]
    return f"Replaced {it['id']} ({result['replaced']}) with {it['kind']}: {it['title']}"


def build(runner, session_id):
    @function_tool
    async def replace_item(
        item_id: str,
        title: str,
        kind: str = "rectangle",
        body: str = "",
        status: str = "assumed",
        recommendation: str = "",
        flip_condition: str = "",
        shapes_json: str = "",
        near_id: str = "",
        relation: str = "",
        between: list[str] | None = None,
        keep_connections: bool = True,
        icon: str = "",
        mermaid: str = "",
    ) -> dict:
        """Replace an item with a fresh one in one call. Use it whenever the
        user wants something changed, fixed, or redrawn as something else,
        instead of moving it or patching it field by field.

        The new item takes the old one's place and id. Fields work as in
        add_item, and anything left out starts fresh. Pass near_id with
        relation, or between, to also put it somewhere else. Arrows to and
        from it stay unless keep_connections is false. Lines and frames
        cannot be replaced; delete and add those.
        """
        args = {
            "item_id": item_id,
            "title": title,
            "kind": kind,
            "body": body,
            "status": status,
            "recommendation": recommendation,
            "flip_condition": flip_condition,
            "shapes_json": shapes_json,
            "near_id": near_id,
            "relation": relation,
            "between": between or [],
            "keep_connections": keep_connections,
            "icon": icon,
            "mermaid": mermaid,
        }

        def _call():
            call_args = {k: v for k, v in args.items() if k != "shapes_json"}
            return operate(runner.board, session_id, shapes=parse_shapes_json(shapes_json) or None, **call_args)

        return await runner.run(session_id, "replace_item", args, _call)

    return replace_item
