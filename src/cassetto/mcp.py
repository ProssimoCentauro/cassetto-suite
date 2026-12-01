"""`cassetto mcp`: Cassetto's tools for AI agents, as an MCP server on stdin/stdout.

The agent panel inside Cassetto gives this server to the agent it starts. Any other MCP client can use it too
(Claude Code, VS Code, Claude Desktop…): it talks to the Cassetto that is running on this computer (`--port`,
CASSETTO_PORT, 8767 by default), so what an agent changes shows at once in the open project.

    {"mcpServers": {"cassetto": {"command": "cassetto", "args": ["mcp"]}}}

Messages are JSON-RPC 2.0, one per line (MCP's stdio transport). Only tools are offered.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

from . import __version__

PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
INSTRUCTIONS = (
    "Cassetto is a game design suite; these tools read and change the project open in it (the world in Plastico, "
    "the puzzle charts, the characters). Call cassetto_project first. Change the project through these tools rather "
    "than by editing its files: the person sees every change at once, and Plastico keeps the world's history. "
    "When cassetto_project says the game is held (game.in_use: its editor has it open), don't change the game in any "
    "way, with these tools or any other: ask the person whether they can close it, and wait until they say it is closed.")


class Cassetto:
    """The running Cassetto's tool API."""

    def __init__(self, port: int):
        self.base = f"http://127.0.0.1:{port}"

    def _req(self, method: str, path: str, body: dict | None = None, timeout: float = 120.0):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"X-Cassetto": "1", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8") or "null")
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8")).get("error") or str(e)
            except ValueError:
                msg = str(e)
            raise ToolError(msg) from e
        except (OSError, ValueError) as e:
            raise Unreachable(f"Cassetto isn't running on {self.base} ({e}). Start Cassetto and open the project, "
                              "then try again.") from e

    def tools(self) -> list[dict]:
        return self._req("GET", "/api/core/tools", timeout=10)["tools"]

    def call(self, name: str, args: dict):
        return self._req("POST", f"/api/core/tools/{name}", {"arguments": args})["result"]


class ToolError(Exception):
    pass


class Unreachable(ToolError):
    pass


OFFLINE_TOOL = {"name": "cassetto_project", "description": "The open Cassetto project (Cassetto isn't running now: "
                "start it, then call this).", "inputSchema": {"type": "object", "properties": {}}}


def _text(v) -> str:
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)


def _content(res) -> list[dict]:
    """A tool's result as MCP content: its text, and a picture (`_image`: {mime, data}) as an image block."""
    if isinstance(res, dict) and isinstance(res.get("_image"), dict):
        img, rest = res["_image"], {k: v for k, v in res.items() if k != "_image"}
        if img.get("data") and img.get("mime"):
            return [{"type": "text", "text": _text(rest)}, {"type": "image", "data": img["data"], "mimeType": img["mime"]}]
        res = rest
    return [{"type": "text", "text": _text(res)}]


def handle(msg: dict, app: Cassetto) -> dict | None:
    """The answer to one message (None for a notification)."""
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:
        return None          # notifications/initialized, cancelled…: nothing to answer
    ok = lambda r: {"jsonrpc": "2.0", "id": mid, "result": r}  # noqa: E731
    if method == "initialize":
        want = params.get("protocolVersion")
        return ok({"protocolVersion": want if want in PROTOCOLS else PROTOCOLS[0],
                   "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": "cassetto", "title": "Cassetto", "version": __version__},
                   "instructions": INSTRUCTIONS})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        try:
            tools = app.tools()
        except ToolError:
            tools = [OFFLINE_TOOL]
        return ok({"tools": [{k: t[k] for k in ("name", "description", "inputSchema", "annotations") if k in t} for t in tools]})
    if method == "tools/call":
        name, args = params.get("name", ""), params.get("arguments") or {}
        try:
            res = app.call(name, args)
        except ToolError as e:
            return ok({"content": [{"type": "text", "text": str(e)}], "isError": True})
        return ok({"content": _content(res), "isError": False})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Cassetto's MCP server doesn't do {method}."}}


def serve(port: int | None = None, stdin=None, stdout=None) -> int:
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    app = Cassetto(port or int(os.environ.get("CASSETTO_PORT") or 8767))
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "That isn't JSON."}}
        else:
            msgs = msg if isinstance(msg, list) else [msg]
            outs = [r for r in (handle(m, app) for m in msgs if isinstance(m, dict)) if r is not None]
            out = (outs if isinstance(msg, list) else outs[0]) if outs else None
        if out is not None:
            stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0


if __name__ == "__main__":       # `python -m cassetto.mcp --port N`: what the agent panel starts (quicker than the CLI)
    import argparse
    ap = argparse.ArgumentParser(prog="cassetto mcp")
    ap.add_argument("--port", type=int, default=int(os.environ.get("CASSETTO_PORT") or 8767))
    raise SystemExit(serve(ap.parse_args().port))
