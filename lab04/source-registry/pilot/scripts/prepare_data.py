"""Offline, deterministic data audit for Continue Story Lab 4."""
from pathlib import Path
import json, re, hashlib, unicodedata, csv, itertools, collections, html

ROOT=Path(__file__).resolve().parents[1]
RAW=ROOT/'data'/'raw'
GROUPS={'G01':'Джеймс Уэбб','G02':'Curiosity','G03':'Розетта','G04':'Новые горизонты','G05':'Хаябуса-2','G06':'Спектр-РГ','G07':'Луна-25'}
SPLITS={'G01':'train','G02':'train','G03':'train','G05':'validation','G06':'test','G07':'test'}
MONTHS=dict(zip('января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split(),range(1,13)))

def sha(text): return hashlib.sha256(text.encode('utf-8')).hexdigest()
def norm(text): return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',text).lower().replace('ё','е')).strip()

def wikiclean(wiki):
    text=re.split(r'(?im)^\s*==+\s*(?:Источники|Ссылки|Примечания)\s*==+',wiki)[0]
    text=re.sub(r'<!--.*?-->','',text,flags=re.S)
    text=re.sub(r'\{\|.*?\|\}','',text,flags=re.S)  # embedded social posts / layout tables
    # Resolve innermost templates before outer templates; preserve quote/language contents.
    def template(m):
        parts=m.group(1).split('|'); name=parts[0].strip().lower()
        if name in ('цитата','quote'): return next((p[6:] for p in parts[1:] if p.startswith('текст=')),parts[1] if len(parts)>1 else '')
        if name.startswith('lang-'): return parts[-1]
        return ''
    while re.search(r'\{\{[^{}]*\}\}',text): text=re.sub(r'\{\{([^{}]*)\}\}',template,text)
    # Remove complete file transclusions, including nested wiki links in captions.
    i=0; buf=[]
    while i<len(text):
        if re.match(r'\[\[(?:File|Image|Файл|Изображение):',text[i:],re.I):
            depth=1;j=i+2
            while j<len(text) and depth:
                if text[j:j+2]=='[[':depth+=1;j+=2
                elif text[j:j+2]==']]':depth-=1;j+=2
                else:j+=1
            i=j
        else:buf.append(text[i]);i+=1
    text=''.join(buf)
    while re.search(r'\[\[[^\[\]]*\]\]',text):
        text=re.sub(r'\[\[([^\[\]]*)\]\]',lambda m:'' if re.match(r'(Категория|Category):',m[1],re.I) else m[1].split('|')[-1],text)
    text=re.sub(r'\[https?://[^\s\]]+(?:\s+([^\]]*))?\]',lambda m:m[1] or '',text)
    text=re.sub(r'<ref\b[^>]*>.*?</ref>|<ref\b[^>]*/>','',text,flags=re.S|re.I)
    text=re.sub(r'<[^>]+>',' ',text)
    text=re.sub(r"'{2,5}",'',text)
    text=re.sub(r'(?m)^\s*[=*#]+\s*','',text)
    text=re.sub(r'https?://\S+','',text)
    return re.sub(r'\s+',' ',html.unescape(text)).strip()

def write_jsonl(path,rows):
    path.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows),encoding='utf-8')

