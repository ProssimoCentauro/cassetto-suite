"""The app's local web server: the page (web/) and a small JSON API. Listens on 127.0.0.1 only;
requests that change anything must carry the X-Plastico header (a page on another site can't)."""
from __future__ import annotations

import json
import mimetypes
import re
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import WEB, WORLDS, apply, connectors, link, pictures, smoke, store
from .connectors.godot_files import is_godot_project
from .files import FileBusy

PORT = 8766
_scan_lock = threading.Lock()
_world_locks: dict[str, threading.Lock] = {}


def _wlock(wid: str) -> threading.Lock:
    with _scan_lock:
        return _world_locks.setdefault(wid, threading.Lock())


def _synced_charts(wid: str) -> dict | None:
    """Standalone: the copy of the puzzle charts Claude synced into worlds/<id>.charts.json."""
    return store.load_charts(wid)


_charts_source = _synced_charts


def set_charts_source(fn) -> None:
    """Where a world's puzzle charts come from: fn(world_id) -> {"charts": [...]} or None. A host app
    (Cassetto) points this at its live Puzzle Charts module; None goes back to the synced copy."""
    global _charts_source
    _charts_source = fn or _synced_charts


def world_bundle(wid: str, fresh: bool = False) -> dict:
    """The plan, the game as it is now (read by its connector, the plan brought in step with it), the puzzle
    charts, the changes waiting to be built and the ones that stay a plan, and what the link can do."""
    with _wlock(wid):
        world = store.load(wid)
        r = link.read(world, fresh=fresh)
        game = r["game"]
        log: list[str] = []
        if game and store.reconcile(world, game, log):
            world = store.save(world)
    p = apply.plan(world, game, settings=link.settings_of(world)) if game else {"changes": [], "plan_only": [], "build": None}
    last = apply.last_backup(wid)
    return {"world": world, "game": game, "game_error": r["error"] if world.get("godot") else "", "charts": _charts_source(wid),
            "changes": p["changes"], "plan_only": p["plan_only"], "capabilities": link.capabilities(world, r),
            "connectors": [c.info() for c in connectors.REGISTRY], "merged": log,
            "last_build": ({"time": last["time"], "report": last["report"]} if last else None),
            "uploads": sorted(p.stem for p in store.files_dir(wid).glob("*.jpg")) if store.files_dir(wid).exists() else []}


def game_search_folders() -> list[Path]:
    """Where "start from a game" looks: set by a host app (Cassetto keeps the person's choice); home by default."""
    return [Path.home()]


_search = game_search_folders


def set_game_search(fn) -> None:
    global _search
    _search = fn or game_search_folders


