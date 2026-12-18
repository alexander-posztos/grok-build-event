"""Board tools, one module per tool, found by file name.

The module name is the tool name. Voice-only tools omit operate to stay off the HTTP API.
  operate(board, session_id, **args)  the board operation, run directly by POST /api/sessions/{id}/tools/{name}
  build(runner, session_id)           the voice tool, a function_tool of the same name that calls operate
  summarize(result)                   the one-line audit log entry for a successful call
Adding a tool means adding a module. Tool modules share code only through backend.board.
"""

import importlib
import pkgutil

TOOLS = {info.name: importlib.import_module(f"{__name__}.{info.name}") for info in pkgutil.iter_modules(__path__)}
