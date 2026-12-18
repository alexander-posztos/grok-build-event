"""Board operations, sketch shape validation, cross-out dependency ripple, and Markdown export."""

import json
import math
import re
from collections import deque

VALID_STATUSES = {"assumed", "open", "settled", "struck", "flagged"}
VALID_KINDS = {"rectangle", "ellipse", "diamond", "text", "bullet_list", "note", "line", "frame", "sketch"}
# A frame is drawn around the items it spans, a line runs between two of them.
SPAN_KINDS = {"line", "frame"}
# Where a new item goes relative to one existing item. "between" takes two.
RELATIONS = {"left_of", "right_of", "above", "below"}

# Primitive sketch shapes the frontend turns into native Excalidraw elements.
# Boxes take x/y/width/height, connectors take x1/y1/x2/y2, text takes x/y/text.
BOX_TYPES = {"rectangle", "ellipse", "diamond", "cylinder"}
CONNECTOR_TYPES = {"arrow", "line"}
SHAPE_TYPES = BOX_TYPES | CONNECTOR_TYPES | {"text"}

SHAPES_HELP = (
    'Each shape is an object with a "type" of rectangle, ellipse, diamond, cylinder, arrow, line, or text. '
    "Boxes need numeric x, y, width, height and may carry a label. "
    "Arrows and lines need numeric x1, y1, x2, y2 and may carry a label. "
    "Text needs numeric x, y and a text string. Coordinates are local to the sketch, starting at 0,0."
)

# Freehand gestures the frontend draws around an existing item.
GESTURES = {"circle", "underline", "pointer_arrow"}
STROKE_COLORS = {
    "red": "#e03131",
    "orange": "#f08c00",
    "green": "#2f9e44",
    "blue": "#1971c2",
    "purple": "#9c36b5",
    "black": "#1e1e1e",
}
MAX_STROKE_POINTS = 2000


def parse_shapes_json(shapes_json):
    """Parses the agent-supplied shapes JSON string into a list, with a helpful error."""
    if not shapes_json or not shapes_json.strip():
        return []
    try:
        shapes = json.loads(shapes_json)
    except json.JSONDecodeError as exc:
        raise BoardError(f"shapes must be valid JSON (a list of shape objects): {exc}. {SHAPES_HELP}")
    return shapes


def validate_shapes(shapes):
    if not isinstance(shapes, list) or not shapes:
        raise BoardError(f"shapes must be a non-empty list of shape objects. {SHAPES_HELP}")
    for i, shape in enumerate(shapes):
        if not isinstance(shape, dict):
            raise BoardError(f"Shape {i} must be an object. {SHAPES_HELP}")
        kind = shape.get("type")
        if not isinstance(kind, str) or kind not in SHAPE_TYPES:
            raise BoardError(f"Shape {i} has unknown type {kind!r}. {SHAPES_HELP}")
        if not isinstance(shape.get("label", ""), str):
            raise BoardError(f"Shape {i} needs a string label")
        if not isinstance(shape.get("show_label", False), bool):
            raise BoardError(f"Shape {i} needs a boolean show_label")
        if kind in BOX_TYPES:
            required = ("x", "y", "width", "height")
        elif kind in CONNECTOR_TYPES:
            required = ("x1", "y1", "x2", "y2")
        else:
            required = ("x", "y")
            if not isinstance(shape.get("text"), str) or not shape["text"].strip():
                raise BoardError(f"Text shape {i} needs a non-empty text string. {SHAPES_HELP}")
        for field in required:
            value = shape.get(field)
            if type(value) not in (int, float) or not math.isfinite(value):
                raise BoardError(f"Shape {i} ({kind}) needs numeric {field!r}. {SHAPES_HELP}")
        if kind in BOX_TYPES and min(shape["width"], shape["height"]) <= 0:
            raise BoardError(f"Shape {i} needs positive width and height")
    return shapes


def normalize_text(value, kind):
    """Turns literal backslash-n sequences from the model into real newlines."""
    return value.replace("\\n", "\n").strip()


class BoardError(ValueError):
    def __init__(self, message, *, notice=None):
        super().__init__(message)
        # Only send deliberately user-facing text outside the debug panel.
        self.notice = notice


