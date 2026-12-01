"""The agent's picture of Cassetto's window (cassetto_screenshot): only while the eye button allows it, from the window's
own grab or from a page, shown in the agent panel, and sent over MCP as an image."""
from __future__ import annotations

import base64
import struct
import threading
import zlib

import pytest

from cassetto.core.screenshot import CaptureFailed, NotShared, Screen, screen_tools
from cassetto.mcp import _content


def _png(w=4, h=3) -> bytes:
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class _Agent:
    def __init__(self):
        self.shown = []

    def context_label(self):
        return "Story · Night"

    def screen_shown(self, name, data, label):
        self.shown.append((name, data, label))


def test_no_picture_unless_the_person_allows_it(core):
    s = Screen(core)
    tool = screen_tools(s, _Agent())[0]
    with pytest.raises(NotShared, match="eye button"):
        tool.fn({})
    core.grab_window = lambda: _png()
    with pytest.raises(NotShared):
        tool.fn({})                                     # a window that could grab changes nothing


def test_the_window_s_own_picture_goes_to_the_agent_and_the_panel(core):
    s, agent = Screen(core), _Agent()
    s.share(True)
    core.grab_window = lambda: _png(5, 2)
    out = screen_tools(s, agent)[0].fn({})
    assert out["screen"] == "Story · Night" and (out["width"], out["height"]) == (5, 2)
    assert base64.b64decode(out["_image"]["data"]) == _png(5, 2) and out["_image"]["mime"] == "image/png"
    assert agent.shown[0][0].endswith(".png") and agent.shown[0][2] == "Story · Night"
    # over MCP: the words, then the picture as an image block (no base64 in the text)
    content = _content(out)
    assert [c["type"] for c in content] == ["text", "image"] and content[1]["mimeType"] == "image/png"
    assert "_image" not in content[0]["text"] and out["_image"]["data"] not in content[0]["text"]


def test_without_a_grab_a_page_draws_it(core):
    s = Screen(core)
    s.share(True)
    seen = []

    def page():                                         # the shell: it hears core.capture and posts its picture
        ev = core.events.wait(0, 5)
        for e in ev["events"]:
            if e["type"] == "core.capture":
                seen.append(e["data"]["id"])
                assert s.answer(e["data"]["id"], "data:image/png;base64," + base64.b64encode(_png()).decode())
    t = threading.Thread(target=page)
    t.start()
    data, how = s.capture()
    t.join()
    assert data == _png() and how == "page" and seen
    assert not s.answer(seen[0], "data:image/png;base64," + base64.b64encode(_png()).decode())   # answered already


def test_what_a_page_sends_is_checked(core, monkeypatch):
    s = Screen(core)
    s.share(True)
    monkeypatch.setattr("cassetto.core.screenshot.WAIT", 0.3)
    s._asked["x"] = {"done": threading.Event(), "data": b"", "error": ""}
    for bad, msg in (("text/plain,hi", "data: URL"), ("data:image/png;base64,@@@", "base64"),
                     ("data:image/png;base64," + base64.b64encode(b"<svg/>").decode(), "PNG or a JPEG")):
        with pytest.raises(ValueError, match=msg):
            s.answer("x", bad)
    assert not s.answer("nobody asked", "data:image/png;base64,")
    with pytest.raises(CaptureFailed, match="No Cassetto window answered"):
        s.capture()                                     # nobody answers


def test_the_server_routes(core, home):
    """The panel's eye sets it (POST /api/agent/share); a page answers (POST /api/core/capture); the tool is listed."""
    import json
    import urllib.request

    import test_story as T

    from cassetto.core.server import serve_in_thread
    T._setup(core, home)
    srv = serve_in_thread(core, 0)
    try:
        def post(path, body):
            req = urllib.request.Request(srv.url.rstrip("/") + path, json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "X-Cassetto": "1"})
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.loads(r.read())
        assert "cassetto_screenshot" in {t.name for t in core.tools()}
        assert post("/api/agent/share", {"on": True}) == {"shared": True} and srv.screen.shared
        assert srv.agent.screen is srv.screen and "cassetto_screenshot" in srv.agent.context_text()    # told with each message
        assert post("/api/core/capture", {"id": "nope", "data": ""}) == {"ok": False}
        assert post("/api/agent/share", {"on": "yes"}) == {"shared": False}      # only true turns it on
        assert "cassetto_screenshot" not in srv.agent.context_text()
    finally:
        srv.shutdown()
        srv.server_close()
