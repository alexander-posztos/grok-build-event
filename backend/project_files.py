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


def inspect_project(root, operation, path=".", query="", line=1):
    relative = Path(path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Invalid project path")
    target = root
    for part in relative.parts:
        target = target / part
        if not visible(target):
            raise ValueError("Unavailable project path")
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
