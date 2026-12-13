"""Правила редакторской проверки и локальный журнал. Поисковый индекс доступен только для чтения."""
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from lab11.search import NewsSearch

HERE = Path(__file__).resolve().parent
RULES = json.loads((HERE / "rules.json").read_text(encoding="utf-8"))
DATABASE = HERE / "runtime" / "feedback.sqlite3"


class Problem(Exception):
    def __init__(self, status, code):
        self.status = status
        self.code = code
        super().__init__(code)


def require(ok, code="invalid_fields", status=400):
    if not ok:
        raise Problem(status, code)


def topics(title):
    words = set(re.findall(r"[а-яa-z0-9]+", title.lower().replace("ё", "е")))
    return {entry["name"] for entry in RULES["topics"]
            if all(words.intersection(group) for group in entry["required"])}


def knowledge(source, candidate):
    common = sorted(topics(source["title"]) & topics(candidate["title"]))
    first, second = source["published_at"], candidate["published_at"]
    return {"topics": common, "evidence": "shared_topic" if common else "unverified",
            "chronology": "earlier" if second < first else "later" if second > first else "same_day"}


class Desk:
    def __init__(self, database=DATABASE, engine=None):
        self.engine = engine or NewsSearch()
        self.cfg = self.engine.cfg
        self.path = Path(database)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY, created_at TEXT, article_id TEXT, candidate_id TEXT,
                action TEXT, actor TEXT, proposed_relation TEXT, reason TEXT, status TEXT,
                review_of INTEGER UNIQUE REFERENCES events(id), mode TEXT, data_version TEXT,
                rules_version TEXT, model_version TEXT)""")

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as con:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA foreign_keys=ON")
            with con:
                con.execute("BEGIN IMMEDIATE")
                yield con

    def _last(self, con, q, k):
        row = con.execute("""SELECT * FROM events WHERE article_id=? AND candidate_id=?
            AND data_version=? AND rules_version=? ORDER BY id DESC LIMIT 1""",
            (q, k, self.cfg["data_version"], RULES["version"])).fetchone()
        return dict(row) if row else None

    def _search(self, con, request):
        code, result = self.engine.search(request)
        if code != 200:
            raise Problem(code, result["error"])
        q = result["article_id"]
        source = next(a for a in self.engine.choices() if a["id"] == q)
        result.update(source=source, rules_version=RULES["version"], shortlist=[])
        for card in result["items"]:
            k = card["id"]
            event = self._last(con, q, k)
            card["knowledge"] = knowledge(source, card)
            card["decision"] = event
            card["selected"] = bool(event and event["action"] == "select")
            if card["selected"]:
                result["shortlist"].append(k)
        return result

    def _pair(self, con, q, k):
        require(isinstance(q, str) and isinstance(k, str) and q != k, "invalid_pair")
        result = self._search(con, {"article_id": q})
        require(k in {item["id"] for item in result["items"]}, "candidate_unavailable", 404)
        return result

    def _record(self, con, result, k, action, actor, proposal, reason, status, parent=None):
        values = (datetime.now(timezone.utc).isoformat(timespec="seconds"), result["article_id"],
                  k, action, actor, proposal, reason, status, parent, result["mode"],
                  result["data_version"], RULES["version"], result["model_version"])
        event_id = con.execute("""INSERT INTO events
            (created_at, article_id, candidate_id, action, actor, proposed_relation, reason,
             status, review_of, mode, data_version, rules_version, model_version)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""", values).lastrowid
        row = con.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
        return {**dict(row), "model_updated": False, "catalog_updated": False,
                "selected": action == "select"}

    def _feedback(self, con, req):
        require(req.get("actor") == "editor_demo", "editor_required", 403)
        action = req.get("action")
        require(action in ("select", "reject", "correct", "escalate"), "invalid_action")
        fields = {"actor", "action", "article_id", "candidate_id"}
        if action == "correct":
            fields.add("proposed_relation")
        if action == "escalate":
            fields.add("reason")
        require(set(req) == fields)
        proposal, reason = req.get("proposed_relation"), req.get("reason")
        if action == "correct":
            require(isinstance(proposal, str) and proposal in RULES["relations"], "invalid_relation")
        if action == "escalate":
            require(isinstance(reason, str) and reason in RULES["escalation"], "invalid_reason")
        q, k = req["article_id"], req["candidate_id"]
        result = self._pair(con, q, k)
        last = self._last(con, q, k)
        if last:
            require(last["status"] != "pending_review", "review_pending", 409)
            require(last["status"] != "excluded", "pair_excluded", 409)
            if last["status"] == "accepted" and last["proposed_relation"] == "unrelated":
                raise Problem(409, "pair_excluded")
        status = "pending_review" if action in ("correct", "escalate") else "recorded"
        return self._record(con, result, k, action, req["actor"], proposal, reason, status)

    def _review(self, con, req):
        require(req.get("actor") == "reviewer_demo", "reviewer_required", 403)
        require(set(req) == {"actor", "event_id", "action", "reason"})
        number = req["event_id"]
        require(type(number) is int and 0 < number < 2**63, "invalid_event_id")
        row = con.execute("SELECT * FROM events WHERE id=?", (number,)).fetchone()
        require(row is not None, "event_not_found", 404)
        q, k = row["article_id"], row["candidate_id"]
        last = self._last(con, q, k)
        require(last and last["id"] == number and last["status"] == "pending_review",
                "not_pending", 409)
        result = self._pair(con, q, k)
        if row["action"] == "correct":
            choices = {"accept": ("accepted", ("source_confirms",)),
                       "decline": ("declined", ("source_conflicts", "not_enough_evidence"))}
        else:
            choices = {"clear": ("cleared", ("verified",)),
                       "exclude": ("excluded", ("exclude", "not_enough_evidence"))}
        action, reason = req["action"], req["reason"]
        require(isinstance(action, str) and action in choices, "invalid_review")
        status, reasons = choices[action]
        require(reason in reasons, "invalid_reason")
        return self._record(con, result, k, action, req["actor"], row["proposed_relation"],
                            reason, status, number)

    def dispatch(self, route, request):
        try:
            require(isinstance(request, dict), "object_required")
            with self.transaction() as con:
                if route == "/search":
                    return 200, self._search(con, request)
                if route == "/feedback":
                    return 201, self._feedback(con, request)
                if route == "/review":
                    return 201, self._review(con, request)
                if route == "/queue":
                    require(request == {"actor": "reviewer_demo"}, "reviewer_required", 403)
                    pending = con.execute("""SELECT e.* FROM events e WHERE status='pending_review'
                         AND data_version=? AND rules_version=?
                         AND NOT EXISTS (SELECT 1 FROM events r WHERE r.review_of=e.id)
                         ORDER BY e.id""", (self.cfg["data_version"], RULES["version"]))
                    return 200, {"pending": [dict(x) for x in pending]}
                raise Problem(404, "not_found")
        except Problem as ex:
            return ex.status, {"status": "error", "error": ex.code, "model_updated": False}
        except sqlite3.Error:
            return 503, {"status": "error", "error": "journal_unavailable", "model_updated": False}
