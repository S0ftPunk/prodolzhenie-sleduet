"""Одна встреча — один запуск, без записей из предыдущей сессии."""
from contextlib import ExitStack
from pathlib import Path
import json
import tempfile
import webbrowser

from lab13.server import site

HERE = Path(__file__).resolve().parent


def render(addresses):
    tasks=json.loads((HERE/"tasks.json").read_text(encoding="utf-8"))
    for task in tasks:
        task["urls"]=["http://%s:%s/" % addresses[mode] for mode in task["mode"]]
    return (HERE/"moderator.html").read_text(encoding="utf-8").replace(
        "/*TASKS*/[]", json.dumps(tasks,ensure_ascii=False))


def main():
    with tempfile.TemporaryDirectory() as work, ExitStack() as stack:
        root=Path(work)
        addresses={mode:stack.enter_context(site(root/(mode+".db"),mode))
                   for mode in ("normal","fallback","outage")}
        page=root/"session.html"
        page.write_text(render(addresses),encoding="utf-8")
        print("Форма ведущего:",page.as_uri(),flush=True)
        webbrowser.open(page.as_uri())
        input("После выгрузки заметок закройте вкладки этой сессии и нажмите Enter. ")


if __name__=="__main__":
    main()
