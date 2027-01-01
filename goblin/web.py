"""The sweater. Read-only, except a rate-limited poke that never files tickets."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = Path(__file__).with_name("sweater.html").read_bytes()
COOLDOWN = 120
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                               "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


def make_server(agent, host: str, port: int) -> ThreadingHTTPServer:
    gate, last = threading.Lock(), [float("-inf")]

    class Handler(BaseHTTPRequestHandler):
        timeout = 15

        def reply(self, code, body, kind="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            for k, v in {**HEADERS, "Content-Type": kind, "Content-Length": str(len(data))}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/":
                self.reply(200, PAGE, "text/html; charset=utf-8")
            elif self.path == "/api/state":
                state = agent.state()
                for e in state["events"].values():
                    e.pop("ticket", None)  # the ticket repo may be private
                self.reply(200, state)
            else:
                self.reply(404, {"error": "nothing here but lint"})

        def do_POST(self):
            if self.path != "/poke":
                return self.reply(404, {"error": "nothing here but lint"})
            with gate:
                wait = COOLDOWN - (time.monotonic() - last[0])
                if wait > 0:
                    return self.reply(429, {"error": f"The goblin is sulking. Try again in {int(wait) + 1}s."})
                last[0] = time.monotonic()
            try:
                agent.patrol(act=False)
            except Exception as e:  # visitors get no internals
                print("poke failed:", repr(e), flush=True)
                return self.reply(500, {"error": "The goblin tripped over its own sleeves."})
            self.reply(200, {"ok": True})

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)


def serve(agent, host, port):
    print(f"sweater on http://{host}:{port}", flush=True)
    make_server(agent, host, port).serve_forever()
