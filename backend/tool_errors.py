"""Turns every failed voice tool call into feedback Percept-1 can act on, and caps its retries.

LiveSessionHost installs ToolFeedback.dispatch as the Percept connection's tool handler, in place of
the plugin's run_tool, and reports the user's speech to user_speaking. Malformed arguments never reach
AuditedToolRunner, so they are logged here. Board errors are already logged by the runner.
"""

import json
import logging
import time

import pydantic
from livekit.agents.llm.utils import prepare_function_arguments
from livekit.plugins.mazed._tools import run_tool, tool_name, tool_schemas

from backend.verify_loop import STEP_LIMIT, STOP_NEXT

# Percept-1 may retry a failing tool twice in one user turn. The third failure tells it to stop.
MAX_RETRIES = 2


class ToolFeedback:
    def __init__(self, runner, session_id, tools):
        self.runner = runner
        self.session_id = session_id
        self.tools = list(tools)
        self.by_name = {tool_name(t): t for t in self.tools}
        self.failures = {}
        self.user_active = False

    # A new user turn starts when the user starts speaking.
    def user_speaking(self, active):
        if active and not self.user_active:
            self.new_turn()
        self.user_active = active

    # A new user turn or a Mute All interruption clears the retry counts and the draw and verify step budget.
    def new_turn(self):
        self.failures.clear()
        self.runner.verify.user_turn(self.session_id)

    async def dispatch(self, call):
        name = call.get("name") or ""
        raw = call.get("arguments") or "{}"
        tool = self.by_name.get(name)
        if tool is None:
            reason = f"Unknown tool {name!r}."
            await self._log(name, raw, reason)
            return self._failed(name, reason, tools=sorted(self.by_name))
        try:
            prepare_function_arguments(fnc=tool, json_arguments=raw)
        except Exception as exc:
            reason = argument_error(name, exc)
            await self._log(name, raw, reason)
            return self._failed(name, reason, parameters=parameter_list(tool))
        try:
            result = await run_tool(self.tools, call)
        except Exception:
            # The runner has logged it. Only board errors carry a message safe to show the model.
            logging.getLogger(__name__).exception("tool %s failed", name)
            result = {"output": "Tool execution failed.", "error": True}
        if not result["error"]:
            self.failures.pop(name, None)
            return result
        return self._failed(name, result["output"])

    async def _log(self, name, raw, reason):
        try:
            args = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            args = {"arguments": raw}
        await self.runner._record(self.session_id, name, args, time.perf_counter(), None, {"error": reason}, reason)

    # The ok:false payload: the reason, what to do next, what valid input looks like, and the board ids.
    # The plugin clips long outputs from the end, so the board listing goes last.
    def _failed(self, name, reason, **valid):
        count = self.failures[name] = self.failures.get(name, 0) + 1
        store = self.runner.store
        payload = {
            "ok": False,
            "error": reason,
            "next": (
                STOP_NEXT
                if reason.startswith(STEP_LIMIT)
                else f"Retry {name} now with corrected arguments, before you speak to the user."
                if count <= MAX_RETRIES
                else f"{name} failed {count} times in a row. Do not retry it. Tell the user in one short sentence what you could not do."
            ),
            **valid,
        }
        strokes = [s["id"] for s in store.list_strokes(self.session_id)]
        if strokes:
            payload["strokes"] = strokes
        payload["items"] = "; ".join(f"{it['id']}: {it['title']}" for it in store.list_items(self.session_id)) or "board is empty"
        return {"output": json.dumps(payload, ensure_ascii=False), "error": True}


def argument_error(name, exc):
    """A plain-English line per bad field, in place of the raw pydantic report."""
    cause = exc.__cause__
    if not isinstance(cause, pydantic.ValidationError):
        return f"Arguments for {name} must be a JSON object of its parameters ({cause or exc})."
    problems = []
    for err in cause.errors():
        field = ".".join(str(part) for part in err["loc"]) or "arguments"
        got = "" if err["type"] == "missing" else f" (got {repr(err['input'])[:60]})"
        problems.append(f"{field}: {err['msg']}{got}")
    return f"Invalid arguments for {name}. " + "; ".join(problems) + "."


def parameter_list(tool):
    """The tool's parameters as one line, e.g. "title: string (required), spans: list of string"."""
    schema = tool_schemas([tool])[0]["parameters"]
    required = set(schema.get("required", []))
    return ", ".join(
        f"{key}: {_type(prop)}" + (" (required)" if key in required else "")
        for key, prop in schema.get("properties", {}).items()
    ) or "no parameters"


def _type(prop):
    options = [p for p in prop.get("anyOf", [prop]) if p.get("type") != "null"]
    return " or ".join(
        f"list of {_type(p['items'])}" if p.get("type") == "array" else p.get("type", "any") for p in options
    )
