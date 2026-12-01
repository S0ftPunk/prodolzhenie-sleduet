"""LR6 news preparation and annotation control. Python standard library only."""
from pathlib import Path
from collections import Counter
from itertools import combinations
from datetime import datetime
import csv, hashlib, html, json, math, re, copy

VERSION = '1.2-annotation-draft'
GUIDELINE_VERSION = '1.0'
SPLITS = ('train', 'validation', 'test')
LABELS = {'0', '1', '2', 'U'}

def norm(text):
    return re.sub(r'\s+', ' ', text.lower().replace('ё', 'е')).strip()

def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()

def tokens(text):
    return re.findall(r'[а-яa-z0-9]+', norm(text))

def dump(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')

def write_csv(path, rows, fields):
    with Path(path).open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

def prepare(rows):
    clean, excluded, seen = [], [], set()
    for r in sorted(copy.deepcopy(rows), key=lambda x: x['id']):
        reason = ''
        if r.get('rights_status') != 'allowed_with_attribution':
            reason = 'rights_not_confirmed'
        elif not all(r.get(k) for k in ('id', 'title', 'text', 'story_id', 'split', 'revision_url', 'license', 'author_credit')):
            reason = 'missing_required_field'
        elif sha(norm(r['text'])) in seen:
            reason = 'duplicate_text'
        if reason:
            excluded.append({'id': r.get('id', ''), 'reason': reason})
            continue
        assert r['split'] in SPLITS, 'Unknown split'
        assert sha(norm(r['text'])) == r['sha256'], 'Input hash changed'
        seen.add(r['sha256'])
        clean.append(r)
    assert len({r['id'] for r in clean}) == len(clean), 'Duplicate ID'
    # Keep the frozen LR5 partition. Related groups must not cross its boundaries.
    for a, b in combinations(SPLITS, 2):
        for field in ('story_id', 'sha256', 'revision_url'):
            sa = {r[field] for r in clean if r['split'] == a}
            sb = {r[field] for r in clean if r['split'] == b}
            assert not sa & sb, f'Leakage: {field}: {a}/{b}'
    return clean, excluded

def fit_idf(rows):
    documents = [set(tokens(r['title']+' '+r['text'])) for r in rows if r['split'] == 'train']
    assert documents, 'Empty train'
    df = Counter(word for doc in documents for word in doc)
    return {word: math.log((1+len(documents))/(1+df[word]))+1 for word in sorted(df)}

def vectorize(row, idf):
    counts = Counter(tokens(row['title']+' '+row['text']))
    v = {w: (1+math.log(n))*idf[w] for w,n in counts.items() if w in idf}
    length = math.sqrt(sum(x*x for x in v.values()))
    return {w: round(v[w]/length, 10) for w in sorted(v)} if length else {}

def agreement(a, b):
    assert len(a) == len(b) and a
    po = sum(x == y for x,y in zip(a,b))/len(a)
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[x]*cb[x] for x in set(a+b))/len(a)**2
    return {'n': len(a), 'matches': sum(x == y for x,y in zip(a,b)),
            'observed_agreement': po, 'chance_agreement': pe,
            'cohen_kappa': (po-pe)/(1-pe) if pe < 1 else None}

def validate_annotations(entries, pairs):
    known = {p['pair_id'] for p in pairs}
    result = {}
    for key, entry in entries.items():
        assert key in known, f'Unknown pair: {key}'
        label = str(entry.get('label', '')).strip()
        if not label:
            continue
        assert label in LABELS, f'{key}: use 0, 1, 2 or U'
        assert str(entry.get('confidence', '')) in ('1','2','3'), f'{key}: confidence 1–3'
        assert str(entry.get('comment', '')).strip(), f'{key}: explain the decision'
        result[key] = dict(entry, label=label)
    return result

