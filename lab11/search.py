"""Локальный компонент. Для работы нужны соседние lab07, lab09 и lab10."""
import hashlib
import json
import re
from pathlib import Path

from lab10 import check_architecture as arch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
INDEX = ROOT / "lab09/results/embeddings.json"
CONFIG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))


def checked_file(name, expected):
    data = (ROOT / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Контрольная сумма не совпала: {name}")
    return data


def error(code, reason, status="invalid_input"):
    return code, {"status": status, "error": reason, "items": [],
                  "human_decision_required": True}


class NewsSearch:
    def __init__(self, *, index=INDEX, config=None):
        self.cfg = dict(CONFIG if config is None else config)
        cfg = self.cfg
        if type(cfg["k"]) is not int or not 1 <= cfg["k"] <= 5:
            raise ValueError("k должно быть целым числом от 1 до 5")
        if cfg["host"] != "127.0.0.1" or not 1 <= cfg["port"] <= 65535:
            raise ValueError("Нужен локальный адрес и корректный порт")
        if any(type(cfg[k]) is not int or cfg[k] < 1
               for k in ("max_body_bytes", "max_id_chars", "timeout_seconds")):
            raise ValueError("Некорректные лимиты запроса")
        self.pattern = re.compile(cfg["id_pattern"])
        manifest = json.loads(checked_file("lab09/results/environment.json", cfg["manifest_sha256"]))
        for name in ("lab07/input_lr6/clean.json", "lab07/input_lr6/split.json",
                     "lab07/input_lr6/data_card.json", "lab07/input_lr6/lr6_pipeline.py",
                     "lab07/baseline.py", "lab09/config.json"):
            checked_file(name, manifest["inputs"][name])
        exp = arch.b.read_json(ROOT / "lab09/config.json")
        if (cfg["model"], cfg["model_revision"], cfg["data_version"]) != (
                exp["model"], exp["revision"], exp["data_version"]):
            raise ValueError("Версия модели или данных отличается от E01")
        articles, split = arch.b.load_corpus()
        if sorted(split["validation"]) != exp["query_ids"]:
            raise ValueError("Состав каталога отличается от E01")
        self.catalog = {r["id"]: r for r in articles if r["id"] in split["validation"]}
        self.dense = arch.read_vectors(index, self.catalog, manifest)
        self.sparse = None
        try:
            engine = arch.b.SearchEngine(articles)
            data = json.dumps(engine.idf, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            if hashlib.sha256(data.encode("utf-8")).hexdigest() == manifest["idf_sha256"]:
                self.sparse = engine.vectors
        except (ArithmeticError, ValueError, AssertionError):
            # Сбой резерва не должен менять результаты исправного основного поиска.
            self.sparse = None

    def choices(self):
        return [{k: row[k] for k in arch.FIELDS} for row in self.catalog.values()
                if arch.allowed(row)]

    def search(self, request):
        if not isinstance(request, dict):
            return error(400, "object_required")
        if "article_id" not in request:
            return error(400, "article_id_required")
        if set(request) != {"article_id"}:
            return error(400, "unexpected_field")
        q = request["article_id"]
        if not isinstance(q, str):
            return error(400, "article_id_must_be_string")
        q = q.strip()
        if not q:
            return error(400, "empty_article_id")
        if len(q) > self.cfg["max_id_chars"]:
            return error(400, "article_id_too_long")
        if not self.pattern.fullmatch(q):
            return error(400, "invalid_article_id")
        answer = arch.search(q, "minilm", self.catalog, self.sparse, self.dense)
        if answer["status"] == "unavailable":
            return error(404, "article_unavailable", "unavailable")
        if answer["status"] == "search_unavailable":
            return error(503, "indexes_unavailable", "search_unavailable")
        if answer["status"] == "invalid_input":
            return error(400, "invalid_article_id")
        semantic = answer["mode"] == "minilm"
        answer["items"] = answer["items"][:self.cfg["k"]]
        answer.update(article_id=q, module_version=self.cfg["module_version"],
                      data_version=self.cfg["data_version"], k=self.cfg["k"],
                      model=self.cfg["model"] if semantic else "tf-idf-cosine",
                      model_version=self.cfg["model_revision"] if semantic else self.cfg["fallback_version"],
                      human_decision_required=True)
        return 200, answer
