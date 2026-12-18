import pytest

from backend.verify_loop import MAX_STEPS, VerifyLoop


# Tests have no browser to report a render, so tool calls should not wait the
# full REPORT_TIMEOUT for one. Tests that pass their own timeout keep it.
@pytest.fixture(autouse=True)
def no_browser_wait(monkeypatch):
    init = VerifyLoop.__init__
    monkeypatch.setattr(
        VerifyLoop, "__init__", lambda self, max_steps=MAX_STEPS, timeout=0.01: init(self, max_steps, timeout)
    )
