"""Shared board vocabulary: kinds, statuses, icons, fills, sketch shape and Mermaid validation, the item lookups every tool uses and repositioning.

The operations themselves live one per module in backend/tools."""

import json
import math
import re
import time

VALID_STATUSES = {"assumed", "open", "settled", "flagged"}
VALID_KINDS = {"rectangle", "ellipse", "diamond", "text", "bullet_list", "note", "line", "frame", "sketch", "diagram", "option"}
# A frame is drawn around the items it spans, a line runs between two of them.
SPAN_KINDS = {"line", "frame"}
# Where a new item goes relative to one existing item. "between" takes two.
RELATIONS = {"left_of", "right_of", "above", "below"}
# Built-in symbols the frontend draws on a shape item (frontend/src/itemIcons.ts), so the agent
# never has to invent coordinates for a recognizable picture.
VALID_ICONS = {
    "database", "server", "user", "cloud", "browser", "mobile", "check",
    "warning", "lock", "api", "queue", "clock", "gear", "doc",
}
ICON_KINDS = {"rectangle", "ellipse", "diamond", "note", "option"}
# Named fills, as Excalidraw's own default background shades so the canvas picker offers the
# same colours. A fill replaces only the background, so the status still shows in the outline.
FILL_SWATCHES = {
    "red": "#ffc9c9", "orange": "#ffd8a8", "yellow": "#ffec99", "green": "#b2f2bb",
    "blue": "#a5d8ff", "purple": "#d0bfff", "gray": "#e9ecef",
}
FILL_KINDS = ICON_KINDS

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


# Mermaid diagram types the frontend converts into native Excalidraw shapes, by their header
# keyword. Anything else would only come out as an embedded picture.
MERMAID_TYPES = {
    "flowchart": "flowchart", "graph": "flowchart", "sequenceDiagram": "sequence",
    "classDiagram": "class", "classDiagram-v2": "class", "erDiagram": "ER",
    "stateDiagram": "state", "stateDiagram-v2": "state", "gantt": "Gantt",
    "quadrantChart": "quadrant", "timeline": "timeline",
}
MERMAID_HELP = (
    "Start the Mermaid source with one of flowchart, sequenceDiagram, classDiagram, erDiagram, "
    "stateDiagram-v2, gantt, quadrantChart or timeline. Other diagram types cannot be drawn as shapes."
)


def validate_mermaid(mermaid, kind):
    """Checks the Mermaid source of a diagram item and returns it cleaned up, or "" for other kinds.

    Only the diagram type is checked here. The browser parses the rest and reports a syntax
    error back in the call's screen status."""
    mermaid = normalize_text(mermaid or "", kind)
    if kind != "diagram":
        if mermaid:
            raise BoardError('mermaid is only allowed with kind="diagram"')
        return ""
    if not mermaid:
        raise BoardError(f'kind="diagram" needs mermaid, the diagram\'s Mermaid source. {MERMAID_HELP}')
    lines = [line.strip() for line in mermaid.splitlines()]
    # Skip YAML front matter, comments and %%{init}%% directives before the header.
    if lines[0] == "---":
        end = lines.index("---", 1) if "---" in lines[1:] else len(lines)
        lines = lines[end + 1:]
    header = next((line for line in lines if line and not line.startswith("%%")), "")
    keyword = header.split()[0] if header else ""
    if keyword not in MERMAID_TYPES:
        raise BoardError(f"Unsupported Mermaid diagram type {keyword or header!r}. {MERMAID_HELP}")
    return mermaid


def validate_icon(icon, kind):
    """Checks an add_item or replace_item icon. Empty means none (an option then picks one from its name)."""
    if not isinstance(icon, str):
        raise BoardError("icon must be a string")
    icon = icon.strip().lower()
    if not icon:
        return ""
    if icon not in VALID_ICONS:
        raise BoardError(f"icon must be one of {sorted(VALID_ICONS)}, or empty for none")
    if kind not in ICON_KINDS:
        raise BoardError(f"icon is only drawn on {sorted(ICON_KINDS)} items")
    return icon


def validate_fill(fill, kind, allow_none=False):
    """Turns an item's fill into the hex to store. Empty keeps the status fill, and "none"
    (update_item only) clears a fill, so both come back as ""."""
    if not isinstance(fill, str):
        raise BoardError("fill must be a string")
    fill = fill.strip().lower()
    if not fill or (allow_none and fill == "none"):
        return ""
    fill = FILL_SWATCHES.get(fill, fill)
    if not re.fullmatch(r"#[0-9a-f]{6}", fill):
        extra = ', or "none" to clear it' if allow_none else ""
        raise BoardError(f"fill must be one of {list(FILL_SWATCHES)} or a #rrggbb hex{extra}")
    if kind not in FILL_KINDS:
        raise BoardError(f"fill is only drawn on {sorted(FILL_KINDS)} items")
    return fill


def fill_name(fill):
    """A stored fill as the agent reads it: its swatch name, or the hex for any other colour."""
    return next((name for name, hex in FILL_SWATCHES.items() if hex == fill), fill)


def normalize_text(value, kind):
    """Turns literal backslash-n sequences from the model into real newlines."""
    return value.replace("\\n", "\n").strip()


