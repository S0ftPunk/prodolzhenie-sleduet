from pathlib import Path
import json
from collections import Counter
p=Path(__file__).resolve().parents[1]
r=json.loads((p/'data/source_registry.json').read_text(encoding='utf-8'))
assert len(r)==60
assert len({x['source_id'] for x in r})==60
assert len({x['url'] for x in r})==60
assert sorted(Counter(x['sector'] for x in r).values())==[10]*6
assert sum(x['raw_articles'] for x in r)==0 and sum(x['clean_articles'] for x in r)==0
assert all(x['received_on'] is None and not x['synthetic'] for x in r)
assert Counter(x['rights_status'] for x in r)=={'unknown':57,'permission_required':3}
assert not (p/'data/articles.jsonl').read_text(encoding='utf-8').strip()
a=json.loads((p/'data/audit.json').read_text(encoding='utf-8'))
assert a['registered_sources']==len(r) and a['main_split_audit']=='not_applicable_no_articles'
pilot=[json.loads(s) for s in (p/'pilot/data/articles.jsonl').read_text(encoding='utf-8').splitlines()]
assert len(pilot)==26
print('OK: 60 sources, 6 x 10, main corpus empty, technical pilot separate (26).')
