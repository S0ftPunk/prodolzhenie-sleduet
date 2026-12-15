"""Две изолированные страницы для защиты и проверка сценария без браузера."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import webbrowser

from lab11.examples import call
from lab13.server import site
from lab13.record_demo import record, comparison, RESULTS


def verify(normal, outage):
    for addr in (normal, outage):
        for url in ("/", "/alpha.js", "/catalog"):
            status, _ = call(addr, None, url, "GET")
            if status != 200:
                raise RuntimeError((url, status))
    for addr, article, later, code, want in (
        (normal, "N003", True, 200, ["N004", "N007", "N008"]),
        (normal, "N008", True, 200, ["N004"]),
        (normal, "N008", False, 200, ["N007", "N003", "N004", "N024"]),
        (outage, "N003", True, 503, "indexes_unavailable"),
    ):
        body = json.dumps(dict(article_id=article, later_only=later)).encode()
        status, response = call(addr, body)
        actual = response.get("error") or [row["id"] for row in response["items"]]
        if (status, actual) != (code, want):
            raise RuntimeError((article, later, status, actual))
        print(article, later, status, actual)
    reference = json.loads((RESULTS / "walkthrough.json").read_text(encoding="utf-8"))
    report, _ = record()
    if comparison(reference) != comparison(report):
        raise RuntimeError("Результаты отличаются от записи ЛР 13")
    print("OK: 2 pages, filter, 11 recorded steps, restart, backup and outage")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="проверить без открытия браузера")
    args = parser.parse_args()
    with TemporaryDirectory() as work, ExitStack() as stack:
        normal, outage = [stack.enter_context(site(Path(work) / (mode + ".db"), mode))
                          for mode in ("normal", "outage")]
        if args.check:
            verify(normal, outage)
            return
        for label, addr in (("Основной поиск", normal), ("Оба индекса отключены", outage)):
            print(label, "http://%s:%s/" % addr)
        for addr in (outage, normal):
            webbrowser.open_new_tab("http://%s:%s/" % addr)
        input("Закройте обе вкладки и нажмите Enter, чтобы завершить показ и удалить временный отбор. ")


if __name__ == "__main__":
    main()
