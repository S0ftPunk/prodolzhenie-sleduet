"""E01. Rebuild MiniLM embeddings or replay the comparison offline."""
import argparse
import hashlib
import json
import math
import platform
import shutil
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
LR7 = HERE.parent / "lab07"
sys.path.insert(0, str(LR7))
import baseline as b

C = b.read_json(HERE / "config.json")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def model_file(folder, name):
    dest = folder / Path(name).name
    if not dest.exists():
        folder.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/{C['model']}/resolve/{C['revision']}/{name}"
        temp = dest.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=180) as src, temp.open("wb") as target:
            shutil.copyfileobj(src, target)
        require(digest(temp) == C["sha256"][name], f"Download failed: {name}")
        temp.replace(dest)
    require(digest(dest) == C["sha256"][name], f"SHA-256 mismatch: {name}")
    return str(dest)


def encode(catalog, folder):
    import numpy as np
    import onnxruntime as ort
    import tokenizers

    tok = tokenizers.Tokenizer.from_file(model_file(folder, "tokenizer.json"))
    tok.no_truncation()
    tok.no_padding()
    start, end = tok.encode("").ids
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(model_file(folder, "onnx/model.onnx"),
                                   opts, providers=["CPUExecutionProvider"])
    size = C["chunk_tokens"]
    vectors, lengths = {}, {}
    for key, article in sorted(catalog.items()):
        text = article["title"] + " " + article["text"]
        ids = tok.encode(text, add_special_tokens=False).ids
        parts, weights = [], []
        for offset in range(0, len(ids), size):
            block = ids[offset:offset + size]
            x = np.array([[start, *block, end]], dtype=np.int64)
            values = {"input_ids": x, "attention_mask": np.ones_like(x),
                      "token_type_ids": np.zeros_like(x)}
            hidden = session.run(None, {v.name: values[v.name] for v in session.get_inputs()})[0]
            require(hidden.shape == (1, len(block) + 2, 384), "Unexpected output shape")
            parts.append(hidden[0].mean(axis=0, dtype=np.float64))
            weights.append(len(block))
        vector = np.average(parts, axis=0, weights=weights)
        vectors[key] = (vector / np.linalg.norm(vector)).tolist()
        lengths[key] = weights
    versions = {"numpy": np.__version__, "onnxruntime": ort.__version__,
                "tokenizers": tokenizers.__version__}
    return {"vectors": vectors, "block_lengths": lengths}, versions


def measure(engine, labels, dense=False):
    rows = [b.evaluate_query(engine, key, labels) for key in C["query_ids"]]
    if dense:
        for row in rows:
            row.pop("known_query_term_count")
            for hit in row["results"]:
                hit.pop("top_shared_terms")
    return rows


def segments(rows):
    groups = {"all": rows}
    for topic in sorted({q["topic"] for q in rows}):
        groups[topic] = [q for q in rows if q["topic"] == topic]
    for name, grade in [("story", 2), ("context", 1)]:
        groups[name] = [q for q in rows if max(q["reference_grades"].values()) == grade]
    output = {}
    for name, group in groups.items():
        stats = b.summarize(group)
        stats["useful_at_3"] = sum(any(h["grade"] > 0 for h in q["results"][:3]) for q in group)
        stats["wrong_first"] = sum(bool(q["results"]) and q["results"][0]["grade"] == 0
                                   for q in group)
        stats["empty"] = sum(not q["results"] for q in group)
        stats["invalid_lists"] = 0
        for q in group:
            ids = [h["id"] for h in q["results"]]
            stats["invalid_lists"] += int(q["query_id"] in ids or len(set(ids)) != len(ids))
        output[name] = stats
    return output


def compare(a, z):
    s, t = segments(a), segments(z)
    m = t["all"]["mean"]
    delta = m["ndcg_at_5"] - s["all"]["mean"]["ndcg_at_5"]
    goals = C["acceptance"]
    checks = {"delta_ndcg_at_5": delta >= goals["delta_ndcg_at_5"],
              "ndcg_at_3": m["ndcg_at_3"] >= goals["ndcg_at_3"],
              "context_hits_at_3": t["context"]["useful_at_3"] >= goals["context_hits_at_3"],
              "recall_at_3": m["recall_at_3"] >= goals["recall_at_3"],
              "precision_at_5": m["precision_at_5"] >= goals["precision_at_5"],
              "invalid_lists": t["all"]["invalid_lists"] == goals["invalid_lists"]}
    return {"A": s, "B": t, "delta_ndcg_at_5": delta, "checks": checks,
            "H1": all(checks.values())}


