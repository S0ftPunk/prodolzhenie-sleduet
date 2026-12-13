"""Сервер ЛР № 12. Из корня проекта выполните python -m lab12.server."""
import argparse
import json
from http.server import ThreadingHTTPServer

from lab11.server import Handler, reject_constant, unique_object
from .workflow import Desk, HERE, RULES


class ReviewHandler(Handler):
    def send_body(self, code, data, mime):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def fail(self, code, reason):
        self.reply(code, {"status": "error", "error": reason, "model_updated": False})

    def do_GET(self):
        if self.path in ("/", "/?view=review"):
            return self.send_body(200, (HERE / "index.html").read_bytes(), "text/html")
        if self.path == "/desk.js":
            return self.send_body(200, (HERE / "desk.js").read_bytes(), "text/javascript")
        if self.path == "/catalog":
            return self.reply(200, {"articles": self.server.engine.engine.choices(), "rules": RULES})
        self.fail(404, "not_found")

    def do_POST(self):
        if self.path not in ("/search", "/feedback", "/review", "/queue"):
            return self.fail(404, "not_found")
        if self.headers.get_content_type() != "application/json":
            return self.fail(415, "json_required")
        lengths = self.headers.get_all("Content-Length", [])
        if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                or len(lengths[0]) > 12 or "Transfer-Encoding" in self.headers):
            return self.fail(400, "invalid_length")
        n = int(lengths[0])
        if n > self.server.engine.cfg["max_body_bytes"]:
            return self.fail(413, "body_too_large")
        try:
            raw = self.rfile.read(n)
            if len(raw) != n:
                return self.fail(400, "incomplete_body")
            obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                             parse_constant=reject_constant)
        except (ValueError, RecursionError):
            return self.fail(400, "invalid_json")
        except TimeoutError:
            return self.fail(408, "read_timeout")
        self.reply(*self.server.engine.dispatch(self.path, obj))


def make_server(desk, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), ReviewHandler)
    server.engine = desk
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--fallback", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Допустимый порт от 1 до 65535")
    desk = Desk()
    if args.fallback:
        desk.engine.dense = None
    with make_server(desk, args.port) as httpd:
        url = "http://%s:%s/" % httpd.server_address
        print(url, " (Ctrl+C)", flush=True)
        if args.open:
            import webbrowser
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
