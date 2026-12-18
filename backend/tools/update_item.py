"""update_item changes an item's text, status, kind, fill, sketch shapes, diagram source or spans in place."""

from livekit.agents import function_tool

from backend.board import (
    FILL_KINDS,
    SPAN_KINDS,
    VALID_KINDS,
    VALID_STATUSES,
    BoardError,
    normalize_text,
    parse_shapes_json,
    validate_fill,
    validate_mermaid,
    validate_shapes,
)


def operate(
    board,
    session_id,
    item_id,
    title=None,
    body=None,
    status=None,
    recommendation=None,
    flip_condition=None,
    shapes=None,
    spans=None,
    kind=None,
    mermaid=None,
    fill=None,
):
    board.require_session(session_id)
    existing = board.resolve_item(session_id, item_id)
    item_id = existing["id"]
    if status is not None and status != "":
        if status not in VALID_STATUSES:
            raise BoardError(f"status must be one of {sorted(VALID_STATUSES)}")

    fields = {}
    # Shape kinds swap freely. Lines and frames follow their spans, so they keep their kind.
    new_kind = existing["kind"]
    if kind:
        new_kind = "rectangle" if kind == "card" else kind
        if new_kind not in VALID_KINDS:
            raise BoardError(f"kind must be one of {sorted(VALID_KINDS)}")
        if new_kind != existing["kind"]:
            if SPAN_KINDS & {new_kind, existing["kind"]}:
                raise BoardError("Lines and frames cannot change kind, and nothing can become one. Delete and add it instead.")
            if new_kind == "sketch" and shapes is None:
                raise BoardError("Turning an item into a sketch needs shapes_json")
            if new_kind == "diagram" and not mermaid:
                raise BoardError("Turning an item into a diagram needs mermaid")
            fields["kind"] = new_kind
            if existing["kind"] == "sketch":
                fields["shapes"] = []
            if existing["kind"] == "diagram":
                fields["mermaid"] = ""
            if new_kind not in FILL_KINDS:
                fields["fill"] = ""
    if title and title.strip():
        fields["title"] = title.strip()
    if body is not None and body != "":
        fields["body"] = normalize_text(body, new_kind)
    if status:
        fields["status"] = status
        if status in {"settled", "assumed", "open"}:
            fields["flag_reason"] = ""
    if recommendation is not None and recommendation != "":
        fields["recommendation"] = recommendation.strip()
    if flip_condition is not None and flip_condition != "":
        fields["flip_condition"] = flip_condition.strip()
    if shapes is not None:
        if new_kind != "sketch":
            raise BoardError('shapes are only allowed with kind="sketch"')
        fields["shapes"] = validate_shapes(shapes)
    # A new source redraws the diagram where it stands.
    if mermaid:
        fields["mermaid"] = validate_mermaid(mermaid, new_kind)
    # "none" clears the fill, which brings back the status fill.
    if fill:
        fields["fill"] = validate_fill(fill, new_kind, allow_none=True)
    # Replaces the whole list, so a frame can take in items added after it.
    if spans is not None:
        fields["spans"] = board.resolve_spans(session_id, existing["kind"], spans, own_id=item_id)

    if all(existing[key] == value for key, value in fields.items()):
        raise BoardError(
            "No change. These values already match the item. Inspect it before retrying.",
            notice="Nothing changed. Those values already match the item.",
        )
    updated = board.store.update_item(session_id, item_id, **fields)
    return {"item": updated}


def summarize(result):
    it = result["item"]
    return f"Updated {it['id']} ({it['status']}): {it['title']}"


def build(runner, session_id):
    @function_tool
    async def update_item(
        item_id: str,
        title: str = "",
        body: str = "",
        status: str = "",
        recommendation: str = "",
        flip_condition: str = "",
        spans: list[str] | None = None,
        kind: str = "",
        shapes_json: str = "",
        mermaid: str = "",
        fill: str = "",
    ) -> dict:
        """Update an item's text, status, kind, fill, shapes_json, mermaid, or spans in place.

        item_id must be a real id returned by an earlier add_item or inspect_board result in this conversation.
        kind switches between rectangle, ellipse, diamond, text, bullet_list, note, sketch (needs shapes_json), or diagram (needs mermaid).
        For a frame or line, spans replaces its full id list.
        fill recolours as in add_item, "none" clears it. Only on request or to group items, never for status.
        """
        args = {
            "item_id": item_id,
            "title": title,
            "body": body,
            "status": status,
            "recommendation": recommendation,
            "flip_condition": flip_condition,
            "spans": spans or [],
            "kind": kind,
            "shapes_json": shapes_json,
            "mermaid": mermaid,
            "fill": fill,
        }
        return await runner.run(
            session_id,
            "update_item",
            args,
            lambda: operate(
                runner.board,
                session_id,
                item_id,
                title=title or None,
                body=body if body != "" else None,
                status=status or None,
                recommendation=recommendation if recommendation != "" else None,
                flip_condition=flip_condition if flip_condition != "" else None,
                spans=spans or None,
                kind=kind or None,
                shapes=parse_shapes_json(shapes_json) if shapes_json.strip() else None,
                mermaid=mermaid or None,
                fill=fill or None,
            ),
        )

    return update_item