def edge_ref(edge):
    """An arrow as tool results show it. Arrows are named by their two item ids, never by an edge id."""
    return {"from": edge["from_id"], "to": edge["to_id"], "label": edge["label"]}


def edge_listing(edges):
    return "; ".join(f"{e['from_id']} -> {e['to_id']}" + (f" ({e['label']})" if e["label"] else "") for e in edges) or "no arrows"


class BoardError(ValueError):
    def __init__(self, message, *, notice=None):
        super().__init__(message)
        # Only send deliberately user-facing text outside the debug panel.
        self.notice = notice


class BoardService:
    """The store plus the lookups that turn agent-supplied references into real items.

    Every tool's operate(board, session_id, ...) receives one of these as board.
    """

    def __init__(self, store):
        self.store = store

    def require_session(self, session_id):
        session = self.store.get_session(session_id)
        if not session:
            raise BoardError(f"Unknown session: {session_id}")
        return session

    def resolve_item(self, session_id, ref, role="item_id"):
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

    def resolve_spans(self, session_id, kind, spans, own_id=""):
        """Resolves the item ids a line or frame spans. Lines and frames cannot be spanned."""
        if kind not in SPAN_KINDS:
            if spans:
                raise BoardError('spans are only allowed with kind="line" or kind="frame"')
            return []
        ids = []
        for ref in spans or []:
            target = self.resolve_item(session_id, ref, role="spans id")
            if target["kind"] in SPAN_KINDS or target["id"] == own_id:
                raise BoardError("spans must reference shapes or text, not lines or frames")
            if target["id"] not in ids:
                ids.append(target["id"])
        if kind == "frame" and not ids:
            raise BoardError("A frame needs spans, the ids of the items it groups. Add those items first.")
        if kind == "line" and len(ids) not in (0, 2):
            raise BoardError("A line spans exactly two item ids, or none for a free divider line")
        return ids

    def resolve_placement(self, session_id, near_id, relation, between):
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
        anchors = [self.resolve_item(session_id, ref, role=role) for ref in refs]
        if any(anchor["kind"] in SPAN_KINDS for anchor in anchors):
            raise BoardError("Items are placed relative to shapes or text, not lines or frames")
        ids = [anchor["id"] for anchor in anchors]
        if len(set(ids)) != len(ids):
            raise BoardError("between needs two different items")
        return {"relation": relation, "ids": ids}

    def stamp_placement(self, item, placement):
        """Checks a resolved placement for an existing item and stamps it, for reposition and replace_item.

        The "at" stamp tells the canvas that the spot it drew the item at no longer counts.
        """
        if item["spans"]:
            raise BoardError("Lines and frames follow the items they span and cannot be moved on their own")
        if item["id"] in placement["ids"]:
            raise BoardError("An item cannot be placed relative to itself")
        return {**placement, "at": time.time()}

    def reposition(self, session_id, item, placement):
        """Lays an existing item out again by a resolved placement, for move_item and arrange_items."""
        return self.store.update_item(session_id, item["id"], placement=self.stamp_placement(item, placement))

    def clear(self, session_id):
        """Wipes every item, arrow and stroke, for clear_board and delete_items("all").

        cleared tells the canvas to drop the user's own drawings as well.
        """
        return {"cleared": True, "removed_items": self.store.clear_board(session_id)}

    def delete_items(self, session_id, refs):
        """Deletes items with their arrows and the lines that ran to them, and freehand strokes
        named by id (s1, s2, ...). Frames drop the deleted items and go away with their last one.
        Unknown ids leave the board untouched. Shared by delete_items and settle_decision."""
        strokes = {s["id"]: s["target_id"] for s in self.store.list_strokes(session_id)}
        doomed, marks = set(), set()
        for ref in refs:
            ref = (ref or "").strip()
            if re.fullmatch(r"s[0-9]+", ref):
                if ref not in strokes:
                    raise BoardError(f"Unknown stroke {ref!r}. Nothing was changed. Check inspect_board for current ids.")
                marks.add(ref)
            else:
                doomed.add(self.resolve_item(session_id, ref)["id"])
        deleted = set(doomed)
        shrunk = {}
        items = self.store.list_items(session_id)
        for item in items:
            if item["id"] in deleted or not doomed.intersection(item["spans"]):
                continue
            left = [i for i in item["spans"] if i not in doomed]
            if item["kind"] == "line" or not left:
                deleted.add(item["id"])
            else:
                shrunk[item["id"]] = left
        for frame_id, spans in shrunk.items():
            self.store.update_item(session_id, frame_id, spans=spans)
        ordered = [it["id"] for it in items if it["id"] in deleted]
        removed_edges = self.store.delete_items(session_id, ordered, marks)
        # SQLite also removes strokes anchored to deleted items. Report each once.
        ordered.extend(stroke_id for stroke_id, target in strokes.items() if stroke_id in marks or target in deleted)
        selected = self.store.get_session(session_id)["selected_ids"]
        removed = set(ordered)
        if removed.intersection(selected):
            self.store.set_selection(session_id, [i for i in selected if i not in removed])
        return {"deleted_ids": ordered, "removed_edges": removed_edges}
