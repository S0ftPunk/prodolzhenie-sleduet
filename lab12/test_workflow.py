"""Проверка правил, пользовательских решений и локального HTTP API."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest

from lab11.examples import call
from .examples import capture, stable_view, temporary_site
from .workflow import Desk, HERE, topics


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.desk = Desk(Path(temp.name) / "events.db")
        self.base = dict(actor="editor_demo", article_id="N003", candidate_id="N004")

    def send(self, action, **kwargs):
        return self.desk.dispatch("/feedback", {**self.base, "action":action, **kwargs})

    def review(self, number, action, reason):
        return self.desk.dispatch("/review", dict(event_id=number, action=action,
                                                  actor="reviewer_demo", reason=reason))

    def search(self, q="N003"):
        code, result = self.desk.dispatch("/search", {"article_id":q})
        self.assertEqual(code, 200)
        return result

    def test_dictionary_and_chronology(self):
        self.assertFalse(topics("Токио 2020"))
        self.assertFalse(topics("Brexiting"))
        self.assertEqual(topics("Новости BREXIT"), {"Brexit"})
        self.assertEqual(self.search()["items"][0]["knowledge"],
                         dict(topics=["Олимпиада в Токио"], evidence="shared_topic", chronology="later"))
        self.assertEqual(self.search("N021")["items"][0]["knowledge"]["chronology"], "earlier")
        self.assertEqual(self.search("N021")["items"][0]["knowledge"]["evidence"], "unverified")

    def test_shortlist_persistence(self):
        self.send("select")
        reopened = Desk(self.desk.path)
        self.assertEqual(reopened.dispatch("/search", {"article_id":"N003"})[1]["shortlist"], ["N004"])
        self.assertEqual(self.search("N004")["shortlist"], [])
        self.send("reject")
        self.assertEqual(self.search()["shortlist"], [])

    def test_pending_removes_selection(self):
        self.send("select")
        self.send("correct", proposed_relation="context")
        self.assertEqual(self.search()["shortlist"], [])
        self.assertEqual(self.send("select")[0], 409)
        self.assertEqual(self.send("reject")[0], 409)
        self.assertEqual(self.review(2, "accept", "source_confirms")[1]["status"], "accepted")
        self.assertEqual(self.search()["shortlist"], [])
        self.assertEqual(self.send("select")[0], 201)

    def test_accepted_unrelated(self):
        self.send("correct", candidate_id="N007", proposed_relation="unrelated")
        self.review(1, "accept", "source_confirms")
        self.assertEqual(self.send("select",candidate_id="N007")[0],409)
        self.assertEqual(self.review(1, "accept", "source_confirms")[0],409)

    def test_declined(self):
        self.send("correct", proposed_relation="story")
        self.assertEqual(self.review(1, "decline", "source_conflicts")[1]["status"], "declined")
        self.assertEqual(self.send("select")[0],201)

    def test_escalate_routes(self):
        self.send("escalate", reason="rights_check")
        self.assertEqual(self.review(1, "accept", "source_confirms")[0],400)
        self.assertEqual(self.review(1, "clear", "verified")[1]["status"],"cleared")
        self.send("escalate", reason="source_check")
        self.assertEqual(self.review(3,"exclude","not_enough_evidence")[1]["status"],"excluded")
        self.assertEqual(self.send("select")[0],409)

    def test_roles(self):
        self.assertEqual(self.send("select",actor="reviewer_demo")[0],403)
        self.assertEqual(self.desk.dispatch("/queue", {"actor":"editor_demo"})[0],403)
        self.assertEqual(self.desk.dispatch("/review", {"actor":"editor_demo"})[0],403)

    def test_invalid_requests_leave_no_trace(self):
        for action, extra in [("correct",{}),("correct",{"proposed_relation":"wrong"}),
                              ("select",{"user_name":"test"}),("escalate",{"reason":"free text"}),
                              ("publish",{}),("select",{"candidate_id":"N003"})]:
            self.assertEqual(self.send(action, **extra)[0],400)
        self.assertEqual(self.send("select",candidate_id="N999")[0],404)
        self.assertEqual(self.review(123,"clear","verified")[0],404)
        with self.desk.transaction() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM events").fetchone()[0],0)

    def test_filter_both_modes(self):
        self.desk.engine.catalog["N004"]["rights_status"] = "unknown"
        for mode in ("minilm", "tfidf"):
            if mode=="tfidf":
                self.desk.engine.dense=None
            self.assertNotIn("N004",[r["id"] for r in self.search()["items"]])
            self.assertEqual(self.send("select")[0],404)

    def test_recheck_at_review(self):
        self.send("escalate",reason="rights_check")
        self.desk.engine.catalog["N004"]["author_credit"] = ""
        self.assertEqual(self.review(1,"clear","verified")[0],404)

    def test_http_and_errors(self):
        with temporary_site() as (_, address):
            for route in ["/","/?view=review","/desk.js","/catalog"]:
                self.assertEqual(call(address, None, route, "GET")[0],200)
            for raw, code in [(b"[]",400),(b"{",400),(b" "*4097,413)]:
                self.assertEqual(call(address, raw, "/feedback")[0], code)
            self.assertEqual(call(address,b'{}',"/missing")[0],404)
            self.assertEqual(call(address,b'{}',"/feedback",mime="text/plain")[0],415)

    def test_two_reviewers(self):
        self.send("escalate",reason="unclear_context")
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes=list(pool.map(lambda n:self.review(1,"clear","verified")[0],range(2)))
        self.assertEqual(sorted(codes),[201,409])

    def test_full_example(self):
        path=HERE / "results/feedback_examples.json"
        expected=json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(stable_view(expected),stable_view(capture()))


if __name__ == "__main__":
    unittest.main()
