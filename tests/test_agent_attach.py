"""Files attached to a message for the agent (photos, videos, any file): checked, linked or kept, sent as ACP
content blocks, shown again when the conversation is loaded, and only those files shown by the panel."""
from __future__ import annotations

import base64
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from test_agent import FAKE, answer_text, app, items, ready, until  # noqa: F401  (the app fixture)

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def fake(env=None):
    from cassetto.core.agent import registry
    registry.save({"agent": "fake", "custom": [{"id": "fake", "name": "Fake", "command": sys.executable, "args": [FAKE],
                                                "env": env or {}}]})


def http(srv, method, path, body=None, raw=None, headers=None):
    url = f"http://127.0.0.1:{srv.server_address[1]}{path}"
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method, headers={"X-Cassetto": "1", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), ""


@pytest.fixture
def files(tmp_path):
    d = tmp_path / "mine"
    d.mkdir()
    (d / "photo é.png").write_bytes(PNG)
    (d / "clip.mp4").write_bytes(b"\x00\x00\x00 ftypisom" + b"\x00" * 64)
    (d / "notes.txt").write_text("hello", encoding="utf-8")
    return d


def test_files_are_checked_all_or_nothing(files):
    from cassetto.core.agent import attach
    got = attach.describe([str(files / "photo é.png"), str(files / "clip.mp4"), str(files / "photo é.png")])
    assert [(f["name"], f["kind"]) for f in got] == [("photo é.png", "image"), ("clip.mp4", "video")]   # once each
    for bad, why in (([str(files / "nope.png")], "no such file"), ([str(files)], "folder"), (["rel/x.png"], "whole path"),
                     ([""], "empty"), ([str(files / "notes.txt")] * 0 + [str(files / f"n{i}") for i in range(20)], "Too many")):
        with pytest.raises(ValueError, match=why):
            attach.describe(bad)
    with pytest.raises(ValueError, match="list"):
        attach.describe("just/a/string")


def test_blocks_send_pictures_as_images_only_to_agents_that_take_them(files):
    from cassetto.core.agent import attach
    fs = attach.describe([str(files / "photo é.png"), str(files / "clip.mp4")])
    plain = attach.blocks(fs, {})
    assert plain[0]["type"] == "text" and plain[0]["text"].startswith("[Attached: ")
    assert [b["type"] for b in plain[1:]] == ["resource_link", "resource_link"]
    assert plain[1]["uri"] == (files / "photo é.png").as_uri() and "%C3%A9" in plain[1]["uri"]
    seeing = attach.blocks(fs, {"promptCapabilities": {"image": True}})
    assert seeing[1]["type"] == "image" and base64.b64decode(seeing[1]["data"]) == PNG and seeing[1]["mimeType"] == "image/png"
    assert seeing[2]["type"] == "resource_link" and seeing[2]["mimeType"] == "video/mp4"
    text, back = attach.split_attached("look at this\n" + attach.attached_line(fs))
    assert text == "look at this" and [f["name"] for f in back] == ["photo é.png", "clip.mp4"]


def test_uploads_are_kept_under_a_clean_name(home, monkeypatch):
    from cassetto.core.agent import attach
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / "cache"))
    f = attach.save_upload("../../evil/ra:w?.png", PNG)
    p = Path(f["path"])
    assert p.is_file() and p.read_bytes() == PNG and p.parent.parent == attach.upload_dir()
    assert p.name == "ra_w_.png" and f["kind"] == "image"
    with pytest.raises(ValueError, match="empty"):
        attach.save_upload("x.png", b"")


def test_a_message_with_files_reaches_the_agent(app, files):  # noqa: F811
    fake({"FAKE_AGENT_IMAGES": "1"})
    host = app.agent
    s, body, _ = http(app, "POST", "/api/agent/files", {"paths": [str(files / "photo é.png"), str(files / "clip.mp4")]})
    assert s == 200
    picked = json.loads(body)["files"]
    assert [f["kind"] for f in picked] == ["image", "video"]
    s, body, _ = http(app, "POST", "/api/agent/prompt", {"text": "", "files": [f["path"] for f in picked]})   # files alone
    assert s == 200
    until(lambda: ready(host) and "Got " in answer_text(host), what="the answer")
    said = answer_text(host)
    assert "image image/png" in said and "link clip.mp4 video/mp4" in said
    user = items(host, "user")[0]
    assert user["text"] == "" and [f["name"] for f in user["files"]] == ["photo é.png", "clip.mp4"]
    # the panel may show a picture attached here, and nothing else
    from urllib.parse import quote
    s, data, ctype = http(app, "GET", "/api/agent/attachment?path=" + quote(str(files / "photo é.png")))
    assert s == 200 and data == PNG and ctype == "image/png"
    assert http(app, "GET", "/api/agent/attachment?path=" + quote(str(files / "notes.txt")))[0] == 404
    assert http(app, "GET", "/api/agent/attachment?path=" + quote(str(files / "clip.mp4")))[0] == 415
    # a wrong file refuses the message, and nothing is sent
    s, body, _ = http(app, "POST", "/api/agent/prompt", {"text": "and this", "files": [str(files / "gone.png")]})
    assert s == 400 and "no such file" in json.loads(body)["error"]
    assert len(items(host, "user")) == 1


def test_a_dropped_or_pasted_file_is_uploaded(app, home, monkeypatch):  # noqa: F811
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / "cache"))
    fake()
    s, body, _ = http(app, "POST", "/api/agent/upload?name=" + "pasted%20image.png", raw=PNG,
                      headers={"Content-Type": "application/octet-stream"})
    assert s == 200
    f = json.loads(body)["file"]
    assert f["name"] == "pasted image.png" and Path(f["path"]).read_bytes() == PNG
    host = app.agent
    host.prompt("what is this?", files=[f["path"]])
    until(lambda: ready(host) and "Got " in answer_text(host), what="the answer")
    assert "link pasted image.png image/png" in answer_text(host)       # this agent takes no images: a link
    assert http(app, "POST", "/api/agent/upload?name=x.png", raw=b"")[0] == 400


def test_files_are_named_again_when_the_conversation_loads(app, core, home, files):  # noqa: F811
    att = str(files / "photo é.png")
    fake({"FAKE_AGENT_LOAD": "1", "FAKE_AGENT_ATTACHED": att})
    host = app.agent
    host.prompt("hello")
    until(lambda: ready(host) and "Hello!" in answer_text(host), what="the answer")
    store = home / "config" / "agent" / f"{core.project.id}.json"
    until(lambda: store.is_file() and '"agent"' in store.read_text(encoding="utf-8"), what="the conversation saved")
    host.disconnect()
    host.connect()
    until(lambda: ready(host) and items(host, "user") and items(host, "user")[0]["text"] == "an old question", what="the load")
    old = items(host, "user")[0]
    assert "[" not in old["text"] and [f["path"] for f in old["files"]] == [att]      # no "[Attached: …]", no "[x]"
    assert host.attached_path(att) is not None


def test_the_screen_label_names_every_module(app):  # noqa: F811
    s, body, _ = http(app, "POST", "/api/core/screen", {"module": "assets", "act": "1", "states": {}, "selected": {}})
    assert s == 200 and json.loads(body)["label"] == "Assets · Act 1"
    assert "looking at Assets" in app.agent.context_text()
