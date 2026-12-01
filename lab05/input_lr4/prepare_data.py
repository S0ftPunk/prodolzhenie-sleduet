"""Extract source article bodies and audit the local open-license news corpus.

No network calls, language models, summaries or text generation are used here.
"""
from pathlib import Path
from html.parser import HTMLParser
import json, re, hashlib, csv, itertools, collections
from datetime import date

BASE=Path(__file__).resolve().parent
DATA=BASE/'data'
MONTHS=dict(zip('января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split(),range(1,13)))

class Node:
    def __init__(self,tag='root',attrs=()):self.tag=tag;self.attrs=dict(attrs);self.children=[]
    def text(self):return ''.join(c if isinstance(c,str) else c.text() for c in self.children)
    def has_id(self,value):return self.attrs.get('id')==value or any(c.has_id(value) for c in self.children if isinstance(c,Node))

class Tree(HTMLParser):
    VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
    def __init__(self):super().__init__(convert_charrefs=True);self.root=Node();self.stack=[self.root]
    def handle_starttag(self,tag,attrs):
        n=Node(tag,attrs);self.stack[-1].children.append(n)
        if tag not in self.VOID:self.stack.append(n)
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in self.VOID:self.handle_endtag(tag)
    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,0,-1):
            if self.stack[i].tag==tag:self.stack=self.stack[:i];break
    def handle_data(self,text):self.stack[-1].children.append(re.sub(r'\s+',' ',text))

SKIP_CLASSES={'otherNews','noprint','toc','mw-editsection','gallery','mw-gallery-traditional','navbox','catlinks','metadata','references','reflist','reference','thumb','mw-empty-elt'}
BLOCKS={'p','div','blockquote','li','ul','ol','table','tr','td','th','h1','h2','h3','h4','h5','h6','center','section','dl','dt','dd'}

def extract_body(source_html):
    tree=Tree();tree.feed(source_html)
    top=next((n for n in tree.root.children if isinstance(n,Node) and 'mw-parser-output' in n.attrs.get('class','').split()),tree.root)
    out=[];stopped=False
    def walk(n):
        nonlocal stopped
        if stopped:return
        if isinstance(n,str):out.append(n);return
        classes=set(n.attrs.get('class','').split())
        if 'robots-nocontent' in classes:
            stopped=True;return
        if n.tag=='small' and 'Архивная копия' in n.text() and 'Wayback Machine' in n.text():return
        if n.tag in {'script','style','figure','figcaption','img','audio','video'} or classes & SKIP_CLASSES:return
        if n.has_id('datebegin'):return
        heading=n.text().strip().replace('[править]','').strip()
        if n.tag in {'h2','h3'} and heading in {'Источники','Ссылки','Примечания','См. также','См.также'}:
            stopped=True;return
        # Parser versions sometimes wrap section headings in a div.
        if n.tag=='div' and any(isinstance(c,Node) and c.tag in {'h2','h3'} and c.text().strip() in {'Источники','Ссылки','Примечания','См. также'} for c in n.children):
            stopped=True;return
        if n.tag in {'table','div'} and ('Эта статья содержит материалы из статьи' in n.text()[:350] or 'Вы можете помочь Викиновостям' in n.text()[:350]):return
        if n.tag in BLOCKS:out.append('\n')
        if n.tag=='br':out.append('\n')
        for child in n.children:walk(child)
        if n.tag in BLOCKS:out.append('\n')
    for n in top.children:walk(n)
    lines=[re.sub(r'[ \t\r\f\v]+',' ',s).strip() for s in ''.join(out).splitlines()]
    return '\n\n'.join(s for s in lines if s)

def norm(text):return re.sub(r'\s+',' ',text.lower().replace('ё','е')).strip()
def sha(text):return hashlib.sha256(text.encode('utf-8')).hexdigest()
def write_jsonl(name,rows):(DATA/name).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
def write_csv(name,rows,fields):
    with (DATA/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for row in rows:w.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v for k,v in row.items()})