class BoardService:
    """Applies semantic board mutations against SQLite and computes veto ripples."""

    def __init__(self, store):
        self.store = store

    def _require_session(self, session_id):
        session = self.store.get_session(session_id)
        if not session:
            raise BoardError(f"Unknown session: {session_id}")
        return session

    def _resolve_item(self, session_id, ref, role="item_id"):
        """Resolves an agent-supplied reference to a real item, by id or unique title.

        Unknown references raise an error that lists the actual board so the
        agent can recover on the next call without a separate inspect_board.
        """
        ref = (ref or "").strip()
        if not ref:
            raise BoardError(f"{role} is required")
        item = self.store.get_item(session_id, ref)
        if item:
            return item
        items = self.store.list_items(session_id)
        title_matches = [it for it in items if it["title"].lower() == ref.lower()]
        if len(title_matches) == 1:
            return title_matches[0]
        listing = "; ".join(f"{it['id']}: {it['title']}" for it in items) or "board is empty"
        raise BoardError(
            f"Unknown {role} {ref!r}. Nothing was changed. Use an existing item id "
            f"(current board: {listing})."
        )

    def _resolve_spans(self, session_id, kind, spans, own_id=""):
        """Resolves the item ids a line or frame spans. Lines and frames cannot be spanned."""
        if kind not in SPAN_KINDS:
            if spans:
                raise BoardError('spans are only allowed with kind="line" or kind="frame"')
            return []
        ids = []
        for ref in spans or []:
            target = self._resolve_item(session_id, ref, role="spans id")
            if target["kind"] in SPAN_KINDS or target["id"] == own_id:
                raise BoardError("spans must reference shapes or text, not lines or frames")
            if target["id"] not in ids:
                ids.append(target["id"])
        if kind == "frame" and not ids:
            raise BoardError("A frame needs spans, the ids of the items it groups. Add those items first.")
        if kind == "line" and len(ids) not in (0, 2):
            raise BoardError("A line spans exactly two item ids, or none for a free divider line")
        return ids

    def _resolve_placement(self, session_id, near_id, relation, between):
        """Turns placement arguments into {"relation", "ids"} for the canvas layout, or {} for none."""
        relation = (relation or "").strip()
        if between:
            if relation not in ("", "between"):
                raise BoardError("Use either between or relation, not both")
            refs, relation = list(between), "between"
            if len(refs) != 2:
                raise BoardError("between takes exactly two item ids")
        elif relation:
            if relation not in RELATIONS:
                raise BoardError(f"relation must be one of {sorted(RELATIONS)}, or pass between=[id_a, id_b]")
            refs = [near_id]
        else:
            return {}
        role = "between id" if relation == "between" else "near_id"
        anchors = [self._resolve_item(session_id, ref, role=role) for ref in refs]
        if any(anchor["kind"] in SPAN_KINDS for anchor in anchors):
            raise BoardError("Items are placed relative to shapes or text, not lines or frames")
        ids = [anchor["id"] for anchor in anchors]
        if len(set(ids)) != len(ids):
            raise BoardError("between needs two different items")
        return {"relation": relation, "ids": ids}

    def add_item(
        self,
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
    ):
        self._require_session(session_id)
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
        spans = self._resolve_spans(session_id, kind, spans)
        placement = self._resolve_placement(session_id, near_id, relation, between)
        if placement and spans:
            raise BoardError("A line or frame follows the items it spans and cannot be placed")

        dep_items = [
            self._resolve_item(session_id, dep_id, role="depends_on id")
            for dep_id in (depends_on or [])
        ]

        item = self.store.add_item(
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
        )

        edges = []
        for dep in dep_items:
            edges.append(
                self.store.add_edge(
                    session_id,
                    from_id=dep["id"],
                    to_id=item["id"],
                    label="depends on",
                    is_dependency=True,
                )
            )
        return {"item": item, "edges": edges}

    def update_item(
        self,
        session_id,
        item_id,
        title=None,
        body=None,
        status=None,
        recommendation=None,
        flip_condition=None,
        shapes=None,
        spans=None,
    ):
        self._require_session(session_id)
        existing = self._resolve_item(session_id, item_id)
        item_id = existing["id"]
        if status is not None and status != "":
            if status == "struck":
                raise BoardError("Use strike_item to cross out an item so dependents are flagged")
            if status not in VALID_STATUSES:
                raise BoardError(f"status must be one of {sorted(VALID_STATUSES)}")

        fields = {}
        if title and title.strip():
            fields["title"] = title.strip()
        if body is not None and body != "":
            fields["body"] = normalize_text(body, existing["kind"])
        if status:
            fields["status"] = status
            if status in {"settled", "assumed", "open"}:
                fields["flag_reason"] = ""
        if recommendation is not None and recommendation != "":
            fields["recommendation"] = recommendation.strip()
        if flip_condition is not None and flip_condition != "":
            fields["flip_condition"] = flip_condition.strip()
        if shapes is not None:
            if existing["kind"] != "sketch":
                raise BoardError('shapes are only allowed with kind="sketch"')
            fields["shapes"] = validate_shapes(shapes)
        # Replaces the whole list, so a frame can take in items added after it.
        if spans is not None:
            fields["spans"] = self._resolve_spans(session_id, existing["kind"], spans, own_id=item_id)

        if all(existing[key] == value for key, value in fields.items()):
            raise BoardError(
                "No change. These values already match the item. Inspect it before retrying.",
                notice="Nothing changed. Those values already match the item.",
            )
        updated = self.store.update_item(session_id, item_id, **fields)
        return {"item": updated}

    def delete_items(self, session_id, item_ids):
        """Removes items from the board, with their arrows and the lines that ran to them.

        Frames drop the deleted items and go away with their last one.
        """
        self._require_session(session_id)
        if not item_ids:
            raise BoardError("item_ids is required")
        # Resolve everything first, so an unknown id leaves the board untouched.
        doomed = {self._resolve_item(session_id, ref)["id"] for ref in item_ids}
        deleted = set(doomed)
        shrunk = {}
        for item in self.store.list_items(session_id):
            if item["id"] in deleted or not doomed.intersection(item["spans"]):
                continue
            left = [i for i in item["spans"] if i not in doomed]
            if item["kind"] == "line" or not left:
                deleted.add(item["id"])
            else:
                shrunk[item["id"]] = left
        for frame_id, spans in shrunk.items():
            self.store.update_item(session_id, frame_id, spans=spans)
        ordered = [it["id"] for it in self.store.list_items(session_id) if it["id"] in deleted]
        removed_edges = self.store.delete_items(session_id, ordered)
        selected = self.store.get_session(session_id)["selected_ids"]
        if deleted.intersection(selected):
            self.store.set_selection(session_id, [i for i in selected if i not in deleted])
        return {"deleted_ids": ordered, "removed_edges": removed_edges}

    def connect_items(self, session_id, from_id, to_id, label="", is_dependency=True):
        self._require_session(session_id)
        source = self._resolve_item(session_id, from_id, role="from_id")
        target = self._resolve_item(session_id, to_id, role="to_id")
        if source["id"] == target["id"]:
            raise BoardError(
                "from_id and to_id must be different items. Do not redraw the sketch.",
                notice="Choose two separate items to connect.",
            )

        # Retries after a transient failure should not pile up duplicate arrows.
        for edge in self.store.list_edges(session_id):
            if edge["from_id"] == source["id"] and edge["to_id"] == target["id"]:
                return {
                    "edge": edge,
                    "message": f"Already connected {source['id']} -> {target['id']}",
                }

        edge = self.store.add_edge(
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

    def strike_item(self, session_id, item_id, reason=""):
        """Strike an item and propagate flagged state to downstream dependency nodes."""
        self._require_session(session_id)
        target = self._resolve_item(session_id, item_id)
        item_id = target["id"]
        if target["status"] == "struck":
            raise BoardError("Item already crossed out.", notice="That item is already crossed out.")

        strike_reason = reason.strip() or f"Crossed out {item_id}"
        struck = self.store.update_item(
            session_id,
            item_id,
            status="struck",
            flag_reason=strike_reason,
        )

        edges = self.store.list_edges(session_id)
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
                child = self.store.get_item(session_id, child_id)
                if child and child["status"] != "struck":
                    updated_child = self.store.update_item(
                        session_id,
                        child_id,
                        status="flagged",
                        flag_reason=f"Depends on crossed-out {item_id} ({target['title']})",
                    )
                    flagged.append(updated_child)

        all_items = self.store.list_items(session_id)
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

    def draw_freehand(self, session_id, gesture="", target_id="", points=None, color="", label=""):
        """Draws a freehand stroke: a gesture around target_id, or raw points.

        Raw points are canvas coordinates, or offsets from the target's top-left
        corner when target_id is given.
        """
        self._require_session(session_id)
        gesture = (gesture or "").strip()
        if gesture and gesture not in GESTURES:
            raise BoardError(f"gesture must be one of {sorted(GESTURES)}, or empty with points")
        if gesture and points:
            raise BoardError("Pass either a gesture or points, not both")
        if gesture or (target_id or "").strip():
            target_id = self._resolve_item(session_id, target_id, role="target_id")["id"]
        else:
            target_id = ""

        if not gesture:
            if not isinstance(points, list) or not 2 <= len(points) <= MAX_STROKE_POINTS:
                raise BoardError(
                    f"points must be a list of 2 to {MAX_STROKE_POINTS} [x, y] pairs, "
                    f"or pass a gesture ({sorted(GESTURES)}) with target_id"
                )
            for point in points:
                if (
                    not isinstance(point, (list, tuple))
                    or len(point) != 2
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in point)
                ):
                    raise BoardError("Each point must be an [x, y] pair of numbers")

        color = (color or "red").strip().lower()
        color = STROKE_COLORS.get(color, color)
        if not re.fullmatch(r"#(?:[0-9a-f]{3}|[0-9a-f]{6})", color):
            raise BoardError(f"color must be one of {sorted(STROKE_COLORS)} or a hex color like #e03131")

        # Marking an item the same way twice would only stack strokes on it.
        for existing in self.store.list_strokes(session_id, target_id=target_id) if gesture else []:
            if existing["gesture"] == gesture:
                return {"stroke": existing, "message": f"{target_id} already has a {gesture}"}

        stroke = self.store.add_stroke(
            session_id,
            gesture=gesture,
            target_id=target_id,
            points=[list(point) for point in points or []],
            color=color,
            label=(label or "").strip(),
        )
        return {"stroke": stroke}

    def inspect_board(self, session_id):
        board = self.store.get_board(session_id)
        if not board:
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
            for it in board["items"]
        ]
        compact_edges = [
            {
                "from": e["from_id"],
                "to": e["to_id"],
                "label": e["label"],
                "is_dependency": e["is_dependency"],
            }
            for e in board["edges"]
        ]
        return {
            "session_id": session_id,
            "selected_ids": board["session"]["selected_ids"],
            "items": compact_items,
            "edges": compact_edges,
            "strokes": [
                {k: s[k] for k in ("id", "gesture", "target_id", "label")} for s in board["strokes"]
            ],
        }

    def export_markdown(self, session_id):
        board = self.store.get_board(session_id)
        if not board:
            raise BoardError(f"Unknown session: {session_id}")

        sections = [
            ("Decided", "settled"),
            ("Open Decisions", "open"),
            ("Needs Review (Affected by Cross-Out)", "flagged"),
            ("Agent Assumptions", "assumed"),
            ("Crossed Out", "struck"),
        ]
        lines = [f"# {board['session']['title']}", ""]
        items_by_status = {status: [] for _, status in sections}
        for item in board["items"]:
            # Lines and frames are layout, not decisions.
            if item["kind"] in SPAN_KINDS:
                continue
            items_by_status.setdefault(item["status"], []).append(item)

        for heading, status in sections:
            group = items_by_status.get(status, [])
            if not group:
                continue
            lines.append(f"## {heading}")
            lines.append("")
            for it in group:
                line = f"- **{it['id']} {it['title']}**"
                if it["body"]:
                    line += f" ({it['body']})"
                lines.append(line)
                if it["recommendation"]:
                    rec = f"  - Recommendation: {it['recommendation']}"
                    if it["flip_condition"]:
                        cond = it["flip_condition"]
                        if cond.lower().startswith("if "):
                            cond = cond[3:].strip()
                        rec += f" (flips if {cond})"
                    lines.append(rec)
                if it["flag_reason"]:
                    lines.append(f"  - Note: {it['flag_reason']}")
            lines.append("")

        if len(lines) == 2:
            lines.append("No items on the board yet.")
            lines.append("")

        return "\n".join(lines).rstrip() + "\n"
