"""Запустить браузер на локальной странице ЛР 13 и проверить состояния интерфейса."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from threading import Thread
from http.server import ThreadingHTTPServer

from lab13.server import Alpha, Handler

HERE = Path(__file__).resolve().parent


class TestPage(Handler):
    def send_body(self, code, data, mime):
        if self.path == "/alpha.js":
            steps = (HERE / "browser_steps.js").read_text(encoding="utf-8")
            data += ("\n;" + steps.replace("SCENARIO",json.dumps(self.server.scenario))).encode()
        super().send_body(code, data, mime)


def run(browser, folder, scenario):
    mode = scenario if scenario in ("outage","fallback") else "normal"
    with ThreadingHTTPServer(("127.0.0.1",0),TestPage) as httpd:
        httpd.engine = Alpha(folder / (scenario + ".db"),mode)
        httpd.scenario = scenario
        thread = Thread(target=httpd.serve_forever, kwargs={"poll_interval":.03},daemon=True)
        thread.start()
        try:
            args = [browser,"--headless","--disable-background-networking","--no-first-run",
                    "--disable-extensions","--disable-sync","--disable-gpu","--hide-scrollbars",
                    "--virtual-time-budget=9000","--window-size=1060,880",
                    "--user-data-dir="+str(folder/scenario),"http://%s:%s/" % httpd.server_address]
            screen = folder/(scenario+".png")
            proc = subprocess.run(args[:1]+["--dump-dom","--screenshot="+str(screen)]+args[1:],
                                  capture_output=True,timeout=45,check=True)
            match = re.search(r'<script[^>]*id="walk-report"[^>]*>(.*?)</script>',
                              proc.stdout.decode("utf-8"),re.S)
            if not match or not screen.exists():
                raise RuntimeError("Браузер не вернул протокол и снимок страницы")
            return json.loads(match[1])
        finally:
            httpd.shutdown()
            thread.join()


def check(rows):
    if any("error" in r for r in rows):
        raise ValueError(rows)
    states = {row["step"]:row for row in rows}
    expected = {"T1.start":["N004","N007","N008"],"T2.start":["N004"],
                "T2.context":["N007","N003","N004","N024"],"T3.fresh":[],
                "T3.continue":["N024","N007"],"T4.A":["N007","N021","N008","N004"],"T4.B":[]}
    for key, ids in expected.items():
        if [x["label"][:4] for x in states[key]["items"]] != ids:
            raise ValueError(key)
    for key in ("T1.saved","T1.repeat","T4.saved"):
        if "N004" not in states[key]["shortlist"]:
            raise ValueError(key)
    if (states["T3.continue"]["later_only"] or not states["T3.fresh"]["later_only"]
            or "503" not in states["T4.B"]["notice"] or "TF-IDF" not in states["T4.A"]["warning"]
            or "Более поздних" not in states["T3.fresh"]["notice"] or len(states)!=10):
        raise ValueError("Различаются состояния поиска")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser",default=shutil.which("google-chrome") or shutil.which("chromium")
                        or r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    parser.add_argument("--out",type=Path,default=HERE/"private"/"repeat")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        root = Path(work)
        rows = []
        for name in ("flow","fresh","fallback","outage"):
            batch=run(args.browser,root,name)
            print(name,[r.get("step",r.get("error")) for r in batch],flush=True)
            rows.extend(batch)
        check(rows)
        for screen in root.glob("*.png"):
            shutil.copyfile(screen,args.out/screen.name)
        (args.out/"trace.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2)+"\n",
                                           encoding="utf-8",newline="\n")
    print("OK: 10 interface states")


if __name__ == "__main__":
    main()
