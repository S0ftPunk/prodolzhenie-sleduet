"""Проверки ЛР № 14 на копиях в памяти и временных базах SQLite."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from lab11.examples import call
from lab12.examples import hashes
from lab12.workflow import RULES, topics
from lab13.server import Alpha, site

HERE = Path(__file__).resolve().parent
SAVED = HERE / "results" / "checks.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def measure(db, mode, pairs):
    desk = Alpha(db, mode)
    rows = {}
    for q in sorted(desk.engine.catalog):
        for later in (False, True):
            code, out = desk.dispatch("/search", {"article_id":q, "later_only":later})
            require(code == 200 and out["fallback"] == (mode == "fallback"), q)
            items = out["items"]
            ids = [card["id"] for card in items]
            grades = [pairs[tuple(sorted([q, k]))] for k in ids]
            require(q not in ids and len(ids) == len(set(ids)), q)
            require(all(card["rights_status"] == "allowed_with_attribution" for card in items), q)
            if later:
                require(all(card["published_at"] > out["source"]["published_at"] for card in items), q)
            rows.setdefault(q, {})["later" if later else "all"] = {
                "status":out["status"], "ids":ids, "grades":grades,
                "positive_in_top3":any(grades[:3]),
                "topics":[x["knowledge"]["topics"] for x in items],
                "rank_before_filter":[x["rank"] for x in items]}
    return rows


def guards(db, mode):
    desk = Alpha(db, mode)
    query = {"article_id":"N003"}
    select = dict(query, candidate_id="N004", actor="editor_demo", action="select")
    card = desk.engine.catalog["N004"]
    details = {}
    require("N004" in [x["id"] for x in desk.dispatch("/search",query)[1]["items"]],mode)
    for field, value in (("rights_status", "unknown"), ("author_credit", "")):
        saved = card[field]
        card[field] = value
        shown = [x["id"] for x in desk.dispatch("/search",query)[1]["items"]]
        selection = desk.dispatch("/feedback",select)[0]
        source = desk.dispatch("/search",{"article_id":"N004"})[0]
        listed = any(x["id"]=="N004" for x in desk.engine.choices())
        require(not listed and "N004" not in shown and source == selection == 404, field)
        details[field] = {"listed":listed, "shown":shown, "as_source":source, "select":selection}
        card[field] = saved
    return details


def http_checks(db):
    result = {}
    with site(db) as addr:
        require(addr[0]=="127.0.0.1", "Неверный адрес")
        result["host"] = addr[0]

        def send(key, data, expected, path="/search"):
            code, out = call(addr, json.dumps(data).encode(), path)
            require((code,out.get("error",out["status"])) == expected, key)
            result[key] = list(expected)
            return out

        send("text_query", {"article_id":"Tokyo Olympics"}, (400,"article_id_too_long"))
        send("missing", {"article_id":"N999"}, (404,"article_unavailable"))
        selection = dict(article_id="N003", candidate_id="N004", action="select", actor="editor_demo")
        send("extra_field",dict(selection, note="test"),(400,"invalid_fields"),"/feedback")
        send("wrong_role",dict(selection, actor="reviewer_demo"),(403,"editor_required"),"/feedback")
        event = send("escalation",dict(selection,action="escalate",reason="unclear_context"),
                     (201,"pending_review"),"/feedback")
        require(event["id"] == 1 and not event["model_updated"] and not event["catalog_updated"],"Журнал")
        send("frozen",selection,(409,"review_pending"),"/feedback")
        review = dict(actor="reviewer_demo", action="exclude", reason="not_enough_evidence", event_id=1)
        send("exclude",review,(201,"excluded"),"/review")
        send("repeat_review",review,(409,"not_pending"),"/review")
        send("blocked",selection,(409,"pair_excluded"),"/feedback")
    with site(db,"outage") as addr:
        send("outage",{"article_id":"N003"},(503,"indexes_unavailable"))
    return result


def run():
    before = hashes()
    labels = json.loads((HERE.parent/"lab07/relevance_validation.json").read_text(encoding="utf-8"))
    pairs = {tuple(sorted([p["a"],p["b"]])):p["grade"] for p in labels["pairs"]}
    require(len(pairs)==15, "Разметка")
    with tempfile.TemporaryDirectory() as work:
        base = Path(work)
        modes = ("normal","fallback")
        ranks = {m:measure(base/(m+".db"),m,pairs) for m in modes}
        guards_by_mode = {m:guards(base/("rights-"+m+".db"),m) for m in modes}
        http = http_checks(base/"checks.db")
    counts = {}
    for mode, queries in ranks.items():
        counts[mode] = {}
        for variant in ("all","later"):
            rows = [x[variant] for x in queries.values()]
            counts[mode][variant] = dict(
                top3=sum(x["positive_in_top3"] for x in rows),
                empty=sum(not x["ids"] for x in rows),
                grade_zero=sum(x["grades"].count(0) for x in rows),
                returned=sum(len(x["ids"]) for x in rows))
    probes = {text:sorted(topics(text)) for text in
              ("Олимпиада в Токио 2020", "Tokyo Olympics 2020", "Не про Brexit", "Токио 2020")}
    require(before==hashes(), "Изменились исходные данные")
    files = ("lab13/server.py","lab12/workflow.py","lab11/search.py","lab10/check_architecture.py")
    return dict(rules=RULES["version"], inputs=before,
                components={f:hashlib.sha256((HERE.parent/f).read_bytes()).hexdigest() for f in files},
                counts=counts, queries=ranks, access=guards_by_mode, api=http, dictionary=probes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    data = run()
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n", encoding="utf-8",newline="\n")
    else:
        require(data==json.loads(SAVED.read_text(encoding="utf-8")), "Есть расхождение с протоколом")
    print(json.dumps(data["counts"],indent=2))
    print("OK: 24 searches, 4 access checks, 10 HTTP cases, 4 dictionary probes")
