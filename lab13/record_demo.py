"""Запись реальных локальных запросов, без обращения к рабочему журналу."""
import argparse
import json
from pathlib import Path
import tempfile
import time

from lab11.examples import call
from lab12.examples import hashes, stable_view
from .server import HERE, site

RESULTS = HERE / "results"
QUERY = {"article_id": "N003", "later_only": True}
SELECT = {"article_id": "N003", "candidate_id": "N004",
          "actor": "editor_demo", "action": "select"}


def describe(answer):
    if "error" in answer:
        return [answer["error"], "Выберите исходную статью." if answer["error"] == "empty_article_id"
                else "Оба индекса недоступны. Требуется ручная проверка архива."]
    if "articles" in answer:
        return [f"Каталог: {answer['articles']} статей   •   Словарь: {answer['rules_version']}",
                f"MiniLM: {answer['minilm']}   •   TF-IDF: {answer['tfidf']}"]
    if "action" in answer:
        return [f"Событие № {answer['id']}  /  {answer['mode']}  /  {answer['action']}",
                f"{answer['article_id']} → {answer['candidate_id']}   •   selected={answer['selected']}",
                f"model_updated={answer['model_updated']}   catalog_updated={answer['catalog_updated']}"]
    lines = [answer["source"]["title"],
             f"{answer['mode']}   •   После фильтра: {len(answer['items'])} из {answer['before_filter']}",
             "В выдаче: " + (", ".join(x["id"] for x in answer["items"]) or "нет совпадений")]
    card = next((x for x in answer["items"] if x["id"] == "N004"), None)
    if card:
        lines += [f"N004   •   {card['published_at']}   •   место до фильтра: {card['rank']}",
                  card["title"], ", ".join(card["knowledge"]["topics"]),
                  card["revision_url"], card["rights_status"]]
    if answer["status"] == "no_matches":
        lines.append("Снимите фильтр по дате и повторите поиск.")
    lines.append("В отборе: " + (", ".join(answer["shortlist"]) or "пока пусто"))
    return lines


def record(pause=0, live=False):
    before = hashes()
    frames, steps = [], []
    stamp, start = int(time.time()), time.perf_counter()

    def emit(text, clear=False):
        data = ("\x1b[2J\x1b[H" if clear else "") + text.replace("\n", "\r\n") + "\r\n"
        frames.append([round(time.perf_counter()-start, 4), "o", data])
        if live:
            print(text, flush=True)

    def visit(name, body, code, status, ids=None, saved=None, error=None):
        path = "/health" if body is None else "/feedback" if "action" in body else "/search"
        method = "GET" if body is None else "POST"
        raw = json.dumps(body, ensure_ascii=False) if body is not None else ""
        title = f"{len(steps)+1:02d} / 11   {name}"
        request = (method + " " + path + "\n" + raw).rstrip()
        emit("ПРОДОЛЖЕНИЕ СЛЕДУЕТ   /   ALPHA 13\n\n" + title + "\n" + request, True)
        t = time.perf_counter()
        actual, out = call(addr, raw.encode() if raw else None, path, method)
        elapsed = round(1000*(time.perf_counter()-t), 3)
        if ((actual, out["status"], out.get("error")) != (code, status, error)
                or ids is not None and [c["id"] for c in out["items"]] != ids
                or saved is not None and out["shortlist"] != saved):
            raise ValueError((name, actual, out))
        if path == "/feedback" and (not out["selected"] or out["model_updated"] or out["catalog_updated"]):
            raise ValueError(out)
        response = f"HTTP {actual}   /   {out['status']}\n" + "\n".join(describe(out))
        emit("\n"+response)
        steps.append(dict(step=len(steps)+1, title=name, method=method, path=path, body=body,
                          http=actual, ms=elapsed, response=out))
        if pause:
            time.sleep(pause)

    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder)/"main.sqlite3"
        backup = Path(folder)/"backup.sqlite3"
        normal_ids = ["N004","N007","N008"]
        other_ids = ["N007","N021","N008","N004"]
        with site(db) as addr:
            visit("Готовность архива", None, 200, "ready")
            visit("Поиск продолжения новости о Токио", QUERY, 200, "ok", normal_ids, [])
            visit("Сохранение материала об Играх", SELECT, 201, "recorded")
        with site(db) as addr:
            visit("Проверка отбора после перезапуска", QUERY, 200, "ok", normal_ids, ["N004"])
            visit("Пустой идентификатор", {"article_id":""}, 400, "error", error="empty_article_id")
            visit("Поздних публикаций нет", {"article_id":"N021","later_only":True}, 200, "no_matches", [])
            visit("Повтор без фильтра по дате", {"article_id":"N021","later_only":False},
                  200, "ok", ["N024","N007"])
        with site(backup, "fallback") as addr:
            visit("MiniLM отключена, новая база", QUERY, 200, "fallback", other_ids, [])
            visit("Выбор в режиме TF-IDF", SELECT, 201, "recorded")
            visit("Проверка резервного отбора", QUERY, 200, "fallback", other_ids, ["N004"])
        with site(db, "outage") as addr:
            visit("Оба индекса отключены", QUERY, 503, "error", error="indexes_unavailable")
    after = hashes()
    if before != after:
        raise ValueError("Исходные файлы изменены")
    emit("\nСценарий проверен. Данные и векторы не изменились.")
    duration = round(time.perf_counter()-start, 4)
    header = dict(version=2, width=110, height=24, timestamp=stamp, duration=duration,
                  title="Продолжение следует · ЛР 13", env={"TERM":"xterm-256color"})
    report = dict(duration_seconds=duration, pause_seconds=pause, steps=steps, before=before, after=after)
    return report, [header]+frames


def save(folder, report, cast):
    folder.mkdir(parents=True, exist_ok=True)
    def write(ext, data):
        (folder/("walkthrough."+ext)).write_text(data, encoding="utf-8", newline="\n")
    write("json", json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    write("cast", "".join(json.dumps(f, ensure_ascii=False)+"\n" for f in cast))
    write("txt", "\n".join(f[2].replace("\x1b[2J\x1b[H","").replace("\r","") for f in cast[1:]))


def comparison(report):
    return stable_view({**report, "duration_seconds":0, "pause_seconds":0,
                        "steps":[{**s,"ms":0} for s in report["steps"]]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE/"runtime"/"replay")
    parser.add_argument("--pause", type=float, default=0)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not 0 <= args.pause <= 12:
        parser.error("Допустимая пауза от 0 до 12 секунд")
    report, cast = record(args.pause, live=not args.check)
    if args.check:
        original = json.loads((RESULTS/"walkthrough.json").read_text(encoding="utf-8"))
        if comparison(original) != comparison(report):
            raise SystemExit("Отличие от сохранённой записи")
        print("OK: 11 HTTP requests, restart, fallback, outage, unchanged hashes")
    else:
        save(args.out, report, cast)
        print(args.out, report["duration_seconds"], "s")


if __name__ == "__main__":
    main()
