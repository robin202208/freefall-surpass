"""Turn Freefall's planned OS events into the Python executed in an OSWorld VM.

OSWorld's `pyautogui` action space runs a Python snippet *inside the guest* via
its controller.  This is the only translation from Freefall's platform-neutral
event plan to the guest's PyAutoGUI calls.  Keep it pure and testable: no
OSWorld package is imported here.
"""

from __future__ import annotations

from freefall.act.events import OSEvent


# PyAutoGUI key names differ from the names Freefall's parser uses.  The values
# are the names in PyAutoGUI.KEYBOARD_KEYS (it also accepts single characters).
_KEY_NAMES = {
    "return": "enter",
    "escape": "esc",
    "forwarddelete": "delete",
    "cmd": "win",
    "command": "win",
    "super": "win",
    "win": "win",
    "option": "alt",
    "alt": "alt",
    "control": "ctrl",
    "ctrl": "ctrl",
    "shift": "shift",
    "enter": "enter",
    "tab": "tab",
    "space": "space",
    "backspace": "backspace",
    "delete": "delete",
    "home": "home",
    "end": "end",
    "pageup": "pageup",
    "pagedown": "pagedown",
    "left": "left",
    "right": "right",
    "up": "up",
    "down": "down",
    "capslock": "capslock",
    "fn": "fn",
}


def _key(name: str | None) -> str:
    """A PyAutoGUI key name. Unknown single characters pass through unchanged."""
    if not name:
        return ""
    lower = name.lower()
    if lower in _KEY_NAMES:
        return _KEY_NAMES[lower]
    if lower.startswith("f") and lower[1:].isdigit():
        return lower
    return lower


def _text_literal(text: str) -> str:
    """A Python string literal. `repr` is deterministic and quote-aware."""
    return repr(text)


def script_for_events(events: list[OSEvent]) -> str:
    """The guest-side Python script for one Freefall command's OS events.

    Mouse events carry screen points because they were mapped by
    `Mapping.for_frame` before getting here.  Text is pasted from the clipboard:
    PyAutoGUI's `write` is ASCII-only on Linux.  The clipboard is intentionally
    used only for the `type` command, just like the existing OSWorld agents.
    """
    lines = ["import time", "import pyautogui", "import pyperclip", "pyautogui.FAILSAFE = False", "pyautogui.PAUSE = 0"]
    pending_text: list[str] = []

    def flush_text() -> None:
        if not pending_text:
            return
        text = "".join(pending_text)
        lines.append(f"pyperclip.copy({_text_literal(text)})")
        lines.append("pyautogui.hotkey('ctrl', 'v')")
        pending_text.clear()

    for event in events:
        kind = event.kind
        if kind == "unicode":
            pending_text.append(event.text or "")
            continue
        flush_text()
        if kind == "mouse_move":
            lines.append(f"pyautogui.moveTo({event.x:.1f}, {event.y:.1f}, duration=0)")
        elif kind == "mouse_down":
            lines.append(
                f"pyautogui.mouseDown(x={event.x:.1f}, y={event.y:.1f}, button={event.button!r})"
                if event.x is not None and event.y is not None
                else f"pyautogui.mouseDown(button={event.button!r})"
            )
        elif kind == "mouse_up":
            lines.append(
                f"pyautogui.mouseUp(x={event.x:.1f}, y={event.y:.1f}, button={event.button!r})"
                if event.x is not None and event.y is not None
                else f"pyautogui.mouseUp(button={event.button!r})"
            )
        elif kind == "mouse_drag":
            lines.append(f"pyautogui.moveTo({event.x:.1f}, {event.y:.1f}, duration=0)")
        elif kind == "scroll":
            if event.x is not None and event.y is not None:
                lines.append(f"pyautogui.moveTo({event.x:.1f}, {event.y:.1f}, duration=0)")
            # Freefall's dy is already in wheel lines with PyAutoGUI's sign:
            # positive scrolls up, negative scrolls down.
            if event.dy:
                lines.append(f"pyautogui.scroll({int(event.dy)})")
            if event.dx:
                lines.append(f"pyautogui.hscroll({int(event.dx)})")
        elif kind == "key_down":
            lines.append(f"pyautogui.keyDown({_key(event.key)!r})")
        elif kind == "key_up":
            lines.append(f"pyautogui.keyUp({_key(event.key)!r})")
        elif kind == "sleep":
            lines.append(f"time.sleep({event.ms / 1000.0:.3f})")
        else:
            raise ValueError(f"unknown OS event kind: {kind!r}")
    flush_text()
    return "\n".join(lines)
