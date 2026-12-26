"""Insert text into the focused Windows app via clipboard swap.

shortcut: Win32 keybd_event instead of SendInput structs, and plain-text-only
clipboard backup. Upgrade if Unicode/IME edge cases or clipboard-rich-content
preservation matter.
"""
import ctypes
import time

import win32clipboard
import win32con

KEYEVENTF_KEYUP = 0x0002
VK_CONTROL = 0x11
VK_V = 0x56


def _send_ctrl_v() -> None:
    user32 = ctypes.windll.user32
    user32.keybd_event(VK_CONTROL, 0, 0, 0)
    user32.keybd_event(VK_V, 0, 0, 0)
    user32.keybd_event(VK_V, 0, KEYEVENTF_KEYUP, 0)
    user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


def _read_clipboard() -> str | None:
    win32clipboard.OpenClipboard()
    try:
        if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
            return win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
        return None
    except Exception:
        return None
    finally:
        win32clipboard.CloseClipboard()


def _write_clipboard(text: str) -> None:
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text, win32con.CF_UNICODETEXT)
    finally:
        win32clipboard.CloseClipboard()


def insert_text(text: str) -> None:
    if not text.strip():
        return
    original = _read_clipboard()
    _write_clipboard(text)
    sequence = ctypes.windll.user32.GetClipboardSequenceNumber()
    time.sleep(0.05)
    _send_ctrl_v()
    time.sleep(0.25)
    # only restore if the user has not copied something in the meantime
    if original is not None and ctypes.windll.user32.GetClipboardSequenceNumber() == sequence:
        _write_clipboard(original)
