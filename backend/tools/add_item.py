"""add_item places one new item, with its placement, spans and dependency arrows."""

from livekit.agents import function_tool

from backend.board import (
    edge_ref,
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
    title,
    body="",
    kind="rectangle",
    status="assumed",
    recommendation="",
    flip_condition="",
    near_id="",
    depends_on=None,
    shapes=None,
    spans=None,
    relation="",
    between=None,
    icon="",
    mermaid="",
):
    board.require_session(session_id)
    if not title or not title.strip():
        raise BoardError("title is required")
    if status not in VALID_STATUSES:
        raise BoardError(f"status must be one of {sorted(VALID_STATUSES)}")
    # "card" is the old name for a rectangle. Boards stored before the rename still use it.
    if kind == "card":
        kind = "rectangle"
    if kind not in VALID_KINDS:
        raise BoardError(f"kind must be one of {sorted(VALID_KINDS)}")

    if kind == "sketch":
        shapes = validate_shapes(shapes)
    elif shapes:
        raise BoardError('shapes are only allowed with kind="sketch"')
    mermaid = validate_mermaid(mermaid, kind)
    icon = validate_icon(icon, kind)
    spans = board.resolve_spans(session_id, kind, spans)
    placement = board.resolve_placement(session_id, near_id, relation, between)
    if placement and spans:
        raise BoardError("A line or frame follows the items it spans and cannot be placed")

    dep_items = [
        board.resolve_item(session_id, dep_id, role="depends_on id")
        for dep_id in (depends_on or [])
    ]

    item = board.store.add_item(
        session_id=session_id,
        title=title.strip(),
        body=normalize_text(body, kind),
        kind=kind,
        status=status,
        recommendation=recommendation.strip(),
        flip_condition=flip_condition.strip(),
        near_id=near_id.strip(),
        shapes=shapes or [],
        spans=spans,
        placement=placement,
        icon=icon,
        mermaid=mermaid,
    )

    edges = [
        edge_ref(board.store.add_edge(session_id, from_id=dep["id"], to_id=item["id"], label="depends on"))
        for dep in dep_items
    ]
    return {"item": item, "edges": edges}


def summarize(result):
    it = result["item"]
    return f"Added {it['id']} ({it['status']}): {it['title']}"


def build(runner, session_id):
    @function_tool
    async def add_item(
        title: str,
        body: str = "",
        kind: str = "rectangle",
        status: str = "assumed",
        recommendation: str = "",
        flip_condition: str = "",
        near_id: str = "",
        depends_on: list[str] | None = None,
        shapes_json: str = "",
        spans: list[str] | None = None,
        allow_duplicate: bool = False,
        relation: str = "",
        between: list[str] | None = None,
        icon: str = "",
        mermaid: str = "",
    ) -> dict:
        """Add one item to the whiteboard. Every shape is its own item: "two
        circles" is two calls with kind="ellipse", never one item describing both.
        Keep the title to one to four words and let the shape and icon carry it.

        icon draws a built-in symbol on a rectangle, ellipse, diamond, note,
        or option: database, server, user, cloud, browser, mobile, check,
        warning, lock, api, queue, clock, gear, or doc. Give every block a
        fitting icon, such as database for storage, server for a backend,
        check for tests, user for a person or role.

        kind is rectangle, ellipse, or diamond (a shape holding the title and
        body), text or bullet_list (written on the board without a box), note
        (a sticky note), option (one choice of an open decision, drawn with a
        sketched symbol picked from its name), line, frame, diagram, or sketch.
        Generic shape titles like "Circle 1" stay in the list. Put such a name
        in body as well only if the user explicitly wants it on the shape.

        Use status="assumed" for low-stakes AI defaults, status="open" for
        decisions needing the user, or status="settled" for confirmed choices.

        To position the item, pass between=[id_a, id_b] to put it between two
        items, or near_id with relation left_of, right_of, above, or below.
        Neighbors move aside to make room.

        For kind="bullet_list", put one entry per line in body.
        For kind="frame", add the items first, then pass their ids in spans.
        The title is the frame's name. For kind="line", spans holds the two
        item ids the line runs between, or stays empty for a free divider.
        Use connect_items instead when one item depends on the other.
        Use kind="diagram" for anything with nodes and edges or a sequence
        the user wants to see as one picture: a flow, a sequence, a state
        machine, classes, tables and their relations, a schedule, a 2x2
        matrix, or a timeline. mermaid is required and holds its Mermaid
        source, starting with flowchart, sequenceDiagram, classDiagram,
        erDiagram, stateDiagram-v2, gantt, quadrantChart, or timeline. The
        board lays it out, so never give coordinates. Its title is never drawn.
        Use kind="sketch" only for pictures, such as a cylinder, a stick figure
        or a rough map.
        For kind="sketch", shapes_json is required (never describe a drawing
        in text): a JSON array of real editable Excalidraw shapes:
        {"type":"rectangle"|"ellipse"|"diamond"|"cylinder","x":0,"y":0,"width":120,"height":80,"label":"optional"},
        {"type":"arrow"|"line","x1":0,"y1":0,"x2":100,"y2":0,"label":"optional"},
        {"type":"text","x":0,"y":0,"text":"..."}. Coordinates are local to
        the sketch and start at 0,0. A sketch shows only its shapes' labels
        and text shapes. Its title and body are never drawn.
        Use label for meaningful names, omit generic shape names and numbers.
        Set show_label=true if the user explicitly requests a generic label.
        Set allow_duplicate only when the user explicitly wants another identical sketch.
        """
        args = {
            "title": title,
            "body": body,
            "kind": kind,
            "status": status,
            "recommendation": recommendation,
            "flip_condition": flip_condition,
            "near_id": near_id,
            "depends_on": depends_on or [],
            "shapes_json": shapes_json,
            "spans": spans or [],
            "allow_duplicate": allow_duplicate,
            "relation": relation,
            "between": between or [],
            "icon": icon,
            "mermaid": mermaid,
        }

        # A failed add shifts every id the agent might have guessed for later items, so say so.
        def _call():
            try:
                return _add()
            except BoardError as exc:
                reason = f"{str(exc).rstrip('.')}. Later calls must not assume this item's id."
                raise BoardError(reason, notice=exc.notice) from exc

        def _add():
            shapes = parse_shapes_json(shapes_json)
            if kind == "sketch" and shapes and not allow_duplicate:
                # A copy repeats the shapes, the placement and the title. Different things
                # drawn with the same shapes are not copies.
                key = (shapes, near_id.strip(), "between" if between else relation.strip(), title.strip().casefold())
                for item in runner.store.list_items(session_id):
                    if key == (
                        item["shapes"], item["near_id"], item["placement"].get("relation", ""), item["title"].casefold()
                    ):
                        raise BoardError(
                            f"Sketch {item['id']} already has these shapes. Do not copy it to make an edit.",
                            notice="That drawing is already on the board.",
                        )
            call_args = {k: v for k, v in args.items() if k not in {"shapes_json", "allow_duplicate"}}
            return operate(runner.board, session_id, shapes=shapes or None, **call_args)

        return await runner.run(session_id, "add_item", args, _call)

    return add_item
