"""ЛР № 10. Сравнение локальных вариантов и проверка отказов на validation."""
import argparse
import hashlib
import json
import math
import platform
import re
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LR7 = HERE.parent / "lab07"
LR9 = HERE.parent / "lab09"
sys.path.insert(0, str(LR7))
import baseline as b

MODES = ("tfidf", "minilm", "hybrid")
FIELDS = ("id", "title", "published_at", "revision_url", "author_credit", "license",
          "license_urls", "rights_status", "history_url", "processing_note")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def allowed(article):
    return (article.get("rights_status") == "allowed_with_attribution"
            and all(article.get(key) for key in FIELDS))


def read_vectors(path, catalog, manifest):
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest["outputs"]["embeddings.json"]:
            return None
        vectors = json.loads(raw)["vectors"]
        if vectors.keys() != catalog.keys():
            return None
        if not all(len(v) == 384 and math.isclose(math.hypot(*v), 1, abs_tol=1e-8)
                   for v in vectors.values()):
            return None
        return {
            k: dict(enumerate(v)) for k, v in vectors.items()}
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return None


def ranked(vectors, q, ids):
    source = vectors[q]
    pairs = []
    for key in ids:
        other = vectors[key]
        score = math.fsum(val * other[token] for token, val in source.items() if token in other)
        if score > 0:
            pairs.append((key, score))
    return sorted(pairs, key=lambda x: (-x[1], x[0]))


def search(q, mode, catalog, sparse, dense):
    def reply(status, used=None, items=None):
        return {"status": status, "mode": used, "items": items or []}

    if not isinstance(q, str) or not re.fullmatch("N[0-9]{3}", q) or mode not in MODES:
        return reply("invalid_input")
    if q not in catalog or not allowed(catalog[q]):
        return reply("unavailable")
    ids = [k for k, v in catalog.items() if k != q and allowed(v)]
    used = mode
    if mode != "tfidf" and dense is None:
        used = "tfidf"
    if used in ("tfidf", "hybrid") and sparse is None:
        return reply("search_unavailable")
    if used == "hybrid":
        scores = {}
        for vectors in (sparse, dense):
            for i, (k, _) in enumerate(ranked(vectors, q, ids), start=1):
                scores[k] = scores.get(k, 0) + 1 / (10 + i)
        order = sorted(scores.items(), key=lambda x: (-x[1], x[0]))
    else:
        order = ranked(sparse if used == "tfidf" else dense, q, ids)
    cards = []
    for k, score in order:
        if k != q and allowed(catalog[k]):
            card = {field: catalog[k][field] for field in FIELDS}
            card.update(score=round(score, 10), rank=len(cards) + 1)
            cards.append(card)
        if len(cards) == 5:
            break
    if not cards:
        return reply("no_matches", used)
    return reply("fallback" if used != mode else "ok", used, cards)


def evaluate(mode, labels, catalog, sparse, dense):
    rows = []
    for q in sorted(catalog):
        response = search(q, mode, catalog, sparse, dense)
        check(response["status"] == "ok", "Unexpected mode")
        ids = [x["id"] for x in response["items"]]
        check(len(ids) == len(set(ids)) and q not in ids, "Invalid list")
        ref = {k: labels[tuple(sorted((q, k)))] for k in catalog if k != q}
        grades = [ref[k] for k in ids]
        total = list(ref.values()).count(2)
        metrics = {"ndcg_at_5": b.ndcg(grades, ref.values(), 5),
                   "ndcg_at_3": b.ndcg(grades, ref.values(), 3),
                   "precision_at_5": grades.count(2) / 5 if total else None,
                   "recall_at_3": grades[:3].count(2) / total if total else None}
        rows.append({"query_id": q, "ids": ids, "grades": grades, "metrics": metrics})
    if mode != "hybrid":
        file = "baseline.json" if mode == "tfidf" else "candidate.json"
        original = b.read_json(LR9 / "results" / file)
        check(len(original) == len(rows), "Query count differs")
        for a, z in zip(rows, original):
            check(a["query_id"] == z["query_id"] and a["metrics"] == z["metrics"]
                  and a["ids"] == [x["id"] for x in z["results"]], "E01 mismatch")
    means = {k: statistics.fmean(r["metrics"][k] for r in rows if r["metrics"][k] is not None)
             for k in b.METRICS}
    return {"means": means, "first_useful": sum(r["grades"][0] > 0 for r in rows),
            "context_top3": sum(1 in r["grades"][:3] for r in rows),
            "irrelevant": sum(r["grades"].count(0) for r in rows),
            "returned": sum(len(r["ids"]) for r in rows), "queries": rows}


