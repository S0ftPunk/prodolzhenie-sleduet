"""Локальный HTTP-сервис поиска. Запуск из корня: python -m lab11.server"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .search import NewsSearch, error
from .page import render


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def reject_constant(value):
    raise ValueError(value)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(self.server.engine.cfg["timeout_seconds"])

    def log_message(self, fmt, *args):
        # Не записываем в журнал содержимое запросов.
        pass

    def send_body(self, code, data, mime):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def reply(self, code, payload):
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_body(code, data, "application/json")

    def do_GET(self):
        if self.path == "/search":
            return self.reply(*error(405, "method_not_allowed"))
        if self.path != "/" and not self.path.startswith("/?"):
            return self.reply(*error(404, "not_found"))
        query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        page = render(self.server.engine, query.get("article_id", ["N003"])[0])
        self.send_body(200, page.encode("utf-8"), "text/html")

    def do_POST(self):
        if self.path != "/search":
            return self.reply(*error(404, "not_found"))
        if self.headers.get_content_type() != "application/json":
            return self.reply(*error(415, "json_required"))
        sizes = self.headers.get_all("Content-Length", [])
        if not sizes:
            return self.reply(*error(411, "length_required"))
        if (len(sizes) != 1 or not sizes[0].isascii() or not sizes[0].isdigit()
                or len(sizes[0]) > 12 or "Transfer-Encoding" in self.headers):
            return self.reply(*error(400, "invalid_length"))
        length = int(sizes[0])
        if length > self.server.engine.cfg["max_body_bytes"]:
            return self.reply(*error(413, "body_too_large"))
        try:
            raw = self.rfile.read(length)
            if len(raw) != length:
                return self.reply(*error(400, "incomplete_body"))
            request = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                                 parse_constant=reject_constant)
        except TimeoutError:
            return self.reply(*error(408, "read_timeout"))
        except (ValueError, RecursionError):
            return self.reply(*error(400, "invalid_json"))
        self.reply(*self.server.engine.search(request))


def make_server(engine, port=None):
    cfg = engine.cfg
    server = ThreadingHTTPServer((cfg["host"], cfg["port"] if port is None else port), Handler)
    server.engine = engine
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true", help="Открыть страницу в браузере")
    parser.add_argument("--port", type=int, help="Порт локального сервера")
    parser.add_argument("--fallback", action="store_true", help="Имитировать отказ индекса MiniLM")
    args = parser.parse_args()
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("Допустимый порт от 1 до 65535")
    engine = NewsSearch()
    if args.fallback:
        engine.dense = None
    with make_server(engine, args.port) as httpd:
        url = "http://%s:%s/" % httpd.server_address
        print(url, "  (Ctrl+C)", flush=True)
        if args.open:
            import webbrowser
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
