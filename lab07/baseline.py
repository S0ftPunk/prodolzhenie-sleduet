"""LR7 archival news retrieval baseline. Uses the Python standard library."""

import argparse
import hashlib
import itertools
import json
import math
import platform
import statistics
from collections import Counter
from pathlib import Path

from input_lr6.lr6_pipeline import fit_idf, prepare, vectorize, write_csv


ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "input_lr6"
SETTINGS = {
    "model": "tf-idf-cosine",
    "fields": ["title", "text"],
    "tokenization": "LR6: lowercase, ё to е, [а-яa-z0-9]+",
    "tf": "1 + ln(count)",
    "idf": "1 + ln((1 + train_size) / (1 + document_frequency))",
    "fit_split": "train",
    "evaluation_split": "validation",
    "primary_k": 5,
    "additional_k": 3,
    "minimum_similarity": 0,
    "tie_break": "article ID ascending",
    "binary_relevance_grade": 2,
    "ndcg_gain": "2**grade - 1",
    "seed": None,
}
METRICS = ("ndcg_at_5", "precision_at_5", "ndcg_at_3", "recall_at_3")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_corpus():
    source = INPUT / "clean.json"
    articles, exclusions = prepare(read_json(source))
    split = read_json(INPUT / "split.json")
    for name in ("train", "validation", "test"):
        expected = sorted(split[name])
        actual = [article["id"] for article in articles if article["split"] == name]
        if actual != expected:
            raise ValueError(f"Frozen split differs from the corpus: {name}")
    if exclusions:
        raise ValueError("The cleaned LR6 corpus contains excluded records")
    return articles, split


def load_relevance(validation_ids):
    reference = read_json(ROOT / "relevance_validation.json")
    grades = {}
    for pair in reference["pairs"]:
        key = tuple(sorted((pair["a"], pair["b"])))
        grade = pair["grade"]
        if key in grades or type(grade) is not int or grade not in (0, 1, 2):
            raise ValueError(f"Invalid or duplicate relevance record: {key}")
        grades[key] = grade
    expected = set(itertools.combinations(sorted(validation_ids), 2))
    if grades.keys() != expected:
        raise ValueError("Relevance must cover each distinct validation pair exactly once")
    return reference["status"], grades


class SearchEngine:
    def __init__(self, articles):
        self.idf = fit_idf(articles)
        self.catalog = {
            article["id"]: article
            for article in articles
            if article["split"] == SETTINGS["evaluation_split"]
        }
        self.vectors = {key: vectorize(article, self.idf) for key, article in self.catalog.items()}

    def rank(self, query_vector, exclude_id=None):
        matches = []
        for candidate_id, candidate_vector in self.vectors.items():
            if candidate_id == exclude_id:
                continue
            products = {
                word: weight * candidate_vector[word]
                for word, weight in query_vector.items()
                if word in candidate_vector
            }
            score = math.fsum(products.values())
            if score <= SETTINGS["minimum_similarity"]:
                continue
            matches.append({
                "id": candidate_id,
                "title": self.catalog[candidate_id]["title"],
                "score": score,
                "top_shared_terms": sorted(products, key=lambda word: (-products[word], word))[:5],
            })
        matches.sort(key=lambda hit: (-hit["score"], hit["id"]))
        return matches[:SETTINGS["primary_k"]]


def ndcg(ranked_grades, all_grades, k):
    def dcg(grades):
        return math.fsum((2 ** grade - 1) / math.log2(rank + 1)
                         for rank, grade in enumerate(grades[:k], start=1))

    ideal = dcg(sorted(all_grades, reverse=True))
    return dcg(ranked_grades) / ideal if ideal else None


def evaluate_query(engine, query_id, relevance):
    query = engine.catalog[query_id]
    grades = {
        candidate_id: relevance[tuple(sorted((query_id, candidate_id)))]
        for candidate_id in engine.catalog if candidate_id != query_id
    }
    results = engine.rank(engine.vectors[query_id], exclude_id=query_id)
    for rank, hit in enumerate(results, start=1):
        hit.update(rank=rank, grade=grades[hit["id"]], score=round(hit["score"], 10))

    k5 = SETTINGS["primary_k"]
    k3 = SETTINGS["additional_k"]
    grade2 = SETTINGS["binary_relevance_grade"]
    result_grades = [hit["grade"] for hit in results]
    story_count = list(grades.values()).count(grade2)
    metrics = {
        "ndcg_at_5": ndcg(result_grades, grades.values(), k5),
        "precision_at_5": result_grades[:k5].count(grade2) / k5 if story_count else None,
        "ndcg_at_3": ndcg(result_grades, grades.values(), k3),
        "recall_at_3": result_grades[:k3].count(grade2) / story_count if story_count else None,
    }
    return {
        "query_id": query_id,
        "title": query["title"],
        "topic": query["topic"],
        "candidate_count": len(grades),
        "story_match_count": story_count,
        "known_query_term_count": len(engine.vectors[query_id]),
        "metrics": metrics,
        "reference_grades": grades,
        "results": results,
    }