class Handler(BaseHTTPRequestHandler):
    server_version = "Plastico/0.1"

    def log_message(self, fmt, *args):  # quiet: only errors
        if args and isinstance(args[1], str) and args[1].startswith(("4", "5")):
            super().log_message(fmt, *args)

    # --- plumbing ---
    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, code: int = 200):
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8",
                   {"Cache-Control": "no-store"})

    def _err(self, code: int, msg: str):
        self._json({"error": msg}, code)

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 40 * 1024 * 1024:
            raise ValueError("too big")
        return self.rfile.read(n) if n else b""

    def _jbody(self) -> dict:
        raw = self._body()
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _route(self, method: str):
        if not self._host_ok():
            return self._err(403, "local use only")
        url = urlparse(self.path)
        path = url.path
        q = parse_qs(url.query)
        if method != "GET" and self.headers.get("X-Plastico") != "1":
            return self._err(403, "missing X-Plastico header")
        if path.startswith("/api/"):
            return handle(self, method, path[5:], q)
        if method != "GET":
            return self._err(405, "method not allowed")
        try:
            return self._static(path)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return self._err(500, f"{type(e).__name__}: {e}")

    def do_GET(self):
        self._route("GET")

    def do_HEAD(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")

    def do_DELETE(self):
        self._route("DELETE")

    # --- static files ---
    def _static(self, path: str):
        if path in ("/", ""):
            path = "/index.html"
        f = (WEB / path.lstrip("/")).resolve()
        if not f.is_relative_to(WEB.resolve()) or not f.is_file():
            return self._err(404, "not found")
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if f.suffix == ".js":
            ctype = "text/javascript; charset=utf-8"
        cache = "public, max-age=86400" if "/vendor/" in str(f) else "no-cache"
        self._send(200, f.read_bytes(), ctype, {"Cache-Control": cache})

    # --- API ---
    def _api(self, method: str, path: str, q: dict):
        return api(self, method, path, q)


def api(h, method: str, path: str, q: dict):
    """The JSON API, for any request object h with _json, _err, _send, _body and _jbody (this server's
    Handler, or a host app's)."""
    parts = [p for p in path.split("/") if p]
    if parts == ["worlds"] and method == "GET":
        return h._json({"worlds": store.list_worlds()})
    if parts == ["worlds"] and method == "POST":
        b = h._jbody()
        proj = (b.get("godot") or "").strip()
        if proj and not connectors.detect(Path(proj).expanduser()):
            return h._err(400, f"{proj} isn't a game Cassetto can read (no connector recognises it).")
        w = store.create(str(b.get("name") or "New world"), proj)
        return h._json(world_bundle(w["id"]))
    if parts in (["godot-projects"], ["games"]):
        found = connectors.find_games(_search())
        return h._json({"projects": found["games"], **found})
    if parts == ["mapping-guess"]:
        proj = Path(str((q.get("path") or [""])[0])).expanduser()
        if not is_godot_project(proj):
            return h._err(400, f"{proj} isn't a Godot project.")
        return h._json(connectors.suggest(proj))
    if len(parts) >= 2 and parts[0] == "worlds":
        wid = parts[1]
        if not store.ID_RE.match(wid):
            return h._err(400, "bad world id")
        if not store.exists(wid):
            return h._err(404, "no such world")
        rest = parts[2:]
        if not rest:
            if method == "GET":
                return h._json(world_bundle(wid))
            if method == "PUT":
                b = h._jbody()
                w = b.get("world") or {}
                w["id"] = wid
                proj = (w.get("godot") or "").strip()
                if proj and not Path(proj).expanduser().is_dir():
                    return h._err(400, f"There is no folder {proj}.")
                lk = w.get("link") if isinstance(w.get("link"), dict) else {}
                if lk.get("connector") and not connectors.get(lk["connector"]):
                    return h._err(400, f"No connector called {lk['connector']} (there are: {', '.join(connectors.ids())}).")
                _, errs = connectors.clean_mapping(lk.get("mapping"))
                if errs:
                    return h._err(400, "The mapping has problems: " + " ".join(errs))
                with _wlock(wid):
                    old = store.load(wid)
                    saved = store.save(w, b.get("rev"))
                relinked = old.get("godot") != saved.get("godot") or old.get("link") != saved.get("link")
                if relinked and (saved.get("godot") or old.get("godot")):
                    with _wlock(wid):
                        ch = _charts_source(wid) or {}
                        used = {n.get("scene") for c in ch.get("charts", []) for n in c.get("nodes", []) if n.get("scene")}
                        res = link.relink(wid, old, used=used)
                    return h._json({"rev": store.load(wid)["rev"], "updated": saved["updated"], "merged": res["log"]})
                return h._json({"rev": saved["rev"], "updated": saved["updated"]})
            if method == "DELETE":
                trash = store.remove(wid)
                return h._json({"ok": True, "trash": str(trash)})
        if rest == ["build"] and method == "POST":
            b = h._jbody()
            bundle = world_bundle(wid, fresh=True)
            if not bundle["game"]:
                return h._err(400, bundle["game_error"] or "This world isn't linked to a game.")
            bc = bundle["capabilities"].get("build") or {}
            if not bc.get("on"):
                return h._err(400, f"Nothing was built: {bc.get('reason', 'its connector does not build into this game.')}")
            with _wlock(wid):
                report = apply.build(Path(bundle["world"]["godot"]), bundle["world"], bundle["game"],
                                     list(b.get("ids") or []), dict(b.get("modes") or {}),
                                     settings=link.settings_of(bundle["world"]))
            out = world_bundle(wid, fresh=True)
            out["report"] = report
            return h._json(out)
        if rest == ["undo-build"] and method == "POST":
            res = apply.undo_last(wid)
            out = world_bundle(wid, fresh=True)
            out["undone"] = res
            return h._json(out)
        if rest == ["smoke"]:
            w = store.load(wid)
            if method == "POST":
                if not w.get("godot"):
                    return h._err(400, "This world isn't linked to a game.")
                cap = link.capabilities(w)
                return h._json(smoke.start(Path(w["godot"]), (cap.get("smoke") or {}).get("scene", "")))
            return h._json(smoke.status())
        if rest == ["refresh"] and method == "POST":
            with _wlock(wid):
                res = link.refresh(wid)
            out = world_bundle(wid)
            out["merged"] = res["log"]
            return h._json(out)
        if len(rest) >= 2 and rest[0] == "pictures":
            return picture(h, method, wid, rest[1:], q)
    return h._err(404, "no such API")

def picture(h, method: str, wid: str, rest: list[str], q: dict):
    sid = rest[0]
    if not re.match(r"^[A-Za-z0-9_]+$", sid):
        return h._err(400, "bad scene id")
    up = store.files_dir(wid) / f"{sid}.jpg"
    if method == "PUT":
        data = pictures.normalize_upload(h._body())
        up.parent.mkdir(parents=True, exist_ok=True)
        up.write_bytes(data)
        return h._json({"ok": True})
    if method == "DELETE":
        up.unlink(missing_ok=True)
        return h._json({"ok": True})
    phase = re.sub(r"\.jpg$", "", rest[1]) if len(rest) > 1 else "midnight"
    width = int((q.get("w") or ["0"])[0] or 0)
    data = None
    w = store.load(wid)
    if w.get("godot") and not up.exists():
        r = link.read(w)
        g = r["game"]
        con = connectors.get(g["connector"]) if g else None
        gs = (g or {}).get("scenes", {}).get(sid)
        if con and con.pictures(g) and gs and gs.get("exists") and Path(gs["file"]).is_file():
            try:
                data = pictures.render(Path(g["project"]), Path(gs["file"]), gs.get("kind") or "inside", phase)
            except Exception:  # noqa: BLE001 - a scene Plastico can't draw: no picture, not an error
                data = None
    if data is None and up.exists():
        data = up.read_bytes()
    if data is None:
        return h._err(404, "no picture")
    if width:
        data = pictures.thumbnail(data, max(64, min(width, 2000)))
    return h._send(200, data, "image/jpeg", {"Cache-Control": "no-cache"})




def handle(h, method: str, path: str, q: dict):
    """api(), with its errors turned into JSON answers the page understands."""
    try:
        return api(h, method, path, q)
    except store.Conflict as c:
        return h._json({"error": "conflict", "world": c.world}, 409)
    except apply.BuildError as e:
        return h._err(400, str(e))
    except (ValueError, KeyError) as e:
        return h._err(400, str(e))
    except FileNotFoundError as e:
        return h._err(404, str(e))
    except FileBusy as e:
        return h._err(503, str(e))
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return h._err(500, f"{type(e).__name__}: {e}")


def serve(port: int = PORT, open_browser: bool = True) -> None:
    WORLDS.mkdir(parents=True, exist_ok=True)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"Plastico is running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.4, _open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def _open(url: str) -> None:
    import shutil
    import subprocess
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    try:
        if chrome:   # a window of its own, like a desktop app
            subprocess.Popen([chrome, f"--app={url}", "--new-window"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        else:
            import webbrowser
            if not webbrowser.open(url):
                print(f"Open {url} in your browser.")
    except OSError:
        print(f"Open {url} in your browser.")