def csv_table(rows):
    for q in rows:
        hits = q["results"]
        yield {"id": q["query_id"], "topic": q["topic"],
               "order": " ".join(h["id"] for h in hits),
               "grades": " ".join(str(h["grade"]) for h in hits),
               "useful_rank": next((h["rank"] for h in hits if h["grade"] > 0), None),
               **q["metrics"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", help="Verify saved vectors offline")
    parser.add_argument("--model-dir", type=Path, default=Path.home() / ".cache" / "lr09" / C["revision"])
    parser.add_argument("--output", type=Path, default=HERE / "run")
    args = parser.parse_args()
    saved = HERE / "results"
    out = args.output.resolve()
    require(out != saved, "Use a separate directory for new runs")
    articles, split = b.load_corpus()
    status, labels = b.load_relevance(split["validation"])
    engine = b.SearchEngine(articles)
    require(sorted(engine.catalog) == C["query_ids"] and status == "manual_review_single_annotator",
            "Unexpected queries or labels")
    require(b.read_json(b.INPUT / "data_card.json")["version"] == C["data_version"], "Data version")
    require(all(C[k] == b.SETTINGS[k] for k in ("primary_k", "additional_k"))
            and b.SETTINGS["evaluation_split"] == C["selection_split"], "Baseline settings")
    a = measure(engine, labels)
    require(a == b.read_json(LR7 / "results/validation_detail.json"), "Baseline drift")
    inputs = [HERE / "config.json", Path(__file__).resolve(), HERE / "experiment_plan.md",
              LR7 / "baseline.py", LR7 / "relevance_validation.json", b.INPUT / "clean.json",
              b.INPUT / "split.json", b.INPUT / "lr6_pipeline.py", b.INPUT / "data_card.json"]
    hashes = {p.relative_to(HERE.parent).as_posix(): digest(p) for p in inputs}
    idf = json.dumps(engine.idf, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    idf_hash = hashlib.sha256(idf.encode("utf-8")).hexdigest()
    if args.replay:
        env = b.read_json(saved / "environment.json")
        require(hashes == env["inputs"] and idf_hash == env["idf_sha256"], "Input drift")
        for file, value in env["outputs"].items():
            require(digest(saved / file) == value, f"Changed file: {file}")
        bundle = b.read_json(saved / "embeddings.json")
    else:
        bundle, versions = encode(engine.catalog, args.model_dir)
    vectors = bundle["vectors"]
    require(vectors.keys() == engine.catalog.keys(), "Vector IDs")
    for v in vectors.values():
        require(len(v) == 384 and math.isclose(math.hypot(*v), 1.0, abs_tol=1e-8), "Vector norm")
    # Keep ranking, cutoffs and evaluation from LR7. Only the coordinates differ.
    engine.vectors = {key: dict(enumerate(v)) for key, v in vectors.items()}
    z = measure(engine, labels, dense=True)
    summary = compare(a, z)
    if args.replay:
        require(summary == b.read_json(saved / "summary.json"), "Metrics differ")
        require(z == b.read_json(saved / "candidate.json"), "Ranks differ")
        require(a == b.read_json(saved / "baseline.json"), "Control differs")
    else:
        out.mkdir(parents=True, exist_ok=True)
        for key, rows in [("baseline", a), ("candidate", z)]:
            b.write_json(out / (key + ".json"), rows)
            table = list(csv_table(rows))
            b.write_csv(out / (key + ".csv"), table, list(table[0]))
        b.write_json(out / "summary.json", summary)
        b.write_json(out / "embeddings.json", bundle)
        files = ["baseline.csv", "candidate.csv", "baseline.json", "candidate.json",
                 "summary.json", "embeddings.json"]
        b.write_json(out / "environment.json", {
            "python": platform.python_version(), "system": platform.system(),
            "packages": versions, "provider": "CPUExecutionProvider", "threads": 1,
            "idf_sha256": idf_hash, "inputs": hashes, "settings": b.SETTINGS,
            "outputs": {f: digest(out / f) for f in files}})
    print(json.dumps({"A": summary["A"]["all"]["mean"], "B": summary["B"]["all"]["mean"],
                      "delta": summary["delta_ndcg_at_5"], "checks": summary["checks"],
                      "H1": summary["H1"]}, indent=2))


if __name__ == "__main__":
    main()
