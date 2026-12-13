"""Сценарии редактора через реальный HTTP. Рабочий журнал остаётся нетронутым."""
import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import tempfile
from threading import Thread

from lab11.examples import call
from .server import make_server
from .workflow import Desk, HERE


@contextmanager
def temporary_site():
    with tempfile.TemporaryDirectory() as folder:
        desk = Desk(Path(folder) / "feedback.sqlite3")
        with make_server(desk) as srv:
            thread = Thread(target=srv.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
            thread.start()
            try:
                yield desk, srv.server_address
            finally:
                srv.shutdown()
                thread.join()


def hashes():
    root = HERE.parent
    files = ("lab07/input_lr6/clean.json", "lab07/relevance_validation.json",
             "lab09/results/embeddings.json", "lab12/rules.json")
    return {f: hashlib.sha256((root / f).read_bytes()).hexdigest() for f in files}


def scenario(address):
    records = []

    def step(path, req, expected, result=None):
        status, out = call(address, json.dumps(req, ensure_ascii=False).encode(), path)
        if status != expected or (result and out.get("error", out.get("status")) != result):
            raise ValueError((path, status, out))
        records.append({"step":len(records)+1, "path":path, "input":req,
                        "http":status, "output":out})
        return out

    def editor(q, k, action, **data):
        return dict(article_id=q, candidate_id=k, actor="editor_demo", action=action, **data)

    def verify(n, action, reason):
        return dict(actor="reviewer_demo", event_id=n, action=action, reason=reason)

    q = {"article_id":"N003"}
    other = {"article_id":"N021"}
    step("/search", q, 200, "ok")
    step("/feedback", editor("N003","N004","select"), 201, "recorded")
    step("/feedback", editor("N003","N008","reject"), 201, "recorded")
    step("/feedback", editor("N003","N007","correct",proposed_relation="unrelated"),
         201, "pending_review")
    step("/search", q, 200, "ok")
    step("/search", other, 200, "ok")
    step("/feedback", editor("N021","N024","escalate",reason="unclear_context"),
         201, "pending_review")
    step("/feedback", editor("N021","N024","select"), 409, "review_pending")
    step("/queue", {"actor":"reviewer_demo"}, 200)
    step("/review", verify(3,"accept","source_confirms"), 201, "accepted")
    step("/review", verify(4,"exclude","not_enough_evidence"), 201, "excluded")
    step("/search", q, 200, "ok")
    step("/search", other, 200, "ok")
    step("/queue", {"actor":"reviewer_demo"}, 200)
    return records


def capture():
    before = hashes()
    with temporary_site() as (desk, address):
        records = scenario(address)
        with desk.transaction() as con:
            journal = [dict(x) for x in con.execute("SELECT * FROM events ORDER BY id")]
        _, restored = Desk(desk.path).dispatch("/search", {"article_id":"N003"})
    after = hashes()
    if (before != after or restored["shortlist"] != ["N004"] or len(journal) != 6
            or records[-1]["output"]["pending"]):
        raise ValueError("Нарушена целостность сценария")
    return {"scenario":"Учебные действия, выполненные программно на чистой базе",
            "before":before, "after":after, "requests":records, "journal":journal,
            "shortlist_after_restart":restored["shortlist"]}


def stable_view(value):
    if isinstance(value, dict):
        return {key:stable_view(v) for key,v in value.items() if key != "created_at"}
    if isinstance(value, list):
        return [stable_view(x) for x in value]
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = capture()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    else:
        saved = json.loads((HERE / "results/feedback_examples.json").read_text(encoding="utf-8"))
        if stable_view(saved) != stable_view(result):
            raise SystemExit("Отличие от эталона")
    print("OK: 14 HTTP requests, 6 events, 0 pending, unchanged data and model")


if __name__ == "__main__":
    main()