def summarize(queries):
    values = {name: [q["metrics"][name] for q in queries if q["metrics"][name] is not None]
              for name in METRICS}
    no_story = [q for q in queries if q["story_match_count"] == 0]
    return {
        "queries": len(queries),
        "evaluated_per_metric": {name: len(scores) for name, scores in values.items()},
        "mean": {name: statistics.fmean(scores) if scores else None for name, scores in values.items()},
        "no_same_story_queries": len(no_story),
        "no_same_story_with_results": sum(bool(q["results"]) for q in no_story),
    }


def evaluate(engine, split, output):
    status, relevance = load_relevance(split["validation"])
    queries = [evaluate_query(engine, query_id, relevance) for query_id in sorted(engine.catalog)]
    grade_counts = Counter(relevance.values())
    by_topic = {topic: summarize([q for q in queries if q["topic"] == topic])
                for topic in sorted({q["topic"] for q in queries})}
    topic_values = {name: [row["mean"][name] for row in by_topic.values() if row["mean"][name] is not None]
                    for name in METRICS}
    summary = {
        "reference_status": status,
        "reference_pair_counts": {grade: grade_counts[grade] for grade in (0, 1, 2)},
        "all": summarize(queries),
        "by_topic": by_topic,
        "equal_weight_topic_mean": {
            name: statistics.fmean(values) if values else None for name, values in topic_values.items()
        },
        "equal_weight_topic_count": {name: len(values) for name, values in topic_values.items()},
    }
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "validation_summary.json", summary)
    write_json(output / "validation_detail.json", queries)
    fields = ["query_id", "title", "topic", "story_match_count", "returned_ids", "returned_grades", *METRICS]
    rows = [{
        **{field: q[field] for field in fields[:4]},
        "returned_ids": " ".join(hit["id"] for hit in q["results"]),
        "returned_grades": " ".join(str(hit["grade"]) for hit in q["results"]),
        **q["metrics"],
    } for q in queries]
    write_csv(output / "validation_baseline.csv", rows, fields)

    files = (INPUT / "clean.json", INPUT / "split.json", INPUT / "data_card.json",
             INPUT / "lr6_pipeline.py", INPUT / "annotation_guideline.md",
             ROOT / "relevance_validation.json", Path(__file__).resolve())
    settings_bytes = json.dumps(SETTINGS, sort_keys=True, ensure_ascii=False).encode("utf-8")
    write_json(output / "environment.json", {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.system(),
        "external_dependencies": [],
        "command": "python -m baseline evaluate",
        "data_version": read_json(INPUT / "data_card.json")["version"],
        "split_counts": {name: len(ids) for name, ids in split.items()},
        "train_vocabulary_size": len(engine.idf),
        "settings": SETTINGS,
        "settings_sha256": hashlib.sha256(settings_bytes).hexdigest(),
        "sha256": {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                   for path in files},
    })
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("evaluate", help="Evaluate the frozen validation split")
    run.add_argument("--output", type=Path, default=ROOT / "results")
    search = commands.add_parser("search", help="Search the validation catalog")
    query = search.add_mutually_exclusive_group(required=True)
    query.add_argument("--article", metavar="ID")
    query.add_argument("--query", metavar="TEXT")
    args = parser.parse_args()

    articles, split = load_corpus()
    engine = SearchEngine(articles)
    if args.command == "evaluate":
        result = evaluate(engine, split, args.output)
    elif args.article is not None:
        if args.article not in engine.catalog:
            search.error(f"Article {args.article} is outside the validation catalog")
        result = engine.rank(engine.vectors[args.article], exclude_id=args.article)
    else:
        vector = vectorize({"title": "", "text": args.query}, engine.idf)
        result = engine.rank(vector)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