def prepare():
    loaded=[];clean=[];excluded=[];seen=set()
    selection=json.loads((RAW/'selection.json').read_text(encoding='utf-8'))['selected_pageids']
    saved_exclusions={r['pageid']:r for r in (json.loads(line) for line in (ROOT/'data'/'excluded.jsonl').read_text(encoding='utf-8').splitlines())} if (ROOT/'data'/'excluded.jsonl').exists() else {}
    for pid in selection:
        if not (RAW/f'{pid}.json').exists():
            if pid not in saved_exclusions: raise FileNotFoundError(f'Unexplained missing raw page {pid}')
            excluded.append(saved_exclusions[pid]);loaded.append({'id':saved_exclusions[pid]['id']})
            continue
        obj=json.loads((RAW/f'{pid}.json').read_text(encoding='utf-8'))
        p=obj['response']['query']['pages'][0];rev=p['revisions'][0];wiki=rev['slots']['main']['content']
        group=obj['selection']['groups'][0]
        date_match=re.search(r'\{\{дата\|\s*(\d{1,2})\s+(\w+)\s+(\d{4})',wiki,re.I)
        date=(f'{date_match[3]}-{MONTHS[date_match[2].lower()]:02d}-{int(date_match[1]):02d}') if date_match else None
        text=wikiclean(wiki)
        is_newsru=bool(re.search(r'\{\{NEWSru\.com\|',wiki,re.I))
        is_original=pid in (107041,219691)
        primary=re.search(r'\{\{NEWSru\.com\|url=([^|}\s]+)',wiki,re.I)
        history=f'https://ru.wikinews.org/w/index.php?curid={pid}&action=history'
        r={'id':f'WN{pid}','pageid':pid,'title':p['title'],'text':text,'published_at':date,
           'date_basis':'article_date_template','revision_id':rev['revid'],'revision_timestamp':rev['timestamp'],
           'retrieved_on':'2026-11-23','source_id':'S02' if is_newsru else 'S01' if is_original else 'S03',
           'source':'Русские Викиновости','url':p['fullurl'],'revision_url':f'https://ru.wikinews.org/w/index.php?oldid={rev["revid"]}',
           'history_url':history,'original_url':primary[1] if primary else None,
           'author_credit':'NEWSru.com; участники Русских Викиновостей' if is_newsru else 'Участники Русских Викиновостей',
           'license':(['CC-BY-2.5','CC-BY-4.0'] if is_newsru else ['CC-BY-2.5'] if is_original else []),
           'license_basis':'NEWSru.com template + Wikinews copyright policy' if is_newsru else 'Wikinews copyright policy for pre-2025 text' if is_original else 'not verified',
           'rights_status':'allowed_with_attribution' if is_newsru or is_original else 'unknown',
           'synthetic':False,'language':'ru','topic':'Космонавтика','story_group':group,'group_label':GROUPS[group],
           'categories':[c['title'].removeprefix('Категория:') for c in p.get('categories',[])],
           'raw_sha256':sha(wiki),'sha256':sha(norm(text)), 'split':SPLITS.get(group)}
        loaded.append(r)
        reason=None
        if r['rights_status']=='unknown':reason='rights_unknown'
        elif not r['title'] or len(r['text'])<150 or not date:reason='required_fields'
        elif r['sha256'] in seen:reason='exact_duplicate'
        if reason: excluded.append({'id':r['id'],'pageid':pid,'title':r['title'],'reason':reason,'url':r['url']})
        else:seen.add(r['sha256']);clean.append(r)
    write_jsonl(ROOT/'data'/'articles.jsonl',clean)
    write_jsonl(ROOT/'data'/'excluded.jsonl',excluded)
    with (ROOT/'data'/'manifest.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['id','title','published_at','source_id','story_group','group_label','split','rights_status','sha256','revision_id','revision_url','history_url','original_url']
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(clean)
    # Character-free 5-token shingles flag potential rewritten copies across groups.
    def shingles(t):
        tokens=re.findall(r'[а-яa-z0-9]+',norm(t));return {tuple(tokens[i:i+5]) for i in range(len(tokens)-4)}
    sh={r['id']:shingles(r['text']) for r in clean}
    pairs=[]
    for a,b in itertools.combinations(clean,2):
        j=len(sh[a['id']] & sh[b['id']])/max(1,len(sh[a['id']] | sh[b['id']]))
        pairs.append({'left':a['id'],'right':b['id'],'jaccard':round(j,6),'same_group':a['story_group']==b['story_group'],'cross_split':a['split']!=b['split']})
    pairs.sort(key=lambda x:x['jaccard'],reverse=True)
    write_jsonl(ROOT/'data'/'similarity_pairs.jsonl',pairs)
    checks=[]
    for a,b in itertools.combinations(('train','validation','test'),2):
        x=[r for r in clean if r['split']==a];y=[r for r in clean if r['split']==b]
        checks.append({'pair':a+'/'+b,'id_overlap':len({r['id'] for r in x}&{r['id'] for r in y}),
                       'group_overlap':len({r['story_group'] for r in x}&{r['story_group'] for r in y}),
                       'hash_overlap':len({r['sha256'] for r in x}&{r['sha256'] for r in y})})
    dates=sorted(r['published_at'] for r in clean)
    audit={'version':'1.0','as_of':'2026-11-23','search_hits':sum(len(x['response']['query']['search']) for x in json.loads((RAW/'searches.json').read_text(encoding='utf-8'))),
           'raw_records':len(loaded),'clean_records':len(clean),'excluded':dict(collections.Counter(r['reason'] for r in excluded)),
           'by_group':dict(collections.Counter(r['story_group'] for r in clean)),'by_split':dict(collections.Counter(r['split'] for r in clean)),
           'by_source':dict(collections.Counter(r['source_id'] for r in clean)),'by_year':dict(sorted(collections.Counter(r['published_at'][:4] for r in clean).items())),
           'date_min':dates[0],'date_max':dates[-1],'text_chars_min':min(len(r['text']) for r in clean),'text_chars_max':max(len(r['text']) for r in clean),
           'missing_date':sum(r['published_at'] is None for r in clean),'missing_text':sum(not r['text'] for r in clean),'synthetic_count':sum(r['synthetic'] for r in clean),
           'checks':checks,'near_duplicate_threshold':0.65,'cross_group_near_duplicates':[p for p in pairs if not p['same_group'] and p['jaccard']>=0.65],
           'max_cross_split_jaccard':max(p['jaccard'] for p in pairs if p['cross_split']),
           'expert_labels_count':0,'metrics_computed':False}
    assert all(not c[k] for c in checks for k in ('id_overlap','group_overlap','hash_overlap'))
    assert not audit['cross_group_near_duplicates']
    assert len(clean)==26 and set(r['split'] for r in clean)=={'train','validation','test'}
    assert not any('{{' in r['text'] or '[[' in r['text'] or 'https://' in r['text'] for r in clean)
    (ROOT/'data'/'audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(audit,ensure_ascii=True,indent=2))
    return clean,audit

if __name__=='__main__':prepare()
