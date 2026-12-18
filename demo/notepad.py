"""Insert text into a running Notepad++ window (Windows only).

Notepad++ edits through a Scintilla control. Scintilla takes text as a pointer
into its own process, so the text is copied into Notepad++'s memory first.
"""
import ctypes
from ctypes import wintypes

SCI_GETLENGTH = 2006
SCI_GETEOLMODE = 2030
SCI_GETCODEPAGE = 2137
SCI_REPLACESEL = 2170
SCI_GETTEXT = 2182
SC_CP_UTF8 = 65001
EOL_BY_MODE = {0: "\r\n", 1: "\r", 2: "\n"}

PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
MEM_COMMIT_RESERVE = 0x3000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.EnumChildWindows.argtypes = [wintypes.HWND, _EnumProc, wintypes.LPARAM]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
user32.SendMessageW.restype = ctypes.c_ssize_t
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.VirtualAllocEx.argtypes = [
    wintypes.HANDLE, wintypes.LPVOID, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD
]
kernel32.VirtualAllocEx.restype = ctypes.c_void_p
kernel32.VirtualFreeEx.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD
]
kernel32.WriteProcessMemory.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.ReadProcessMemory.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class NotepadNotFound(RuntimeError):
    pass


def find_editor(main_window: int | None = None) -> int:
    """Return the handle of the visible editor control of a Notepad++ window.

    Without `main_window`, the first Notepad++ window on the desktop is used.
    """
    main = main_window or user32.FindWindowW("Notepad++", None)
    if not main:
        raise NotepadNotFound("Notepad++ is not open.")

    editors: list[int] = []

    @_EnumProc
    def visit(hwnd, _):
        cls = ctypes.create_unicode_buffer(32)
        user32.GetClassNameW(hwnd, cls, 32)
        if cls.value == "Scintilla" and user32.IsWindowVisible(hwnd):
            editors.append(hwnd)
            return False
        return True

    user32.EnumChildWindows(main, visit, 0)
    if not editors:
        raise NotepadNotFound("No Notepad++ editor found in that window.")
    return editors[0]


def _send(editor: int, msg: int, wparam: int = 0, lparam: int = 0) -> int:
    return user32.SendMessageW(editor, msg, wparam, lparam)


def _encoding(editor: int) -> str:
    return "utf-8" if _send(editor, SCI_GETCODEPAGE) == SC_CP_UTF8 else "mbcs"


class _RemoteBuffer:
    """A block of memory inside the process that owns `editor`."""

    def __init__(self, editor: int, size: int):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(editor, ctypes.byref(pid))
        access = PROCESS_VM_OPERATION | PROCESS_VM_READ | PROCESS_VM_WRITE
        self.process = kernel32.OpenProcess(access, False, pid.value)
        if not self.process:
            raise ctypes.WinError(ctypes.get_last_error())
        self.size = size
        self.address = kernel32.VirtualAllocEx(
            self.process, None, size, MEM_COMMIT_RESERVE, PAGE_READWRITE
        )
        if not self.address:
            error = ctypes.WinError(ctypes.get_last_error())
            kernel32.CloseHandle(self.process)
            raise error

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        kernel32.VirtualFreeEx(self.process, self.address, 0, MEM_RELEASE)
        kernel32.CloseHandle(self.process)

    def write(self, data: bytes) -> None:
        if not kernel32.WriteProcessMemory(self.process, self.address, data, len(data), None):
            raise ctypes.WinError(ctypes.get_last_error())

    def read(self) -> bytes:
        out = ctypes.create_string_buffer(self.size)
        if not kernel32.ReadProcessMemory(self.process, self.address, out, self.size, None):
            raise ctypes.WinError(ctypes.get_last_error())
        return out.raw


def insert_text(editor: int, text: str) -> None:
    """Insert `text` at the cursor, replacing the selection, and scroll to it."""
    eol = EOL_BY_MODE.get(_send(editor, SCI_GETEOLMODE), "\r\n")
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", eol)
    data = text.encode(_encoding(editor), errors="replace") + b"\0"
    with _RemoteBuffer(editor, len(data)) as buffer:
        buffer.write(data)
        _send(editor, SCI_REPLACESEL, 0, buffer.address)


def read_text(editor: int) -> str:
    """Return the whole document text."""
    length = _send(editor, SCI_GETLENGTH)
    with _RemoteBuffer(editor, length + 2) as buffer:
        _send(editor, SCI_GETTEXT, length + 1, buffer.address)
        return buffer.read()[:length].decode(_encoding(editor), errors="replace")
