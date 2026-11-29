"""A connection to an AI agent over the Agent Client Protocol (https://agentclientprotocol.com): JSON-RPC 2.0, one
message per line, on the stdin and stdout of the agent's process. Cassetto is the client.

Both sides send requests. Ours (initialize, session/new, session/prompt…) get their answer through a callback or
`request()`; the agent's (session/request_permission…) go to `on_request`, which answers them now or later with
`respond()`. Notifications (session/update) go to `on_notify`. The agent's stderr is kept, for the log.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from collections import deque
from typing import Callable


class RpcError(Exception):
    def __init__(self, code: int, message: str, data=None):
        super().__init__(message)
        self.code, self.data = code, data


class Closed(RpcError):
    def __init__(self, why: str = "The agent stopped."):
        super().__init__(-32099, why)


class Connection:
    def __init__(self, argv: list[str], cwd: str, env: dict[str, str] | None = None,
                 on_notify: Callable[[str, dict], None] | None = None,
                 on_request: Callable[[object, str, dict], None] | None = None,
                 on_exit: Callable[[int | None], None] | None = None):
        self.on_notify, self.on_request, self.on_exit = on_notify, on_request, on_exit
        self.log: deque[str] = deque(maxlen=400)
        self._next = 0
        self._wait: dict[int, Callable[[dict | None, RpcError | None], None]] = {}
        self._wlock = threading.Lock()
        self._lock = threading.Lock()
        self.closed = False
        full_env = {k: v for k, v in {**os.environ, **(env or {})}.items() if v is not None}   # None: taken out
        self.proc = subprocess.Popen(argv, cwd=cwd, env=full_env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, bufsize=0, start_new_session=True)
        threading.Thread(target=self._read, name="acp-out", daemon=True).start()
        threading.Thread(target=self._read_err, name="acp-err", daemon=True).start()

    # --- sending ---
    def _send(self, msg: dict) -> None:
        raw = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        with self._wlock:
            if self.closed or self.proc.stdin is None:
                raise Closed()
            try:
                self.proc.stdin.write(raw)
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError) as e:
                raise Closed(f"The agent stopped ({e}).") from e

    def call(self, method: str, params: dict, done: Callable[[dict | None, RpcError | None], None]) -> int:
        """Sends a request; `done(result, error)` runs on the reader thread when the answer comes."""
        with self._lock:
            self._next += 1
            mid = self._next
            self._wait[mid] = done
        try:
            self._send({"jsonrpc": "2.0", "id": mid, "method": method, "params": params})
        except Closed as e:
            with self._lock:
                self._wait.pop(mid, None)
            done(None, e)
        return mid

    def request(self, method: str, params: dict, timeout: float = 120.0) -> dict:
        """Sends a request and waits for its answer."""
        box: dict = {}
        ev = threading.Event()

        def done(res, err):
            box["res"], box["err"] = res, err
            ev.set()
        self.call(method, params, done)
        if not ev.wait(timeout):
            raise RpcError(-32098, f"The agent didn't answer {method} in {int(timeout)} s.")
        if box["err"] is not None:
            raise box["err"]
        return box["res"] if isinstance(box["res"], dict) else {}

    def notify(self, method: str, params: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def respond(self, mid, result=None, error: RpcError | None = None) -> None:
        msg = {"jsonrpc": "2.0", "id": mid}
        if error is not None:
            msg["error"] = {"code": error.code, "message": str(error)}
        else:
            msg["result"] = result if result is not None else {}
        try:
            self._send(msg)
        except Closed:
            pass

    # --- receiving ---
    def _read(self) -> None:
        out = self.proc.stdout
        assert out is not None
        for raw in out:
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                self.log.append(f"[stdout] {line[:2000]}")    # not ours: an agent printing to stdout
                continue
            for m in msg if isinstance(msg, list) else [msg]:
                if isinstance(m, dict):
                    self._dispatch(m)
        self._finish()

    def _dispatch(self, m: dict) -> None:
        if "method" in m:
            params = m.get("params") if isinstance(m.get("params"), dict) else {}
            if "id" in m and m["id"] is not None:
                if self.on_request is None:
                    self.respond(m["id"], error=RpcError(-32601, f"Cassetto doesn't do {m['method']}."))
                    return
                try:
                    self.on_request(m["id"], m["method"], params)
                except RpcError as e:
                    self.respond(m["id"], error=e)
                except Exception as e:  # noqa: BLE001
                    self.respond(m["id"], error=RpcError(-32603, f"{type(e).__name__}: {e}"))
            elif self.on_notify is not None:
                try:
                    self.on_notify(m["method"], params)
                except Exception as e:  # noqa: BLE001
                    self.log.append(f"[cassetto] couldn't take {m['method']}: {type(e).__name__}: {e}")
            return
        with self._lock:
            done = self._wait.pop(m.get("id"), None) if isinstance(m.get("id"), int) else None
        if done is None:
            return
        err = m.get("error")
        try:
            if isinstance(err, dict):
                done(None, RpcError(int(err.get("code", -32603)), str(err.get("message", "error")), err.get("data")))
            else:
                done(m.get("result"), None)
        except Exception as e:  # noqa: BLE001
            self.log.append(f"[cassetto] {type(e).__name__}: {e}")

    def _read_err(self) -> None:
        err = self.proc.stderr
        assert err is not None
        for raw in err:
            self.log.append(raw.decode("utf-8", "replace").rstrip()[:2000])

    def _finish(self) -> None:
        code = None
        try:
            code = self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        with self._lock:
            self.closed = True
            waiting, self._wait = list(self._wait.values()), {}
        for done in waiting:
            try:
                done(None, Closed())
            except Exception:  # noqa: BLE001
                pass
        if self.on_exit:
            self.on_exit(code)

    def close(self) -> None:
        """Stops the agent: closes its input, then terminates it (and what it started) if it doesn't go."""
        with self._wlock:
            self.closed = True
            try:
                if self.proc.stdin:
                    self.proc.stdin.close()
            except OSError:
                pass
        deadline = time.monotonic() + 2
        while self.proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        if self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, 15)
            except (OSError, AttributeError):
                self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(self.proc.pid, 9)
                except (OSError, AttributeError):
                    self.proc.kill()
