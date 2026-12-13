"""ЛР 8. Запуск из папки с отчётом: python verify.py (Python 3.10+)."""
import json
import math
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
LR7 = HERE / "lab07" if (HERE / "lab07").is_dir() else HERE.parent / "lab07"
sys.path.insert(0, str(LR7))
import baseline as b
from input_lr6.lr6_pipeline import tokens


def check(ok, message):
    if not ok:
        raise ValueError(message)


def summarize(rows):
    s = b.summarize(rows)
    misses = sum(not any(h["grade"] for h in q["results"][:3]) for q in rows)
    return dict(n=len(rows), n_story=s["evaluated_per_metric"]["recall_at_3"],
                **s["mean"], no_useful_in_top3=misses)


def main():
    articles, split = b.load_corpus()
    status, labels = b.load_relevance(split["validation"])
    check(status == "manual_review_single_annotator" and len(labels) == 15, "Версия разметки")
    engine = b.SearchEngine(articles)
    rows = [b.evaluate_query(engine, i, labels) for i in sorted(engine.catalog)]
    check(rows == b.read_json(LR7 / "results/validation_detail.json"), "Расхождение с ЛР 7")
    for q in rows:
        ids = [r["id"] for r in q["results"]]
        check(len(ids) == len(set(ids)) and q["query_id"] not in ids, "Повтор или самоссылка")
    groups = {"все": summarize(rows)}
    for t in sorted({q["topic"] for q in rows}):
        groups[t] = summarize([q for q in rows if q["topic"] == t])
    for g in (2, 1, 0):
        group = [q for q in rows if max(q["reference_grades"].values()) == g]
        groups[f"лучшая метка {g}"] = summarize(group)

    # Контрольные примеры не меняют состав основной выборки.
    manual = rows[0]
    check(manual["query_id"] == "N003", "Пример N003")
    check(math.isclose(manual["metrics"]["ndcg_at_5"], 1 / math.log2(6)), "Ручной расчёт")
    ideal = [1, 0, 0, 0, 0]
    check(all(b.ndcg(ideal, ideal, k) == 1 for k in (3, 5)), "Идеальный порядок")
    check(math.isclose(b.ndcg([1, 2, 0], [2, 1, 0], 3),
                       (1 + 3 / math.log2(3)) / (3 + 1 / math.log2(3))), "Прирост")
    with patch.object(engine, "rank", return_value=[]):
        empty = b.evaluate_query(engine, "N007", labels)["metrics"]
        check(all(v == 0 for v in empty.values()), "Пустая выдача")
        absent = b.evaluate_query(engine, "N007", dict.fromkeys(labels, 0))["metrics"]
        check(all(v is None for v in absent.values()), "Нет релевантных кандидатов")
    short = "олимпиада токио"
    vector = b.vectorize({"title": "", "text": short}, engine.idf)
    check(not vector and not engine.rank(vector), "Короткий запрос")

    def unknown(i):
        d = engine.catalog[i]
        return set(tokens(d["title"] + " " + d["text"])) - engine.idf.keys()

    result = {"segments": groups, "N003": manual["metrics"],
              "shared_unknown": {a + "/" + c: sorted(unknown(a) & unknown(c))
                                 for (a, c), v in labels.items() if v},
              "checks": {"empty_N007": empty, "no_relevant": absent,
                         "ideal_ndcg_3_5": [1, 1], "mixed_gain": "OK",
                         "short_query_hits": len(engine.rank(vector))}}
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