def prepare():
    selection=json.loads((DATA/'selection.json').read_text(encoding='utf-8'))
    rows=[];excluded=[];hashes=set();urls=set()
    (BASE/'texts').mkdir(exist_ok=True)
    for item in selection:
        pid=item['pageid'];p=json.loads((DATA/'raw'/f'{pid}.json').read_text(encoding='utf-8'))
        parsed=json.loads((DATA/'rendered'/f'{pid}.json').read_text(encoding='utf-8'))['parse']
        rev=p['revisions'][0];wiki=rev['slots']['main']['content']
        assert parsed['revid']==rev['revid'] and parsed['pageid']==pid
        text=extract_body(parsed['text'])
        m=re.search(r'\{\{дата\|\s*(\d{1,2})\s+(\w+)\s+(\d{4})',wiki,re.I)
        published=f'{m[3]}-{MONTHS[m[2].lower()]:02}-{int(m[1]):02}' if m else ''
        r={**item,'title':p['title'],'text':text,'published_at':published,'retrieved_at':'2026-11-25',
           'url':p['fullurl'],'revision_id':rev['revid'],'revision_timestamp':rev['timestamp'],
           'revision_url':f'https://ru.wikinews.org/w/index.php?oldid={rev["revid"]}',
           'history_url':f'https://ru.wikinews.org/w/index.php?curid={pid}&action=history',
           'synthetic':False,'ai_rewritten':False,'language':'ru','rights_status':'allowed_with_attribution',
           'raw_sha256':sha(wiki),'sha256':sha(norm(text)),'text_chars':len(text),
           'processing_note':'Извлечение опубликованного текста из HTML; удалены дата, изображения с подписями, навигация, комментарии, технические пометки Wayback и раздел источников; сохранены формулировки, цитаты, списки и порядок абзацев.'}
        reason=''
        if not published or not text or not p['title']:reason='missing_required'
        elif date.fromisoformat(published)>date(2026,11,25):reason='future_date'
        elif r['sha256'] in hashes or r['revision_url'] in urls:reason='exact_duplicate'
        if reason:excluded.append({'id':r['id'],'reason':reason});continue
        hashes.add(r['sha256']);urls.add(r['revision_url']);rows.append(r)
        header=f"{r['title']}\nДата публикации: {published}\nАвторство: {r['author_credit']}\nИсходная редакция: {r['revision_url']}\nИстория авторства: {r['history_url']}\n"
        if r.get('original_url'):header+=f"Первоисточник: {r['original_title']} — {r['original_url']}\n"
        header+='Лицензии: '+'; '.join(r['license_urls'])+'\nИзменения: '+r['processing_note']+'\n\n--- ТЕКСТ ПУБЛИКАЦИИ ---\n\n'
        (BASE/'texts'/f"{r['id']}.txt").write_text(header+text+'\n',encoding='utf-8')
    write_jsonl('news.jsonl',rows)
    write_csv('news.csv',rows,['id','title','text','topic','published_at','retrieved_at','source_id','story_id','split','url','revision_url','history_url','original_url','original_title','author_credit','license','license_urls','license_evidence_urls','rights_status','synthetic','ai_rewritten','sha256'])
    write_csv('manifest.csv',rows,['id','title','topic','published_at','source_id','story_id','split','revision_id','revision_url','original_url','author_credit','sha256','text_chars'])
    write_csv('excluded.csv',excluded,['id','reason'])
    checks=[]
    for a,b in itertools.combinations(['train','validation','test'],2):
        c={'comparison':a+' / '+b}
        for field in ['id','story_id','revision_url','sha256']:
            c['common_'+field]=len({r[field] for r in rows if r['split']==a}&{r[field] for r in rows if r['split']==b})
        checks.append(c)
    write_csv('checks.csv',checks,list(checks[0]))
    def shingles(text):
        tokens=re.findall(r'[а-яa-z0-9]+',norm(text));return {tuple(tokens[i:i+5]) for i in range(len(tokens)-4)}
    sh={r['id']:shingles(r['text']) for r in rows};near=[]
    for a,b in itertools.combinations(rows,2):
        score=len(sh[a['id']]&sh[b['id']])/max(1,len(sh[a['id']]|sh[b['id']]))
        if a['split']!=b['split']:near.append({'left':a['id'],'right':b['id'],'jaccard_5grams':round(score,6)})
    near.sort(key=lambda x:x['jaccard_5grams'],reverse=True)
    write_csv('similarity_check.csv',near[:10],['left','right','jaccard_5grams'])
    audit={'raw':len(selection),'clean':len(rows),'excluded_after_ingestion':len(excluded),'groups':len({r['story_id'] for r in rows}),
           'by_source':dict(collections.Counter(r['source_id'] for r in rows)),
           'by_topic':dict(collections.Counter(r['topic'] for r in rows)),
           'by_split':dict(collections.Counter(r['split'] for r in rows)),
           'topics_by_split':{s:dict(collections.Counter(r['topic'] for r in rows if r['split']==s)) for s in ['train','validation','test']},
           'date_min':min(r['published_at'] for r in rows),'date_max':max(r['published_at'] for r in rows),
           'synthetic_count':sum(r['synthetic'] for r in rows),'ai_rewritten_count':sum(r['ai_rewritten'] for r in rows),
           'missing_text':sum(not r['text'] for r in rows),'missing_date':sum(not r['published_at'] for r in rows),
           'text_chars_total':sum(r['text_chars'] for r in rows),'text_chars_min':min(r['text_chars'] for r in rows),'text_chars_max':max(r['text_chars'] for r in rows),
           'checks':checks,'max_cross_split_jaccard':near[0]['jaccard_5grams'] if near else None,
           'cross_split_pairs_above_065':[r for r in near if r['jaccard_5grams']>=.65],
           'expert_labels_count':0,'model_trained':False}
    assert len(rows)==24 and not excluded
    assert all(not v for c in checks for k,v in c.items() if k!='comparison')
    assert not audit['cross_split_pairs_above_065']
    assert all(not any(x in r['text'] for x in ['{{','[[','Эта статья содержит материалы','Источник — https://']) for r in rows)
    (DATA/'audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    return rows,audit

if __name__=='__main__':
    rows,audit=prepare();print(json.dumps(audit,ensure_ascii=True,indent=2))
