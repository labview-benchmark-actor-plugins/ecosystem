"""The local status server. It binds 127.0.0.1 only and serves the page, the JSON and an OpenAPI tool description for Open WebUI.

Open WebUI calls a *user* tool server from the browser, so the answers carry CORS headers for the configured origins only. The Host header
must name the loopback, so a page that rebinds its own name to 127.0.0.1 cannot read the status.

`stop` ends the server this configuration started: `serve` records its port and a random token in the state file, which only the
user can read, and only a POST to /stop carrying that token shuts it down. No other process is ever signalled.
"""
import hmac
import http.client
import json
import logging
import secrets
import socket
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from concentrator import __version__, config, render

HOST = "127.0.0.1"
MAX_AGE = 60
STOP_PATH = "/stop"
STOP_HEADER = "X-Concentrator-Stop"
STOP_WAIT = 10.0


def openapi(port):
    return {
        "openapi": "3.1.0",
        "info": {"title": "Ecosystem status", "version": __version__,
                 "description": "The concentrated status of the ecosystem, collected on the operator's laptop. Metadata only."},
        "servers": [{"url": f"http://{HOST}:{port}"}],
        "paths": {"/status.json": {"get": {
            "operationId": "getEcosystemStatus",
            "summary": "Get the ecosystem status",
            "description": "Member CI and releases, the handoff rows, Copilot billing, workstation and laptop health, and requirement "
                           "counts. Each section is ok or unknown with a reason. Times are the laptop's local time.",
            "responses": {"200": {"description": "The status document",
                                  "content": {"application/json": {"schema": {"type": "object"}}}}},
        }}},
    }


class StatusCache:
    """Wait for the first document; serve the last one while a single worker refreshes it."""

    def __init__(self, collect, clock=time.monotonic, max_age=MAX_AGE, on_collect=None):
        self._collect, self._clock, self._max_age, self._on_collect = collect, clock, max_age, on_collect
        self._lock = threading.Lock()
        self._doc, self._worker = None, None
        self._next_refresh = 0
        self.collections = 0

    def _load(self):
        doc = self._collect()
        if self._on_collect:
            try:
                self._on_collect(doc)
            except OSError as exc:
                logging.getLogger(__name__).warning("Could not write status files: %s", exc)
        return doc

    def _publish(self, doc):
        self._doc = doc
        self._next_refresh = self._clock() + self._max_age
        self.collections += 1

    def _refresh(self):
        try:
            doc = self._load()
        except OSError as exc:
            logging.getLogger(__name__).warning("Status refresh failed; keeping the last document: %s", exc)
            return
        with self._lock:
            self._publish(doc)

    def get(self):
        with self._lock:
            if self._doc is None:
                self._publish(self._load())
            elif self._clock() >= self._next_refresh and (self._worker is None or not self._worker.is_alive()):
                self._worker = threading.Thread(target=self._refresh, name="status-refresh", daemon=True)
                self._worker.start()
                # Rate-limit attempts even when the background collection fails.
                self._next_refresh = self._clock() + self._max_age
            return self._doc


