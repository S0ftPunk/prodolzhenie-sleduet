"""Сквозные проверки альфа-версии на локальном HTTP-сервере."""
import json
from pathlib import Path
import tempfile
import unittest

from lab11.examples import call
from .record_demo import QUERY, SELECT, record, comparison, RESULTS
from .server import site


def post(address, body, path="/search"):
    return call(address, json.dumps(body).encode(), path)


class AlphaTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.db = Path(work.name)/"test.db"

    def test_ui_routes(self):
        with site(self.db) as addr:
            for path in ("/", "/alpha.js", "/desk", "/desk.js", "/?view=review", "/catalog", "/health"):
                self.assertEqual(call(addr, None, path, "GET")[0], 200, path)
            self.assertEqual(call(addr, None, "/runtime/alpha.sqlite3", "GET")[0], 404)

    def test_valid_filter(self):
        with site(self.db) as addr:
            source = {"article_id":"N021"}
            all_items = post(addr, source)[1]
            empty = post(addr, dict(source, later_only=True))[1]
            self.assertEqual([x["id"] for x in all_items["items"]], ["N024","N007"])
            self.assertEqual((empty["status"],empty["before_filter"],empty["items"]), ("no_matches",2,[]))

    def test_invalid_input(self):
        with site(self.db) as addr:
            for body in (None, [], {"article_id":""}, dict(QUERY, other=0),
                         dict(QUERY, later_only=1), dict(QUERY, later_only="false")):
                self.assertEqual(post(addr, body)[0], 400)
            self.assertEqual(post(addr, {"article_id":"N999"})[0],404)

    def test_feedback_and_restart(self):
        with site(self.db) as addr:
            self.assertEqual(post(addr, SELECT, "/feedback")[0],201)
        with site(self.db) as addr:
            self.assertEqual(post(addr, QUERY)[1]["shortlist"],["N004"])
            self.assertEqual(post(addr, dict(SELECT, action="reject"), "/feedback")[0],201)
            self.assertEqual(post(addr, QUERY)[1]["shortlist"],[])

    def test_fallback_filter(self):
        with site(self.db, "fallback") as addr:
            self.assertEqual(call(addr,None,"/health","GET")[1]["status"],"fallback")
            result = post(addr, QUERY)[1]
            self.assertTrue(result["fallback"])
            self.assertEqual([x["rank"] for x in result["items"]],[1,2,3,5])
            empty = post(addr,dict(QUERY,article_id="N021"))[1]
            self.assertTrue(empty["fallback"])
            self.assertEqual(empty["status"],"no_matches")

    def test_complete_failure(self):
        with site(self.db,"outage") as addr:
            self.assertEqual(call(addr,None,"/health","GET")[0],503)
            self.assertEqual(post(addr, QUERY)[1]["error"],"indexes_unavailable")
            self.assertEqual(post(addr, SELECT, "/feedback")[0],503)
        with site(self.db) as addr:
            self.assertEqual(post(addr, QUERY)[1]["shortlist"],[])

    def test_pending_blocks_selection(self):
        with site(self.db) as addr:
            proposal = dict(SELECT,action="escalate",reason="unclear_context")
            self.assertEqual(post(addr,proposal,"/feedback")[0],201)
            self.assertEqual(post(addr,SELECT,"/feedback")[0],409)
            self.assertEqual(post(addr,QUERY)[1]["items"][0]["decision"]["status"],"pending_review")

    def test_recording(self):
        expected = json.loads((RESULTS/"walkthrough.json").read_text(encoding="utf-8"))
        actual, frames = record()
        self.assertEqual(comparison(actual),comparison(expected))
        self.assertEqual(len(frames),24)
        self.assertLess(expected["duration_seconds"],180)


if __name__ == "__main__":
    unittest.main()
