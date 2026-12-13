"""Регрессионные проверки ЛР № 11. Не изменяют рабочие данные."""
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from .examples import call, capture, local_server
from .search import CONFIG, HERE, ROOT, NewsSearch, arch


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.engine = NewsSearch()

    def test_all_six_rankings_and_scores(self):
        for mode, file in [("minilm", "candidate"), ("tfidf", "baseline")]:
            if mode == "tfidf":
                self.engine.dense = None
            expected = arch.b.read_json(ROOT / f"lab09/results/{file}.json")
            self.assertEqual(len(expected), 6)
            for row in expected:
                with self.subTest(mode=mode, article=row["query_id"]):
                    code, response = self.engine.search({"article_id": row["query_id"]})
                    self.assertEqual(code, 200)
                    self.assertEqual(response["mode"], mode)
                    items = response["items"]
                    self.assertEqual([(h["id"], h["score"]) for h in items],
                                     [(h["id"], h["score"]) for h in row["results"]])
                    self.assertEqual([x["rank"] for x in items], list(range(1, len(items)+1)))
                    self.assertTrue(all(arch.allowed(x) and "text" not in x and "grade" not in x
                                        and x["id"] != row["query_id"] for x in items))

    def test_frozen_catalog(self):
        self.assertEqual(sorted(self.engine.catalog), ["N003","N004","N007","N008","N021","N024"])
        rows, _ = arch.b.load_corpus()
        before = arch.b.fit_idf(rows)
        changed = [dict(x, title="тест", text="тест") if x["split"] == "test" else x for x in rows]
        self.assertEqual(arch.b.fit_idf(changed), before)

    def test_limit(self):
        engine = NewsSearch(config=dict(CONFIG, k=1))
        self.assertEqual(len(engine.search({"article_id":"N007"})[1]["items"]), 1)
        for k in (0, 6, True, 2.5):
            with self.assertRaises(ValueError):
                NewsSearch(config=dict(CONFIG, k=k))

    def test_bad_manifest_or_version(self):
        for change in ({"manifest_sha256":"0"*64}, {"data_version":"unknown"},
                       {"host":"0.0.0.0"}):
            with self.assertRaises(ValueError):
                NewsSearch(config={**CONFIG, **change})

    def test_missing_or_changed_index(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "embeddings.json"
            for missing in (True, False):
                if not missing:
                    file.write_text("{}", encoding="utf-8")
                code, answer = NewsSearch(index=file).search({"article_id":"N003"})
                self.assertEqual((code, answer["status"], answer["mode"]), (200, "fallback", "tfidf"))

    def test_no_attribution_in_both_modes(self):
        self.engine.catalog["N004"]["author_credit"] = ""
        for mode in ("minilm", "tfidf"):
            if mode == "tfidf":
                self.engine.dense = None
            _, answer = self.engine.search({"article_id":"N003"})
            self.assertNotIn("N004", [h["id"] for h in answer["items"]])
            self.assertNotIn("N004", [h["id"] for h in self.engine.choices()])
            self.assertEqual(self.engine.search({"article_id":"N004"})[0], 404)

    def test_fallback_without_matches(self):
        self.engine.dense = None
        self.engine.sparse["N003"] = {}
        code, result = self.engine.search({"article_id":"N003"})
        self.assertEqual((code, result["status"], result["mode"]), (200, "no_matches", "tfidf"))

    def test_no_positive_similarity(self):
        self.engine.dense["N003"] = {}
        self.assertEqual(self.engine.search({"article_id":"N003"})[1]["status"], "no_matches")

    def test_unavailable_reserve(self):
        with patch.object(arch.b, "SearchEngine", side_effect=ValueError("test")):
            engine = NewsSearch()
        self.assertEqual(engine.search({"article_id":"N003"})[1]["status"], "ok")
        engine.dense = None
        self.assertEqual(engine.search({"article_id":"N003"})[0], 503)

    def test_http_examples(self):
        current = capture()
        saved = arch.b.read_json(HERE / "results/api_examples.json")
        self.assertEqual(len(current["cases"]), 26)
        self.assertTrue(all(row["passed"] for row in current["cases"]))
        self.assertEqual(current["cases"], saved["cases"])

    def test_http_limits_and_encoding(self):
        with local_server(self.engine) as address:
            data = b'{"article_id":"N007"}'.ljust(CONFIG["max_body_bytes"])
            self.assertEqual(call(address, data)[0], 200)
            for raw in (b"", b"\xff", b"NaN", b'{"article_id":"N007","article_id":"N003"}'):
                self.assertEqual(call(address, raw)[1]["error"], "invalid_json")
            for length, expected in ((None, 411), ("-1", 400)):
                conn = HTTPConnection(*address, timeout=5)
                try:
                    conn.putrequest("POST", "/search")
                    conn.putheader("Content-Type", "application/json")
                    if length:
                        conn.putheader("Content-Length", length)
                    conn.endheaders()
                    self.assertEqual(conn.getresponse().status, expected)
                finally:
                    conn.close()

    def test_browser_form(self):
        with local_server(self.engine) as address:
            for q in self.engine.catalog:
                code, html = call(address, None, "/?article_id=" + q, "GET")
                self.assertEqual(code, 200)
                self.assertIn(f'value="{q}" selected', html)
                self.assertEqual(html.count("<option "), 6)
                self.assertIn("MiniLM", html)
                self.assertIn("Источник", html)
            self.engine.dense = None
            self.assertIn("Резервный поиск", call(address, None, "/", "GET")[1])

    def test_fresh_process(self):
        raw = subprocess.check_output([sys.executable, "-B", "-m", "lab11", "N003"], cwd=ROOT)
        self.assertEqual(json.loads(raw)["items"][0]["id"], "N004")


if __name__ == "__main__":
    unittest.main()