def make_handler(cache, origins, token=None, display="full", mask=None):
    allowed = frozenset(o.rstrip("/") for o in origins)

    class Handler(BaseHTTPRequestHandler):
        server_version = f"ecosystem-concentrator/{__version__}"
        sys_version = ""

        def log_message(self, format, *args):
            pass

        def _origin(self):
            origin = self.headers.get("Origin", "")
            return origin if origin in allowed else None

        def _cors(self, origin):
            self.send_header("Vary", "Origin")
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
                self.send_header("Access-Control-Allow-Private-Network", "true")
                self.send_header("Access-Control-Max-Age", "600")

        def _send(self, code, body, ctype, origin=None):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self._cors(origin)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def _host_ok(self):
            port = self.server.server_address[1]
            if self.headers.get("Host", "").lower() in (f"{HOST}:{port}", f"localhost:{port}"):
                return True
            self._send(403, "forbidden host\n", "text/plain; charset=utf-8")
            return False

        def do_OPTIONS(self):
            if not self._host_ok():
                return
            origin = self._origin()
            if origin is None:
                self._send(403, "origin not allowed\n", "text/plain; charset=utf-8")
                return
            self.send_response(204)
            self._cors(origin)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _doc(self, query):
            """`?view=public` narrows a full display; nothing widens a public one."""
            asked = urllib.parse.parse_qs(query).get("view", [])
            return render.for_display(cache.get(), "public" if display == "public" or "public" in asked else "full", mask)

        def do_GET(self):
            if not self._host_ok():
                return
            origin = self._origin()
            path, _, query = self.path.partition("?")
            if path in ("/", "/index.html"):
                self._send(200, render.page(self._doc(query)), "text/html; charset=utf-8", origin)
            elif path == "/status.json":
                self._send(200, json.dumps(self._doc(query), ensure_ascii=False), "application/json; charset=utf-8", origin)
            elif path == "/openapi.json":
                self._send(200, json.dumps(openapi(self.server.server_address[1])), "application/json; charset=utf-8", origin)
            else:
                self._send(404, "not found\n", "text/plain; charset=utf-8", origin)

        do_HEAD = do_GET

        def do_POST(self):
            if not self._host_ok():
                return
            given = self.headers.get(STOP_HEADER, "").encode("utf-8", "replace")
            if self.path != STOP_PATH or not token or not hmac.compare_digest(given, token.encode("ascii")):
                self._send(403, "forbidden\n", "text/plain; charset=utf-8")
                return
            self._send(204, b"", "text/plain; charset=utf-8")
            threading.Thread(target=self.server.shutdown, name="stop", daemon=True).start()

    return Handler


class LoopbackServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR would let a second server share a port in use; an exclusive bind refuses instead.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(port, cache, origins, token=None, display="full", mask=None):
    """The address is fixed to the loopback; there is no host parameter on purpose."""
    return LoopbackServer((HOST, port), make_handler(cache, origins, token, display, mask))


def _read_state(path):
    state = json.loads(Path(path).read_text(encoding="utf-8"))
    return int(state["port"]), str(state["token"])


def _drop(path):
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def _forget(path, token):
    """Removes the state file if it is still this server's."""
    try:
        if _read_state(path)[1] == token:
            Path(path).unlink()
    except (OSError, ValueError, KeyError, TypeError):
        pass


def serve(port, cache, origins, out=None, state_file=None, display="full", mask=None):
    token = secrets.token_hex(16)
    try:
        server = make_server(port, cache, origins, token, display, mask)
    except OSError as e:
        print(f"ServeError: cannot listen on {HOST}:{port} ({e.strerror or e}); is the concentrator already serving?",
              file=sys.stderr)
        return 2
    if state_file is not None:
        try:
            Path(state_file).parent.mkdir(parents=True, exist_ok=True)
            state = {"port": server.server_address[1], "token": token}
            config.write_atomic(state_file, json.dumps(state).encode("utf-8"))
        except OSError as e:
            server.server_close()
            print(f"ServeError: cannot record the server in {state_file} ({e.strerror or e})", file=sys.stderr)
            return 2
    threading.Thread(target=cache.get, name="first-collection", daemon=True).start()
    out = out if out is not None else sys.stdout
    if out is not None:
        try:
            print(f"Serving the ecosystem status on http://{HOST}:{server.server_address[1]}/ (Ctrl+C stops it)", file=out, flush=True)
        except (OSError, ValueError):
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if state_file is not None:
            _forget(state_file, token)
    return 0


def stop(state_file, wait=STOP_WAIT):
    """Stops the server recorded in `state_file` and waits until it is gone. Returns (exit code, one line)."""
    path = Path(state_file)
    try:
        port, token = _read_state(path)
    except FileNotFoundError:
        return 0, "no concentrator server is running"
    except (OSError, ValueError, KeyError, TypeError):
        _drop(path)
        return 0, f"removed the unreadable {path.name}; no server is recorded"
    conn = http.client.HTTPConnection(HOST, port, timeout=5)
    try:
        conn.request("POST", STOP_PATH, headers={STOP_HEADER: token})
        code = conn.getresponse().status
    except OSError:
        _drop(path)
        return 0, f"no server answered on {HOST}:{port}; removed the stale {path.name}"
    finally:
        conn.close()
    if code != 204:
        return 1, f"the server on {HOST}:{port} refused to stop (HTTP {code})"
    end = time.monotonic() + wait
    while path.exists() and time.monotonic() < end:
        time.sleep(0.1)
    if path.exists():
        return 1, f"the server on {HOST}:{port} did not stop within {wait:g} s"
    return 0, f"stopped the concentrator server on {HOST}:{port}"
