"""Минимальная локальная форма. Ответ API и страница используют один метод поиска."""
from html import escape as esc
from datetime import date

STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f8f6f0;color:#182f34;font:16px/1.5 Arial,sans-serif}
main{width:min(920px,92%);margin:34px auto 60px}
header,.meta,form,.row{display:flex;align-items:center;gap:14px}
header,.meta{justify-content:space-between}
header{border-top:5px solid;padding-top:12px}
h1,h2,h3{font-family:Georgia,serif;line-height:1.15;margin:0}
h1{font-size:clamp(28px,5vw,47px);letter-spacing:-1px}
h2{font-size:27px}
h3{font-size:22px;margin:6px 0}
small,.meta,label{font-size:13px;font-weight:bold;letter-spacing:.04em}
small,.meta{color:#496565}
section{padding:21px 24px;margin:24px 0 30px;background:#e6eeea;border-radius:6px}
form{margin:9px 0 10px}
select,button{padding:13px;border:1px solid #849c97;border-radius:4px;font:inherit;color:inherit}
select{min-width:0;flex:1;background:#fff}
button{color:white;background:#0c6158;cursor:pointer;border-color:#0c6158;font-weight:bold}
button:hover{background:#154944}
a{color:#075b54;text-underline-offset:3px}
p{margin:5px 0;font-size:15px}
.row{align-items:flex-start;border-top:1px solid #acbcb6;padding:20px 0}
.rank{font:30px Georgia,serif;color:#9e442a;min-width:47px}
article{flex:1;min-width:0;overflow-wrap:anywhere}
details{font-size:14px;margin-top:8px;color:#425b5c}
summary{cursor:pointer}
.note{margin:8px 0 20px;color:#445957}
.warn{padding:12px 16px;background:#ffe5c8;margin-bottom:16px}
footer{padding-top:12px;border-top:2px solid;font-size:13px}
@media(max-width:640px){header,form{align-items:stretch;flex-direction:column}
section{padding:15px}.rank{min-width:24px;font-size:22px}.meta{flex-wrap:wrap;gap:4px}
h3{font-size:19px}select{width:100%}}
"""


def link(url, label):
    return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a>'


def credit(row):
    licenses = " · ".join(link(url, f"Лицензия {i}") for i, url in enumerate(row["license_urls"], 1))
    return (f'<p>{esc(row["author_credit"])} · {link(row["revision_url"], "Источник")}</p>'
            f'<details><summary>Авторство и условия использования</summary>'
            f'{esc(row["license"])}<br>{licenses} · {link(row["history_url"], "История правок")}'
            f'<p>{esc(row["processing_note"])}</p></details>')


def render(engine, query):
    code, response = engine.search({"article_id": query})
    selected = response.get("article_id")
    options, source = [], ""
    for row in engine.choices():
        current = row["id"] == selected
        if current:
            source = credit(row)
        options.append(f'<option value="{esc(row["id"])}"{" selected" if current else ""}>'
                       f'{esc(row["id"])} · {esc(row["title"])}</option>')
    notices = {"invalid_input": "Выберите статью из списка.",
               "unavailable": "Статья недоступна. Выберите другую публикацию.",
               "search_unavailable": "Оба индекса недоступны. Проверьте архив вручную.",
               "no_matches": "Подходящих статей не найдено. Проверьте архив вручную."}
    message = notices.get(response["status"], "")
    if response.get("mode") == "tfidf":
        message = "Резервный поиск TF-IDF по словам может пропустить контекст. " + message
    warning = f'<p class="warn">{message}</p>' if message else ""
    cards = []
    for item in response["items"]:
        day = date.fromisoformat(item["published_at"]).strftime("%d.%m.%Y")
        score = f'{item["score"]:.4f}'.replace(".", ",")
        cards.append(f'<div class="row"><span class="rank">{item["rank"]:02}</span><article>'
                     f'<div class="meta"><span>{esc(item["id"])} · {day}</span>'
                     f'<span>Сходство {score}</span></div><h3>{esc(item["title"])}</h3>'
                     f'{credit(item)}</article></div>')
    mode = {"minilm": "MiniLM", "tfidf": "TF-IDF"}.get(response.get("mode"), "Поиск")
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Продолжение следует · Архив</title><style>{STYLE}</style></head>
<body><main><header><h1>Продолжение следует</h1><small>АРХИВ НОВОСТЕЙ / ЛР 11</small></header>
<section><label for="article">Исходная публикация</label><form action="/" method="get">
<select id="article" name="article_id">{''.join(options)}</select>
<button type="submit">Найти связанные</button></form>{source}</section>
{warning}<div class="meta"><h2>Кандидаты для проверки</h2><span>{mode} · {len(cards)}</span></div>
<p class="note">Сходство текстов не подтверждает связь событий. Сверьте даты и источники.</p>
{''.join(cards)}<footer>Решение о продолжении сюжета принимает редактор.</footer></main></body></html>"""
