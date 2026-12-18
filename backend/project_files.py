"""Small, read-only project tools for Pi. Never invoke a shell."""

import asyncio
import os
import re
from itertools import islice
from pathlib import Path

from pi_ai.types import TextContent
from pi_durable import create_registry, define_extension, define_tool

SKIP = {"logs", "node_modules", "__pycache__", "dist", "build", "target", "vendor", "coverage", "scratchpad", "venv"}
SOURCE = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".go", ".rs", ".java", ".rb", ".css",
          ".html", ".md", ".txt", ".json", ".toml", ".yaml", ".yml", ".sql", ".vue", ".svelte"}
PRIVATE = re.compile(r"secret|credential|password|token|private.key|^id_rsa|^env\.|^auth\.json$", re.I)
KEY = re.compile(r"(?i)(?:api[_-]?key|password|secret|token)[\"']?\s*[:=]\s*['\"]?\S+|(?:xai-|gsk_|sk-)[\w-]{15,}")


def visible(path):
    name = path.name.lower()
    return (not name.startswith(".") and name not in SKIP and not PRIVATE.search(name)
            and not path.is_symlink() and (path.is_dir() or (
                path.is_file() and (path.suffix.lower() in SOURCE or name in {"makefile", "dockerfile"})
                and path.stat().st_size <= 512_000)))


# The project path for a relative one, after the same visibility checks every lookup goes through.
def checked_path(root, path):
    relative = Path(path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Invalid project path")
    target = root
    for part in relative.parts:
        target = target / part
        if not visible(target):
            raise ValueError("Unavailable project path")
    return target


def inspect_project(root, operation, path=".", query="", line=1):
    target = checked_path(root, path)
    if operation == "list" and target.is_dir():
        names = (p.name + ("/" if p.is_dir() else "") for p in target.iterdir() if visible(p))
        return "\n".join(sorted(islice(names, 100)))
    if operation == "read" and target.is_file():
        with target.open(encoding="utf-8") as f:
            return "".join(islice(f, line - 1, line + 119))
    if operation != "search" or not target.is_dir() or not query.strip():
        raise ValueError("Search requires a directory and a literal query")
    matches = []
    needle = query.casefold()
    scanned = 0
    for directory, dirs, files in os.walk(target):
        base = Path(directory)
        dirs[:] = [d for d in dirs if visible(base / d)]
        for name in files:
            file = base / name
            if not visible(file):
                continue
            scanned += file.stat().st_size
            if scanned > 8_000_000:
                return "\n".join([*matches, "Search limit reached. Narrow the path."])
            with file.open(encoding="utf-8", errors="replace") as f:
                for number, text in enumerate(f, 1):
                    if needle in text.casefold():
                        matches.append(f"{file.relative_to(root)}:{number}: {text.strip()[:200]}")
                        if len(matches) == 25:
                            return "\n".join(matches)
    return "\n".join(matches) or "No matches in searchable files."


CARD_LINES = 40
CARD_ENTRIES = 100
CARD_LINE_CHARS = 200


# A visible path for what the user named: the exact relative path, else the one path ending in it.
def resolve_path(root, path):
    path = Path(path.strip().strip("/") or ".").as_posix()
    try:
        checked_path(root, path)
        return path
    except ValueError:
        if ".." in Path(path).parts:
            raise ValueError(f"{path} is outside the project.") from None
    wanted = Path(path).parts
    found = []
    for directory, dirs, files in os.walk(root):
        base = Path(directory)
        dirs[:] = sorted(d for d in dirs if visible(base / d))
        for name in dirs + sorted(files):
            relative = (base / name).relative_to(root)
            if relative.parts[-len(wanted):] == wanted and visible(base / name):
                found.append(relative.as_posix())
    if len(found) == 1:
        return found[0]
    if found:
        raise ValueError(f"{path} matches {', '.join(found[:5])}. Name one of them.")
    raise ValueError(f"No readable file or folder named {path}. Private, hidden and non-source files are not shown.")


# The literal card for a folder listing or a file's source, as {path, kind, title, body, truncated}.
# Raises ValueError with a short reason the agent can say when the path is unavailable.
def project_card(root, path):
    if not root.is_dir() or root == Path(root.anchor):
        raise ValueError("Configure a valid project directory.")
    path = resolve_path(root, path)
    target = checked_path(root, path)
    if target.is_dir():
        names = sorted(p.name + ("/" if p.is_dir() else "") for p in target.iterdir() if visible(p))
        lines, more, clipped = names[:CARD_ENTRIES], len(names) - CARD_ENTRIES, False
        title = "." if path == "." else path + "/"
        kind = "bullet_list"
    else:
        try:
            source = target.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            raise ValueError(f"{path} is not a text file.") from None
        # A line holding a key keeps only what comes before it, since KEY can stop at a space.
        lines = [line[:key.start()] + "[redacted]" if (key := KEY.search(line)) else line
                 for line in source[:CARD_LINES]]
        clipped = any(len(line) > CARD_LINE_CHARS for line in lines)
        lines = [line[:CARD_LINE_CHARS] + "…" if len(line) > CARD_LINE_CHARS else line for line in lines]
        more = len(source) - CARD_LINES
        title, kind = path, "note"
    if more > 0:
        lines.append(f"… {more} more")
    return {"path": path, "kind": kind, "title": title, "body": "\n".join(lines) or "(empty)",
            "truncated": more > 0 or clipped}


def project_registry(root):
    async def execute(args, api, context):
        try:
            text = await asyncio.to_thread(inspect_project, root, **args)
        except (ValueError, OSError, TypeError):
            return {"output": [TextContent("Unavailable path or invalid arguments.")], "isError": True}
        return {"output": [TextContent(KEY.sub("[redacted]", text)[:5000])]}

    tool = define_tool(
        name="project",
        description="List a directory, read up to 120 lines of a file, or search a directory for literal text. "
                    "Use relative paths, default '.', a 1-based line for read, and query for search.",
        parameters={
            "type": "object",
            "properties": {
                "operation": {"type": "string", "enum": ["list", "read", "search"]},
                "path": {"type": "string", "maxLength": 512},
                "query": {"type": "string", "maxLength": 150},
                "line": {"type": "integer", "minimum": 1, "maximum": 512000},
            },
            "required": ["operation"],
            "additionalProperties": False,
        },
        replay="safe",
        execute=execute,
    )
    registry = create_registry()
    registry.install(define_extension("project_files", tools=[tool]))
    return registry
