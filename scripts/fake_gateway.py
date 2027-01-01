"""Local stand-in for the Sprites gateway: GitHub issues plus a scripted model.

It copies the documented URL shape. The JSON of /list is only partly documented,
so check it against `sprite-env connectors list` on a real Sprite.
"""
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


def make(port=0, host="127.0.0.1"):
    issues, comments, seen, control = [], {}, [], {"fail": False, "quotes": [], "allow": None, "lose_reply": False, "break": 0}

    class H(BaseHTTPRequestHandler):
        def reply(self, code, obj):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def route(self):
            u = urlsplit(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n)) if n else None
            seen.append({"method": self.command, "path": u.path, "auth": self.headers.get("Authorization")})
            base = f"http://{self.headers.get('Host')}/v1/gateway"
            if control["fail"] and u.path != "/__control":
                return self.reply(403, {"message": "connection denies all sprites by default"})
            if u.path == "/__control":  # rehearsals only
                control.update(body or {})
                for n, state in (control.pop("states", None) or {}).items():
                    issues[int(n) - 1]["state"] = state
                return self.reply(200, {"issues": issues, "comments": comments, "seen": seen})
            if u.path == "/v1/gateway/list":
                return self.reply(200, {"connections": [{"gateway_base_url": f"{base}/{p}/conn_fake"}
                                                        for p in ("github", "openrouter")]})
            if u.path.endswith("/openrouter/conn_fake/chat/completions"):
                text = json.dumps({"deadline_quotes": control["quotes"], "heckle": "Knit faster."})
                return self.reply(200, {"choices": [{"message": {"content": text}}]})
            inner = u.path.replace("/v1/gateway/github/conn_fake", "", 1)
            if control["allow"] is not None and not any(
                    inner.startswith(a[:-1]) if a.endswith("*") else inner == a for a in control["allow"]):
                return self.reply(403, {"message": "endpoint not allowed"})
            if control["break"]:
                control["break"] -= 1
                return self.reply(502, {})
            m = re.fullmatch(r"/v1/gateway/github/conn_fake/repos/[\w.-]+/[\w.-]+/issues(?:/(\d+)(/comments)?)?", u.path)
            if not m:
                return self.reply(404, {})
            num = int(m.group(1) or 0)
            if num > len(issues):
                return self.reply(404, {})
            rows = comments.setdefault(num, []) if m.group(2) else issues
            if self.command == "GET":
                if num and not m.group(2):
                    return self.reply(200, issues[num - 1])
                page = int(parse_qs(u.query).get("page", ["1"])[0])
                return self.reply(200, rows[(page - 1) * 100:page * 100])
            if not num:
                body = {**body, "number": len(issues) + 1, "state": "open",
                        "html_url": f"https://example.invalid/issues/{len(issues) + 1}"}
            rows.append(body)
            if control["lose_reply"]:  # GitHub did it, but the answer never arrives
                control["lose_reply"] = False
                return self.reply(502, {})
            self.reply(201, body)

        do_GET = do_POST = route

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer((host, port), H)
    srv.issues, srv.comments, srv.seen, srv.control = issues, comments, seen, control
    return srv


if __name__ == "__main__":
    s = make(int(sys.argv[1]) if len(sys.argv) > 1 else 8099)
    print("fake gateway on", s.server_address, flush=True)
    s.serve_forever()
