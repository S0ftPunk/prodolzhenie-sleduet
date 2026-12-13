"""Пример запуска из корня проекта: python -m lab11 N003"""
import argparse
import json
import sys
from .search import NewsSearch


def main():
    parser = argparse.ArgumentParser(description="Поиск по ID архивной статьи")
    parser.add_argument("article_id", help="Например, N003")
    parser.add_argument("--fallback", action="store_true", help="Проверить поиск без MiniLM")
    args = parser.parse_args()
    engine = NewsSearch()
    if args.fallback:
        engine.dense = None
    status, answer = engine.search({"article_id": args.article_id})
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(answer, ensure_ascii=False, indent=2))
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
