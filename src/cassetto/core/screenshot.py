"""The agent looks at Cassetto: a picture of Cassetto's own window, taken only when the person lets it (the eye button
above the agent panel) and only when the agent asks (the cassetto_screenshot tool). Never the rest of the desktop.

How the picture is taken:
- in Cassetto's own window, the window grabs itself (`core.grab_window`, set by app.py: a function giving PNG bytes);
- in a browser, the shell draws itself (web/shell/shell.js, with the vendored modern-screenshot): the server asks
  with a `core.capture` event and the shell sends the picture back (POST /api/core/capture).
The picture is kept with the conversation's attachments, and the agent panel shows it where the agent looked."""
from __future__ import annotations

import base64
import binascii
import secrets
import struct
import threading
import time

from .modules import Tool, schema, titled

WAIT = 12.0                      # seconds a page gets to send its picture
MAX_PICTURE = 12 * 1024 * 1024   # bytes of PNG/JPEG a page may send
MIMES = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}


class NotShared(ValueError):
    """The person hasn't let the agent see the window (said to the agent as the tool's answer)."""


class CaptureFailed(ValueError):
    """No window could take the picture."""


def mime_of(data: bytes) -> str:
    """image/png or image/jpeg from the bytes themselves; '' for anything else."""
    return next((m for sig, m in MIMES.items() if data.startswith(sig)), "")


def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    return (0, 0)


class Screen:
    """Whether the person lets the agent see Cassetto, and taking the picture."""

    def __init__(self, core):
        self.core = core
        self.shared = False             # the eye button (the panel says it, POST /api/agent/share)
        self._lock = threading.Lock()
        self._asked: dict[str, dict] = {}

    def share(self, on: bool) -> bool:
        self.shared = bool(on)
        return self.shared

    def capture(self) -> tuple[bytes, str]:
        """The picture: (bytes, how). Raises NotShared when the person hasn't allowed it, CaptureFailed when no
        window could take it."""
        if not self.shared:
            raise NotShared("The person hasn't let you see their screen: the eye button above Cassetto's agent panel is "
                            "off. Ask them to turn it on, or to describe what they see.")
        grab = getattr(self.core, "grab_window", None)
        if grab is not None:
            try:
                data = grab()
            except Exception as e:  # noqa: BLE001 - said to the agent; the browser way may still work
                data, why = b"", str(e)
            else:
                why = ""
            if data:
                return data, "window"
        else:
            why = ""
        rid = secrets.token_hex(6)
        slot = {"done": threading.Event(), "data": b"", "error": ""}
        with self._lock:
            self._asked[rid] = slot
        try:
            self.core.events.publish("core.capture", "core", id=rid)
            if not slot["done"].wait(WAIT):
                raise CaptureFailed("No Cassetto window answered in time: is Cassetto open on screen?"
                                   + (f" (The window's own picture failed: {why}.)" if why else ""))
            if slot["error"]:
                raise CaptureFailed(f"Cassetto couldn't draw its window: {slot['error']}")
            return slot["data"], "page"
        finally:
            with self._lock:
                self._asked.pop(rid, None)

    def answer(self, rid: str, data_url: str = "", error: str = "") -> bool:
        """A page sends the picture it was asked for (a data: URL of a PNG or JPEG), or why it couldn't. False when
        nothing asked for it (or it was answered already)."""
        with self._lock:
            slot = self._asked.get(str(rid or ""))
            if slot is None or slot["done"].is_set():
                return False
        if error:
            slot["error"] = str(error)[:300]
        else:
            head, _, b64 = str(data_url or "").partition(",")
            if not head.startswith("data:image/") or ";base64" not in head:
                raise ValueError("The picture is a data: URL of a PNG or JPEG.")
            try:
                data = base64.b64decode(b64, validate=True)
            except (binascii.Error, ValueError) as e:
                raise ValueError("The picture isn't base64.") from e
            if not mime_of(data):
                raise ValueError("The picture is a PNG or a JPEG.")
            if len(data) > MAX_PICTURE:
                raise ValueError("The picture is too big.")
            slot["data"] = data
        slot["done"].set()
        return True


def screen_tools(screen: Screen, agent) -> list[Tool]:
    def screenshot(a: dict) -> dict:
        data, how = screen.capture()
        mime = mime_of(data)
        name = time.strftime("cassetto-screen-%Y%m%d-%H%M%S") + (".png" if mime == "image/png" else ".jpg")
        label = agent.context_label() if agent else ""
        if agent is not None:
            agent.screen_shown(name, data, label)
        w, h = png_size(data)
        return {"screen": label or "Cassetto", **({"width": w, "height": h} if w else {}),
                "note": "A picture of Cassetto's window as the person sees it now.",
                "_image": {"mime": mime, "data": base64.b64encode(data).decode("ascii")}}
    return titled([
        Tool("cassetto_screenshot", "A picture of Cassetto's window as the person sees it now (Cassetto only, never the rest "
             "of their desktop), for when you need to see what they mean: a layout, a picture, where something is. Works "
             "only while they let you (the eye button above the agent panel); otherwise it says so. The panel shows them "
             "the picture you took.", schema(), screenshot, read_only=True),
    ], {"cassetto_screenshot": ("Looked at your screen", "")})
