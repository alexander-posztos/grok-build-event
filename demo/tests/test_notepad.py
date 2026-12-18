"""Drives a real, separate Notepad++ instance. Windows only."""
import ctypes
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

import pytest

import notepad

NPP_EXE = Path(r"C:\Program Files\Notepad++\notepad++.exe")
SCI_GETLENGTH = 2006

pytestmark = pytest.mark.skipif(not NPP_EXE.exists(), reason="Notepad++ not installed")


def _main_window_of(pid: int) -> int | None:
    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if owner.value == pid and cls.value == "Notepad++":
            found.append(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    return found[0] if found else None


@pytest.fixture
def npp_window():
    proc = subprocess.Popen([str(NPP_EXE), "-multiInst", "-nosession", "-noPlugin"])
    try:
        deadline = time.time() + 15
        hwnd = None
        while hwnd is None and time.time() < deadline:
            time.sleep(0.3)
            hwnd = _main_window_of(proc.pid)
        assert hwnd, "Notepad++ window did not appear"
        time.sleep(1)
        yield hwnd
    finally:
        proc.kill()


def test_insert_text_adds_the_text_to_the_editor(npp_window):
    editor = notepad.find_editor(npp_window)
    send = ctypes.windll.user32.SendMessageW
    before = send(editor, SCI_GETLENGTH, 0, 0)

    text = "Grüße from Sophie\nsecond line"
    notepad.insert_text(editor, text)

    after = send(editor, SCI_GETLENGTH, 0, 0)
    assert after > before
    assert notepad.read_text(editor).replace("\r\n", "\n").endswith(text)


def test_find_editor_without_window_raises():
    with pytest.raises(notepad.NotepadNotFound):
        notepad.find_editor(0xDEAD)
