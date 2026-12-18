"""The agent's draw and verify loop: post-render layout reports from the browser and a per-turn step cap.

AuditedToolRunner wraps every agent tool call in begin/end and calls expect/wait around the
board_sync it broadcasts, the WebSocket hands browser reports to report, and LiveSessionHost
calls user_turn whenever the user speaks or the turn is interrupted.

A step is one draw-and-check round. Percept-1 often fires several calls at once, so calls that
start within ROUND_WINDOW of a round's first call share its step.
"""

import asyncio
import time

MAX_STEPS = 8
# Percept-1 sends a parallel batch within a few hundred ms. A reaction to a screen status comes later.
ROUND_WINDOW = 0.5
# Starts the error of a call refused by the cap, so ToolFeedback tells Percept-1 to stop rather than retry.
STEP_LIMIT = "Step limit reached."
STOP_NEXT = "Stop calling tools. Say briefly what is done and what is left, and wait for the user."
# The browser reports once the camera has settled on the change, about half a second.
REPORT_TIMEOUT = 1.5
CLEAN_NEXT = (
    "This is what rendered on the user's screen and it looks clean. If the request still needs "
    "more items, arrows or edits, make the next tool call now. Otherwise confirm in one short sentence."
)
FIX_NEXT = (
    "This is what rendered on the user's screen. Fix these defects with your next tool call "
    "unless the user asked for this layout, then check the screen again."
)


class StepLimitReached(Exception):
    pass


class VerifyLoop:
    def __init__(self, max_steps=MAX_STEPS, timeout=REPORT_TIMEOUT):
        self.max_steps = max_steps
        self.timeout = timeout
        self.steps = {}
        self.round_started = {}
        self.pending = {}

    # Counts one agent tool call and returns how many steps are left this turn.
    def take_step(self, session_id, now=None):
        now = time.monotonic() if now is None else now
        used = self.steps.get(session_id, 0)
        if not used or now - self.round_started[session_id] > ROUND_WINDOW:
            if used >= self.max_steps:
                raise StepLimitReached(
                    f"{STEP_LIMIT} You took {self.max_steps} board steps since the user last spoke. {STOP_NEXT}"
                )
            used += 1
            self.steps[session_id] = used
            self.round_started[session_id] = now
        return self.max_steps - used

    # A new user turn or an interruption: the step budget starts over and a pending wait yields at once.
    def user_turn(self, session_id):
        self.steps.pop(session_id, None)
        for sid, fut in self.pending.values():
            if sid == session_id and not fut.done():
                fut.set_result({"interrupted": True})

    # Registered before the board_sync goes out, so a fast browser report is never missed.
    def expect(self, session_id, log_id):
        fut = asyncio.get_running_loop().create_future()
        self.pending[log_id] = (session_id, fut)
        return fut

    # Only a browser on the call's own session can answer it.
    def report(self, session_id, log_id, report):
        entry = self.pending.get(log_id)
        if entry and entry[0] == session_id and not entry[1].done():
            entry[1].set_result(report)

    # The browser's report for log_id, or None when no browser answered in time.
    async def wait(self, log_id, fut):
        try:
            return await asyncio.wait_for(fut, self.timeout)
        except asyncio.TimeoutError:
            return None
        finally:
            self.pending.pop(log_id, None)


def screen_status(report, steps_left):
    """The post-render status attached to an agent tool result as "screen"."""
    if report.get("interrupted"):
        return {"next": "The user started speaking. Stop calling tools and listen."}
    defects = {
        key: report[key]
        for key in ("overlaps", "crossings", "clipped", "off_screen", "failed")
        if report.get(key)
    }
    status = {**defects, "next": FIX_NEXT if defects else CLEAN_NEXT, "steps_left": steps_left}
    if report.get("boxes"):
        status["boxes"] = report["boxes"]
    return status