def faults(catalog, sparse, dense, path):
    def run(q="N003", c=catalog, a=sparse, z=dense):
        return search(q, "minilm", c, a, z)

    blocked = {**catalog, "N004": dict(catalog["N004"], rights_status="unknown")}
    no_credit = {**catalog, "N004": dict(catalog["N004"], author_credit="")}
    missing = read_vectors(path, catalog, {"outputs": {"embeddings.json": "0"*64}})
    fallback = run(z=missing)
    checks = {
        "invalid_id": run("123")["status"] == "invalid_input",
        "unknown_id": run("N999")["status"] == "unavailable",
        "blocked_query": run("N004", c=blocked)["status"] == "unavailable",
        "blocked_card_both_modes": all("N004" not in [x["id"] for x in run(c=blocked, z=z)["items"]]
                                        for z in (dense, None)),
        "missing_credit": all(x["id"] != "N004" for x in run(c=no_credit)["items"]),
        "missing_index": run(z=None)["status"] == "fallback",
        "checksum_mismatch": missing is None and fallback["status"] == "fallback"
                             and fallback["items"][0]["id"] == "N007",
        "both_down": run(a=None, z=None)["status"] == "search_unavailable",
        "empty": run(c={"N003": catalog["N003"]})["status"] == "no_matches",
    }
    check(all(checks.values()), str(checks))
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=Path, help="Save a separate JSON report")
    args = parser.parse_args()
    manifest = b.read_json(LR9 / "results/environment.json")
    for name in ("lab07/input_lr6/clean.json", "lab07/input_lr6/split.json",
                 "lab07/relevance_validation.json", "lab09/config.json"):
        check(hashlib.sha256((HERE.parent / name).read_bytes()).hexdigest() == manifest["inputs"][name],
              "Version mismatch: " + name)
    articles, split = b.load_corpus()
    _, labels = b.load_relevance(split["validation"])
    engine = b.SearchEngine(articles)
    catalog, sparse = engine.catalog, engine.vectors
    path = LR9 / "results/embeddings.json"
    dense = read_vectors(path, catalog, manifest)
    check(dense is not None, "A valid index is required to compare all three modes")
    result = {"python": platform.python_version(), "system": platform.system(),
              "machine": platform.machine(), "vectors_bytes": path.stat().st_size,
              "sha256_script": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "checks": faults(catalog, sparse, dense, path)}
    modes = {m: evaluate(m, labels, catalog, sparse, dense) for m in MODES}
    times = {m: [] for m in MODES}
    for i in range(220):
        for m in MODES[i % 3:] + MODES[:i % 3]:
            for q in sorted(catalog):
                t = time.perf_counter_ns()
                search(q, m, catalog, sparse, dense)
                elapsed = time.perf_counter_ns() - t
                if i >= 20:
                    times[m].append(elapsed / 1e6)
    for m, samples in times.items():
        modes[m]["timing_ms"] = {"n": len(samples), "median": statistics.median(samples),
                                 "p95": sorted(samples)[math.ceil(.95 * len(samples))-1]}
    result["modes"] = modes
    snapshot = HERE / "measurements.json"
    if snapshot.exists():
        saved = b.read_json(snapshot)
        check(saved["checks"] == result["checks"], "Checks differ")
        for m in MODES:
            for k in modes[m]:
                if k != "timing_ms":
                    check(saved["modes"][m][k] == modes[m][k], f"Results differ: {m}, {k}")
    if args.save:
        check(args.save.resolve() != snapshot, "Use a new report path")
        b.write_json(args.save, result)
    for m, data in modes.items():
        print(m, {k: v for k, v in data.items() if k != "queries"})
    print(result["checks"])


if __name__ == "__main__":
    main()
