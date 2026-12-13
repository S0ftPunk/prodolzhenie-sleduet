"""Локальная альфа-версия поиска продолжений. Запуск из корня проекта."""
import argparse
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from lab11.search import NewsSearch
from lab12.server import ReviewHandler
from lab12.workflow import Desk, Problem, RULES

HERE = Path(__file__).resolve().parent
DATABASE = HERE / "runtime" / "alpha.sqlite3"


class Alpha(Desk):
    def __init__(self, path=DATABASE, mode="normal"):
        engine = NewsSearch()
        if mode not in ("normal", "fallback", "outage"):
            raise ValueError(mode)
        if mode in ("fallback", "outage"):
            engine.dense = None
        if mode == "outage":
            engine.sparse = None
        super().__init__(path, engine)

    def health(self):
        main = self.engine.dense is not None
        backup = self.engine.sparse is not None
        state = "ready" if main else ("fallback" if backup else "unavailable")
        return (200 if main or backup else 503), {
            "status": state, "minilm": main, "tfidf": backup,
            "articles": len(self.engine.choices()), "rules_version": RULES["version"],
            "data_version": self.cfg["data_version"]}

    def _search(self, con, request):
        # Вызовы из Desk._pair используют исходный поиск без фильтра интерфейса.
        params = dict(request)
        later = params.pop("later_only", False)
        if type(later) is not bool:
            raise Problem(400, "invalid_later_only")
        result = super()._search(con, params)
        result.update(later_only=later, before_filter=len(result["items"]),
                      fallback=result["mode"] == "tfidf")
        if later:
            result["items"] = [card for card in result["items"]
                               if card["knowledge"]["chronology"] == "later"]
            if not result["items"]:
                result["status"] = "no_matches"
        # rank — место до фильтра. Отбор для статьи не зависит от фильтра дат.
        return result


class Handler(ReviewHandler):
    def do_GET(self):
        if self.path == "/health":
            return self.reply(*self.server.engine.health())
        if self.path in ("/", "/alpha.js"):
            name, mime = ("index.html", "text/html") if self.path == "/" else ("alpha.js", "text/javascript")
            return self.send_body(200, (HERE / name).read_bytes(), mime)
        if self.path == "/desk":
            self.path = "/"
        super().do_GET()


def make_server(desk, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.engine = desk
    return server


@contextmanager
def site(path, mode="normal"):
    with make_server(Alpha(path, mode)) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
        thread.start()
        try:
            yield server.server_address
        finally:
            server.shutdown()
            thread.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--open", action="store_true")
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--simulate-failure", action="store_const", const="fallback", dest="mode")
    flags.add_argument("--simulate-outage", action="store_const", const="outage", dest="mode")
    parser.set_defaults(mode="normal")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Допустимый порт от 1 до 65535")
    with make_server(Alpha(mode=args.mode), args.port) as httpd:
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
