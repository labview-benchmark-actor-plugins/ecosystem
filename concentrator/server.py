"""The local status server. It binds 127.0.0.1 only and serves the page, the JSON and an OpenAPI tool description for Open WebUI.

Open WebUI calls a *user* tool server from the browser, so the answers carry CORS headers for the configured origins only. The Host header
must name the loopback, so a page that rebinds its own name to 127.0.0.1 cannot read the status.
"""
import json
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from concentrator import __version__, render

HOST = "127.0.0.1"
MAX_AGE = 60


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
    """Recollects at most once per MAX_AGE seconds; concurrent requests wait for the one collection."""

    def __init__(self, collect, clock=time.monotonic, max_age=MAX_AGE, on_collect=None):
        self._collect, self._clock, self._max_age, self._on_collect = collect, clock, max_age, on_collect
        self._lock = threading.Lock()
        self._doc, self._at = None, None
        self.collections = 0

    def get(self):
        with self._lock:
            if self._doc is None or self._clock() - self._at >= self._max_age:
                self._doc = self._collect()
                self._at = self._clock()
                self.collections += 1
                if self._on_collect:
                    try:
                        self._on_collect(self._doc)
                    except OSError:
                        pass
            return self._doc


def make_handler(cache, origins):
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

        def do_GET(self):
            if not self._host_ok():
                return
            origin = self._origin()
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self._send(200, render.page(cache.get()), "text/html; charset=utf-8", origin)
            elif path == "/status.json":
                self._send(200, json.dumps(cache.get(), ensure_ascii=False), "application/json; charset=utf-8", origin)
            elif path == "/openapi.json":
                self._send(200, json.dumps(openapi(self.server.server_address[1])), "application/json; charset=utf-8", origin)
            else:
                self._send(404, "not found\n", "text/plain; charset=utf-8", origin)

        do_HEAD = do_GET

    return Handler


class LoopbackServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR would let a second server share a port in use; an exclusive bind refuses instead.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(port, cache, origins):
    """The address is fixed to the loopback; there is no host parameter on purpose."""
    return LoopbackServer((HOST, port), make_handler(cache, origins))


def serve(port, cache, origins, out=None):
    try:
        server = make_server(port, cache, origins)
    except OSError as e:
        print(f"ServeError: cannot listen on {HOST}:{port} ({e.strerror or e}); is the concentrator already serving?",
              file=sys.stderr)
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
    return 0