def analyze(pairs, answers_a, answers_b, adjudication, control):
    aa, bb = [validate_annotations(x, pairs) for x in (answers_a, answers_b)]
    common = [p['pair_id'] for p in pairs if p['pair_id'] in aa and p['pair_id'] in bb]
    stats = {'pilot_pairs': len(pairs), 'pass_a': len(aa), 'pass_b': len(bb),
             'paired': len(common), 'distribution_a': dict(Counter(x['label'] for x in aa.values())),
             'distribution_b': dict(Counter(x['label'] for x in bb.values())),
             'agreement': agreement([aa[k]['label'] for k in common], [bb[k]['label'] for k in common]) if common else None}
    modes = {'second_annotator', 'delayed_repeat'}
    assert control['mode'] in modes
    confirmed = bool(control.get('confirmed'))
    if confirmed:
        assert control.get('annotator_a') and control.get('annotator_b'), 'Fill participant identifiers'
        dates = [datetime.fromisoformat(control[k]) for k in ('date_a','date_b')]
        assert len(common) == len(pairs), 'Complete both passes before confirmation'
        if control['mode'] == 'second_annotator':
            assert control['annotator_a'] != control['annotator_b'], 'Second annotator must be another person'
        else:
            assert dates[1] > dates[0], 'Repeat must be later than first pass'
            assert control.get('alternative_approved'), 'Record agreement on alternative control'
    final, journal = [], []
    for p in pairs:
        k = p['pair_id']
        a, b = aa.get(k, {}).get('label', ''), bb.get(k, {}).get('label', '')
        decision, reason = '', ''
        if a and a == b and a != 'U':
            decision, reason = a, 'Совпадение двух проходов'
        elif a and b:
            resolution = adjudication.get(k, {})
            decision = str(resolution.get('label', ''))
            reason = resolution.get('reason', '').strip()
            assert not decision or (decision in {'0','1','2'} and reason), 'Resolution needs label and reason'
            journal.append({'pair_id': k, 'label_a': a, 'label_b': b, 'decision': decision,
                            'reason': reason, 'guideline_version': GUIDELINE_VERSION})
        final.append(dict(p, label=decision if confirmed else '',
                          status='confirmed' if decision and confirmed else 'pending',
                          reason=reason if confirmed else 'Ожидается подтверждённая проверка'))
    stats['final_labels'] = sum(bool(x['label']) for x in final)
    stats['unresolved'] = len(pairs)-stats['final_labels']
    stats['control_status'] = 'completed' if confirmed and not stats['unresolved'] else 'pending'
    return stats, final, journal

def checks(rows):
    clean, _ = prepare(rows)
    idf = fit_idf(clean)
    changed = copy.deepcopy(clean)
    for r in changed:
        if r['split'] != 'train':
            r['title'] = r['text'] = 'невидимоесловотеста'
    assert fit_idf(changed) == idf
    assert 'невидимоесловотеста' not in idf
    assert prepare(rows) == prepare(list(reversed(rows)))
    duplicate = copy.deepcopy(rows[0]); duplicate['id'] = 'DUP'
    # Sorting determines which identical record survives; one must be excluded.
    c, e = prepare(rows + [duplicate])
    assert len(c) == len(clean) and any(x['reason'] == 'duplicate_text' for x in e)
    bad = copy.deepcopy(rows)
    train_group = next(r['story_id'] for r in bad if r['split'] == 'train')
    next(r for r in bad if r['split'] == 'test')['story_id'] = train_group
    try:
        prepare(bad)
    except AssertionError as exc:
        assert 'Leakage' in str(exc)
    else:
        raise AssertionError('Cross-split group was not rejected')
    assert agreement(['0','0','1','1'], ['0','1','1','1'])['cohen_kappa'] == .5
    assert agreement(['2'], ['2'])['cohen_kappa'] is None
    return ['PASS: test и validation не меняют словарь и IDF',
            'PASS: результат не зависит от порядка входных записей',
            'PASS: точный дубликат исключается',
            'PASS: пересечение сюжетов обнаруживается',
            'PASS: каппа и вырожденный случай проверены']

def blind_form(rows, pairs, guideline, path):
    by_id = {r['id']: r for r in rows}
    cards = []
    for p in pairs:
        columns = []
        for field in ('id_a','id_b'):
            r = by_id[p[field]]
            columns.append('<article><h3>'+html.escape(r['title'])+'</h3><p>'+html.escape(r['published_at'])+
                           '</p><div style="white-space:pre-wrap">'+html.escape(r['text'])+'</div><p>Источник: <a href="'+
                           html.escape(r['revision_url'], quote=True)+'">сохранённая редакция</a></p><p>'+html.escape(r['author_credit'])+
                           '; '+html.escape(r['license'])+'</p></article>')
        cards.append('<section><h2>'+p['pair_id']+'</h2><div class="pair">'+''.join(columns)+
                     '</div><p>Ответ: 0 / 1 / 2 / U. Уверенность: 1 / 2 / 3. Обоснование: __________</p></section>')
    Path(path).write_text('<!doctype html><meta charset="utf-8"><title>Пилот разметки новостей</title>'+
        '<style>body{font:17px/1.5 system-ui;max-width:1200px;margin:32px auto;padding:16px;color:#17233a}'+
        'pre{white-space:pre-wrap;font:inherit}.pair{display:grid;grid-template-columns:1fr 1fr;gap:24px}'+
        'section{border-top:2px solid #bec9d5;padding:24px 0}article{padding:16px;background:#f4f6f9}'+
        '@media(max-width:700px){.pair{grid-template-columns:1fr}}</style>'+
        '<h1>Инструкция и пары для независимой разметки</h1><p>Готовые метки и группировка скрыты. '+
        'Запишите ответы в CSV-бланк. Не сверяйтесь с первым проходом или подсказками ИИ.</p><pre>'+
        html.escape(guideline)+'</pre>'+''.join(cards), encoding='utf-8')
