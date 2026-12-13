"""Снять фактические ответы временного HTTP-сервера без изменения исходных файлов."""
import argparse
from contextlib import contextmanager
from http.client import HTTPConnection
import json
from pathlib import Path
import platform
from threading import Thread

from .server import make_server
from .search import NewsSearch, HERE


@contextmanager
def local_server(engine):
    with make_server(engine, 0) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
        thread.start()
        try:
            yield server.server_address
        finally:
            server.shutdown()
            thread.join()


def call(address, body, path="/search", method="POST", mime="application/json"):
    conn = HTTPConnection(*address, timeout=10)
    try:
        conn.request(method, path, body=body, headers={"Content-Type": mime})
        reply = conn.getresponse()
        data = reply.read().decode("utf-8")
        if reply.headers.get_content_type() == "application/json":
            return reply.status, json.loads(data)
        return reply.status, data
    finally:
        conn.close()


def capture():
    engine = NewsSearch()
    if engine.dense is None or engine.sparse is None:
        raise ValueError("Для съёмки всех сценариев нужны оба индекса")
    cases = []
    with local_server(engine) as address:
        def record(name, value, http, expected, ids=(), *, raw=False, path="/search",
                   method="POST", mime="application/json", setup="standard"):
            body = value if raw else json.dumps(value, ensure_ascii=False)
            code, answer = call(address, body.encode("utf-8"), path, method, mime)
            actual = answer.get("error", answer["status"])
            actual_ids = [card["id"] for card in answer["items"]]
            match = (code == http and actual == expected and actual_ids == list(ids)
                     and answer["human_decision_required"] is True)
            cases.append({"case": name, "setup": setup, "method": method, "path": path,
                          "content_type": mime, "raw_body" if raw else "input": value,
                          "expected": {"http": http, "result": expected, "ids": list(ids)},
                          "http_status": code, "output": answer, "passed": match})

        def article(value):
            return {"article_id": value}

        record("normal", article("N007"), 200, "ok", ["N008","N003","N004","N024","N021"])
        record("context", article("N003"), 200, "ok", ["N004","N007","N008"])
        record("spaces", article("  N021  "), 200, "ok", ["N024","N007"])
        record("empty", article(""), 400, "empty_article_id")
        record("blank", article("   "), 400, "empty_article_id")
        record("long", article("N0003"), 400, "article_id_too_long")
        record("number", article(42), 400, "article_id_must_be_string")
        record("null", article(None), 400, "article_id_must_be_string")
        record("array", [], 400, "object_required")
        record("missing", {}, 400, "article_id_required")
        record("extra", {"article_id":"N003","k":1}, 400, "unexpected_field")
        record("format", article("n003"), 400, "invalid_article_id")
        record("synonym", article("Игры в Токио"), 400, "article_id_too_long")
        record("english", article("Tokyo Olympics"), 400, "article_id_too_long")
        record("unknown", article("N999"), 404, "article_unavailable")
        record("outside", article("N001"), 404, "article_unavailable")
        record("bad_json", '{"article_id":', 400, "invalid_json", raw=True)
        record("large_body", " " * (engine.cfg["max_body_bytes"]+1), 413, "body_too_large", raw=True)
        record("content_type", article("N003"), 415, "json_required", mime="text/plain")
        record("path", {}, 404, "not_found", path="/other")
        record("method", "", 405, "method_not_allowed", method="GET", raw=True)

        # Меняем только состояние тестового экземпляра между завершёнными запросами.
        original = engine.catalog
        engine.catalog = {**original, "N004": dict(original["N004"], rights_status="unknown")}
        record("blocked", article("N003"), 200, "ok", ["N007","N008"], setup="block_N004")
        record("blocked_source", article("N004"), 404, "article_unavailable", setup="block_N004")
        engine.catalog = {"N003": original["N003"]}
        record("empty_pool", article("N003"), 200, "no_matches", setup="only_N003")
        engine.catalog = original
        engine.dense = None
        record("fallback", article("N003"), 200, "fallback",
               ["N007","N021","N008","N024","N004"], setup="no_dense")
        engine.sparse = None
        record("both_down", article("N003"), 503, "indexes_unavailable", setup="no_indexes")
    return {"python": platform.python_version(), "configuration": engine.cfg, "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = capture()
    bad = [row["case"] for row in report["cases"] if not row["passed"]]
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        saved = json.loads((HERE / "results/api_examples.json").read_text(encoding="utf-8"))
        if report["cases"] != saved["cases"] or report["configuration"] != saved["configuration"]:
            raise SystemExit("Responses differ from results/api_examples.json")
    if bad:
        raise SystemExit(f"Unexpected results: {bad}")
    print(f"OK: {len(report['cases'])} HTTP cases")


if __name__ == "__main__":
    main()
