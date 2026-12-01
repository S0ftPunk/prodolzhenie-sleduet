"""Offline EDA for the fixed LR4 news corpus. Run: python eda.py.

Requires reportlab and pypdfium2 for SVG/PNG figures. No network or model calls.
The input snapshot is read-only; all outputs are written to results/.
"""
from pathlib import Path
from collections import Counter
from datetime import date, datetime
from itertools import combinations
import csv, hashlib, html, importlib.util, json, re, statistics

BASE = Path(__file__).resolve().parent
INPUT = BASE / 'input_lr4'
OUT = BASE / 'results'
TOPICS = ['спорт', 'политика', 'технологии', 'развлечения', 'медиа', 'бьюти']
SPLITS = ['train', 'validation', 'test']
PAIRS = list(combinations(SPLITS, 2))
AS_OF = date(2026, 11, 29)

def read_csv(name):
    with (INPUT / 'data' / name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def write_csv(name, rows, fields):
    with (OUT / name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

def norm(text):
    return re.sub(r'\s+', ' ', text.lower().replace('ё', 'е')).strip()

def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()

def tokens(text):
    return re.findall(r'[а-яa-z0-9]+', norm(text))

def shingles(text):
    t = tokens(text)
    return {tuple(t[i:i+5]) for i in range(max(0, len(t)-4))}

def valid_date(value):
    try:
        return bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', value)) and date.fromisoformat(value) <= AS_OF
    except (ValueError, TypeError):
        return False

def run():
    OUT.mkdir(exist_ok=True)
    rows = [json.loads(s) for s in (INPUT/'data/news.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()]
    sources = {r['source_id']: r['name'] for r in read_csv('sources.csv')}
    groups = read_csv('groups.csv')
    candidates = read_csv('candidate_review.csv')
    lengths = [len(r['text']) for r in rows]
    q1, median, q3 = statistics.quantiles(lengths, n=4, method='inclusive')
    upper = q3 + 1.5*(q3-q1)
    outliers = [r['id'] for r in rows if len(r['text']) > upper or len(r['text']) < q1-1.5*(q3-q1)]
    fields = ['id','pageid','revision_id','title','text','published_at','retrieved_at',
              'revision_timestamp','source_id','author_credit','url','revision_url',
              'history_url','license','license_urls','license_evidence_urls','rights_status',
              'topic','story_id','split','language','text_chars','sha256','raw_sha256','processing_note']
    missing = {k: sum(r.get(k) is None or r.get(k)=='' or r.get(k)==[] for r in rows) for k in fields}
    optional = {k: sum(not r.get(k) for r in rows) for k in ['original_url','original_title']}
    overlaps = []
    for a,b in PAIRS:
        entry = {'comparison': a+' / '+b}
        for field in ['id','story_id','revision_url','sha256','source_id','author_credit']:
            values = [{norm(html.unescape(str(r[field]))) for r in rows if r['split']==s} for s in [a,b]]
            common = sorted(values[0] & values[1])
            entry[field] = len(common)
            entry[field+'_values'] = '; '.join(common)
        overlaps.append(entry)
    sims = []
    sets = {r['id']: shingles(r['text']) for r in rows}
    for a,b in combinations(rows,2):
        sa,sb = sets[a['id']],sets[b['id']]
        sims.append({'id_a':a['id'],'id_b':b['id'],'cross_split':a['split']!=b['split'],
                     'same_story':a['story_id']==b['story_id'],
                     'jaccard_5gram':len(sa&sb)/len(sa|sb) if sa|sb else 0.0})
    cross = [x for x in sims if x['cross_split']]
    spec = importlib.util.spec_from_file_location('lr4_prepare', INPUT/'prepare_data.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    extraction_bad, raw_hash_bad, raw_revision_bad, txt_bad = [],[],[],[]
    for r in rows:
        raw = json.loads((INPUT/'data/raw'/f"{r['pageid']}.json").read_text(encoding='utf-8'))
        parsed = json.loads((INPUT/'data/rendered'/f"{r['pageid']}.json").read_text(encoding='utf-8'))['parse']
        rev = raw['revisions'][0]
        if module.extract_body(parsed['text']) != r['text']: extraction_bad.append(r['id'])
        if sha(rev['slots']['main']['content']) != r['raw_sha256']: raw_hash_bad.append(r['id'])
        if not (rev['revid']==parsed['revid']==r['revision_id']): raw_revision_bad.append(r['id'])
        saved = (INPUT/'texts'/f"{r['id']}.txt").read_text(encoding='utf-8')
        if saved.split('--- ТЕКСТ ПУБЛИКАЦИИ ---\n\n',1)[1].rstrip('\n') != r['text']: txt_bad.append(r['id'])
    table_rows = read_csv('news.csv')
    csv_bad = sum(a['id']!=b['id'] or a['text']!=b['text'] for a,b in zip(rows, table_rows)) + abs(len(rows)-len(table_rows))
    dates = [date.fromisoformat(r['published_at']) for r in rows]
    late_revisions = [r['id'] for r in rows if datetime.fromisoformat(r['revision_timestamp'].replace('Z','+00:00')).date() > date.fromisoformat(r['published_at'])]
    group_expected = {g['story_id']:g for g in groups}
    group_bad = sum(r['story_id'] not in group_expected or group_expected[r['story_id']]['split']!=r['split'] or r['id'] not in group_expected[r['story_id']]['ids'].split(', ') for r in rows)
    checks=[]
    def check(code, title, value, ok, decision, warning=False):
        checks.append({'code':code,'check':title,'result':str(value),'status':('REVIEW' if warning else 'PASS') if ok else 'FAIL','decision':decision})
    raw_count = len(json.loads((INPUT/'data/selection.json').read_text(encoding='utf-8')))
    excluded_count = len(read_csv('excluded.csv'))
    check('Q01','Рабочий raw / clean / исключено',f'{raw_count} / {len(rows)} / {excluded_count}',raw_count==len(rows)+excluded_count and len(rows)==24 and excluded_count==0,'Версия корпуса сохранена; отбор кандидатов учитывать отдельно')
    check('Q02','Пропуски обязательных полей',sum(missing.values()),sum(missing.values())==0,'Не заполнять неизвестные значения выдуманными сведениями')
    dup = {f:len(rows)-len({r[f] for r in rows}) for f in ['id','pageid','revision_url','sha256']}
    check('Q03','Повторы ID / pageid / версии / хеша',' / '.join(map(str,dup.values())),not any(dup.values()),'Сохранить все статьи; близкий сюжет не равен точному дублю')
    check('Q04','Расхождения длины / SHA-256',f"{sum(r['text_chars']!=len(r['text']) for r in rows)} / {sum(r['sha256']!=sha(norm(r['text'])) for r in rows)}",all(r['text_chars']==len(r['text']) and r['sha256']==sha(norm(r['text'])) for r in rows),'Размер и нормализованный хеш пересчитаны')
    check('Q05','Ошибки даты публикации / будущие даты',sum(not valid_date(r['published_at']) for r in rows),all(valid_date(r['published_at']) for r in rows),'Проверка относительно 29.11.2026')
    valid_values = all(r['topic'] in TOPICS and r['split'] in SPLITS and r['source_id'] in sources and r['language']=='ru' and r['rights_status']=='allowed_with_attribution' and r['synthetic'] is False and r['ai_rewritten'] is False for r in rows)
    check('Q06','Допустимые значения и логические флаги',int(not valid_values),valid_values,'Нет синтетических новостей или пересказов ИИ по полям реестра')
    check('Q07','Расхождения с HTML / raw-хешем / редакцией / TXT / CSV',f'{len(extraction_bad)} / {len(raw_hash_bad)} / {len(raw_revision_bad)} / {len(txt_bad)} / {csv_bad}',not any([extraction_bad,raw_hash_bad,raw_revision_bad,txt_bad,csv_bad]),'Повторное извлечение из сохранённых HTML без сети')
    check('Q08','Ошибки реестра сюжетных групп',group_bad,group_bad==0,'Разделение ЛР4 сохранено')
    for field,code,label in [('story_id','Q09','Общие сюжетные группы между частями'),('sha256','Q10','Общие хеши между частями')]:
        vals=[x[field] for x in overlaps]
        check(code,label,' / '.join(map(str,vals)),not any(vals),'Порядок: train/validation; train/test; validation/test')
    check('Q11','Близкие копии между частями при Jaccard >= 0,65',sum(x['jaccard_5gram']>=.65 for x in cross),not any(x['jaccard_5gram']>=.65 for x in cross),'Пятисловные шинглы; смысловую утечку этот тест не исключает')
    absent={s:[t for t in TOPICS if not any(r['split']==s and r['topic']==t for r in rows)] for s in SPLITS}
    check('Q12','Число отсутствующих тем train / validation / test',' / '.join(str(len(absent[s])) for s in SPLITS),True,'Добавить независимые истории недостающих тем; не дробить существующие группы',True)
    check('Q13','Выбросы длины по правилу 1,5 IQR',', '.join(outliers),True,'Сохранить тексты; при поиске проверить нормализацию длины и разбиение на фрагменты',True)
    check('Q14','Общие издатели между частями',' / '.join(str(x['source_id']) for x in overlaps),True,'Split разделяет сюжеты, но не издателей',True)
    check('Q15','Общие нормализованные строки авторства',' / '.join(str(x['author_credit']) for x in overlaps),True,'Авторская независимость не обеспечена; строка авторства не является ID человека',True)
    check('Q16','Редакция позднее дня публикации',len(late_revisions),True,'Не использовать эти редакции для доказательства прогноза на дату события',True)
    check('Q17','Пустые необязательные original_url / original_title',f"{optional['original_url']} / {optional['original_title']}",True,'У авторских материалов Викиновостей это допустимо; не удалять',True)
    questions = [
      ('1','Равномерно ли представлены шесть тем?','01_topics','При дисбалансе изменить сбор; при балансе не вводить веса только по частотам'),
      ('2','Какие первоначальные издатели преобладают?','02_sources','Расширить источники и ограничить выводы о переносе на другие редакции'),
      ('3','Есть ли все темы в каждой части?','03_split_topics','Добрать независимые истории; сохранить сюжетные группы целиком'),
      ('4','Есть ли аномально короткие или длинные тексты?','04_lengths','Просмотреть оригиналы; проверить нормализацию длины и фрагментацию'),
      ('5','Каков временной охват и где пробелы?','05_years','Не выдавать архив за текущий поток и не считать split временным'),
      ('6','Какие метаданные отсутствуют?','06_missing','Различать обязательные поля и допустимые пустые поля оригинального издателя'),
      ('7','Пересекаются ли сюжеты, хеши, издатели и авторство?','07_overlaps','При пересечении сюжетов пересобрать split; отдельно зафиксировать зависимость от источника'),
      ('8','Связаны ли тема и первоначальный издатель?','08_source_topics','Ограничить влияние издательских маркеров; проверить поиск на новых источниках')]
    write_csv('questions.csv',[dict(zip(['number','question','figure','decision'],x)) for x in questions],['number','question','figure','decision'])
    write_csv('quality_checks.csv',checks,['code','check','result','status','decision'])
    overlap_fields=list(overlaps[0])
    write_csv('split_overlaps.csv',overlaps,overlap_fields)
    write_csv('similarity_pairs.csv',sims,list(sims[0]))
    write_csv('exclusions.csv',[],['id','reason','version'])
    stats={'version':'1.1-eda','analysis_date':str(AS_OF),'raw':24,'clean':len(rows),'excluded_this_lab':0,
      'candidates':len(candidates),'by_topic':dict(Counter(r['topic'] for r in rows)),
      'by_split':dict(Counter(r['split'] for r in rows)),'groups':len({r['story_id'] for r in rows}),
      'by_source':{sources[k]:v for k,v in Counter(r['source_id'] for r in rows).items()},
      'length':{'min':min(lengths),'max':max(lengths),'total':sum(lengths),'median':median,'mean':statistics.mean(lengths),'q1':q1,'q3':q3,'upper_fence':upper,'outlier_ids':outliers,'outlier_char_share':sum(len(r['text']) for r in rows if r['id'] in outliers)/sum(lengths)},
      'published_min':str(min(dates)),'published_max':str(max(dates)),'missing_required':missing,'missing_optional':optional,
      'split_missing_topics':absent,'cross_split_pairs':len(cross),'max_cross_split_jaccard':max(x['jaccard_5gram'] for x in cross),'late_revision_count':len(late_revisions),
      'overlaps':overlaps,'checks':checks}
    dump(OUT/'summary.json',stats)
    examples=[]
    notes={
      'N001':('Типичный короткий материал','Заметка о церемонии открытия ЧМ; сопоставляется с обзором N002 той же группы G01. Совпадение события не делает статьи точными копиями.'),
      'N002':('Самый длинный текст','Обзор включает расписание, историю и фаворитов турнира. Этим объясняется его большой объём. Текст оставлен в наборе без сокращений.'),
      'N015':('Самый короткий материал','Формулировка заголовка о допуске на конкурс отражает сведения на момент новости. N016 показывает последующее изменение контекста; не принимать старую новость за актуальную справку.'),
      'N018':('Длинный текст другого жанра','Интервью и комментарии о закрытии NEWSru.com отличаются от короткой заметки N017 той же группы G09. Материал оставлен в наборе; при поиске нужно учитывать его длину и наличие оценочных высказываний.'),
      'N021':('Пограничная тема','Материал о косметическом устройстве отнесён к бьюти, но связан и с технологиями. Прогноз продаж в старом тексте не подтверждает фактический выпуск.'),
      'N022':('Группировка по компании','Покупка «Калины» и повышение цен N023 относятся к бизнесу Unilever, но описывают разные события. Они оставлены в одной выборке. При разметке связь этой пары нужно оценить отдельно.')}
    for r in rows:
        if r['id'] in notes:
            kind,note=notes[r['id']]
            examples.append({'id':r['id'],'kind':kind,'title':r['title'],'chars':len(r['text']),'split':r['split'],'topic':r['topic'],'source':sources[r['source_id']],'revision_url':r['revision_url'],'excerpt':r['text'].split('\n\n')[0], 'review':note})
    dump(OUT/'examples.json',examples)
    allowed = ['title','text']
    card={'version':'1.1-eda','date':str(AS_OF),'project':'Продолжение следует',
      'purpose':'Учебный архив для поиска связанных новостей и подготовки вопросов о продолжении историй',
      'parent_version':'ЛР4 Data Card v1, данные получены 25.11.2026','content_changed':False,
      'counts':{'candidate_review':len(candidates),'raw':24,'clean':len(rows),'stories':14,'topics':6,'publishers':6,'synthetic':0,'ai_rewritten':0},
      'input_sha256':hashlib.sha256((INPUT/'data/news.jsonl').read_bytes()).hexdigest(),
      'split':stats['by_split'],'allowed_search_features':allowed,
      'audit_only_fields':['id','topic','story_id','split','source_id','author_credit','license','rights_status','revision_timestamp','text_chars','sha256','raw_sha256','url','revision_url'],
      'conditional_feature':{'published_at':'Фильтр по дате только при явно заданном протоколе; публикация и редакция различаются'},
      'rights':'Сохранены условия и атрибуция ЛР4; новые юридические выводы не делались. Источники и подтверждения находятся в input_lr4.',
      'quality_checks':'results/quality_checks.csv','exclusions':'results/exclusions.csv','remaining_limitations':[
        'Малый целенаправленно подобранный архив, а не случайная выборка новостного потока',
        '13 из 24 публикаций от NEWSru.com, одна площадка получения, только русский язык',
        'Три темы отсутствуют в validation и три в test; источники и строки авторства пересекаются',
        'Два текста значительно длиннее остальных; жанровая и временная неоднородность',
        'Поздние редакции не восстанавливают состояние архива на дату события',
        'Нет экспертных меток релевантности и потенциала продолжения; показатели модели не измерялись'],
      'next_actions':['Провести пилот разметки на train и уточнить различие темы, компании и конкретного сюжета',
        'Добрать независимые истории недостающих тем и другие издательства, затем версионировать новый split',
        'Для TF-IDF обучать словарь и IDF только на train; исключать саму статью из выдачи',
        'Сравнить нормализацию длины и фрагменты на validation после появления экспертных меток']}
    dump(BASE/'data_card.json',card)
    features=[{'id':r['id'],'title':r['title'],'text':r['text']} for r in rows]
    dump(OUT/'search_features.json',features)
    figure_specs = make_figures(rows,sources,stats,optional)
    dump(OUT/'figures.json',figure_specs)
    manifest={str(p.relative_to(INPUT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(INPUT.rglob('*')) if p.is_file() and '__pycache__' not in str(p)}
    dump(OUT/'input_manifest.json',manifest)
    print(json.dumps({'clean':len(rows),'checks':len(checks),'failures':[c['code'] for c in checks if c['status']=='FAIL'],'figures':len(figure_specs),'outliers':outliers,'cross_pairs':len(cross),'max_jaccard':stats['max_cross_split_jaccard']},ensure_ascii=False))
    if any(c['status']=='FAIL' for c in checks):
        raise SystemExit('Quality invariant failed: see results/quality_checks.csv')

def make_figures(rows,sources,stats,optional):
    from reportlab.graphics.shapes import Drawing, String, Rect, Line
    from reportlab.graphics import renderPDF, renderSVG
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib.colors import HexColor, Color
    import pypdfium2 as pdfium
    import os
    candidates=[Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts/arial.ttf',Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')]
    font=next((p for p in candidates if p.exists()),None)
    if font is None: raise RuntimeError('Install Arial or DejaVu Sans for Russian figure labels')
    pdfmetrics.registerFont(TTFont('EDA',str(font)))
    figdir=OUT/'figures';figdir.mkdir(exist_ok=True)
    blue=HexColor('#346b91'); orange=HexColor('#bd6d42'); specs=[]
    def base(title,sub,height=330):
        d=Drawing(840,height)
        d.add(Rect(0,0,840,height,fillColor=HexColor('#ffffff'),strokeColor=None))
        d.add(String(18,height-24,title,fontName='EDA',fontSize=15,fillColor=HexColor('#182d40')))
        d.add(String(18,height-45,sub,fontName='EDA',fontSize=10,fillColor=HexColor('#4c5d69')))
        return d
    def save(d,name,title,interpretation,data):
        raw=renderPDF.drawToString(d)
        pdf=pdfium.PdfDocument(raw);page=pdf[0];bitmap=page.render(scale=2)
        bitmap.to_pil().save(figdir/(name+'.png'));bitmap.close();page.close();pdf.close()
        renderSVG.drawToFile(d,str(figdir/(name+'.svg')))
        specs.append({'file':name,'title':title,'interpretation':interpretation,'data':data})
    def bars(name,title,labels,values,interpretation,unit='Число статей',highlights=()):
        height=max(330,100+len(labels)*15)
        d=base(title,'Корпус clean: 24 статьи. '+unit+'.',height)
        left,right,bottom,top=175,775,38,height-67
        mx=max(values) or 1
        for i in range(5):
            x=left+(right-left)*i/4
            d.add(Line(x,bottom,x,top,strokeColor=HexColor('#dce3e8'),strokeWidth=.5))
            d.add(String(x,bottom-17,f'{mx*i/4:g}',fontName='EDA',fontSize=9,textAnchor='middle'))
        step=(top-bottom)/len(labels)
        for i,(label,value) in enumerate(zip(labels,values)):
            y=top-(i+1)*step+step*.17
            d.add(String(left-10,y+step*.23,label,fontName='EDA',fontSize=min(11,step*.7),textAnchor='end'))
            w=(right-left)*value/mx
            d.add(Rect(left,y,w,step*.62,fillColor=orange if label in highlights else blue,strokeColor=None))
            d.add(String(left+w+5,y+step*.2,str(value),fontName='EDA',fontSize=min(10,step*.65)))
        save(d,name,title,interpretation,dict(zip(labels,values)))
    def heat(name,title,xlabels,ylabels,matrix,interpretation,sub='Число статей; clean, n = 24'):
        d=base(title,sub)
        left,bottom,width,height=190,50,610,210
        mx=max(max(row) for row in matrix) or 1
        cw,ch=width/len(xlabels),height/len(ylabels)
        for i,label in enumerate(ylabels):
            y=bottom+height-(i+1)*ch
            d.add(String(left-12,y+ch/2-4,label,fontName='EDA',fontSize=10,textAnchor='end'))
            for j,value in enumerate(matrix[i]):
                f=value/mx
                d.add(Rect(left+j*cw,y,cw,ch,fillColor=Color(1-.8*f,1-.58*f,1-.4*f),strokeColor=HexColor('#dce3e8'),strokeWidth=.6))
                d.add(String(left+(j+.5)*cw,y+ch/2-4,str(value),fontName='EDA',fontSize=12,textAnchor='middle',fillColor=HexColor('#ffffff') if f>.65 else HexColor('#182d40')))
        for j,label in enumerate(xlabels):d.add(String(left+(j+.5)*cw,bottom-20,label,fontName='EDA',fontSize=10,textAnchor='middle'))
        save(d,name,title,interpretation,{'columns':xlabels,'rows':ylabels,'matrix':matrix})
    bars('01_topics','Распределение по темам',TOPICS,[stats['by_topic'][t] for t in TOPICS],
      'В каждой теме по 4 статьи: при отборе их количество было выровнено. Поэтому выравнивать темы по числу статей дополнительно не нужно. При этом четыре материала ещё не обеспечивают полного охвата событий внутри темы.')
    labels=list(sources.values())
    bars('02_sources','Первоначальные издатели',labels,[stats['by_source'][s] for s in labels],
      'Из NEWSru.com взяты 13 статей из 24 (54,2%). Все материалы получены через одну площадку — Русские Викиновости. При расширении набора стоит добавить другие источники, чтобы результат поиска меньше зависел от особенностей одной редакции.')
    heat('03_split_topics','Темы внутри train, validation и test',SPLITS,TOPICS,
      [[sum(r['topic']==t and r['split']==s for r in rows) for s in SPLITS] for t in TOPICS],
      'В train находятся 12 статей, в validation и test — по 6. В train есть все темы. В validation отсутствуют технологии, развлечения и медиа, а в test — спорт, политика и бьюти. Чтобы проверить поиск по всем темам, потребуется добавить новые истории. Разделять статьи одного сюжета между выборками нельзя.')
    bars('04_lengths','Длина каждого рабочего текста',[r['id'] for r in rows],[len(r['text']) for r in rows],
      f"Медианная длина — {stats['length']['median']:g} символов. По правилу 1,5 IQR граница для длинных текстов равна {stats['length']['upper_fence']:g} символам. IQR — разность верхнего и нижнего квартилей. Эту границу превышают N002 и N018: обзор и интервью. На них приходится {stats['length']['outlier_char_share']*100:.1f}% всех символов. Оба текста сохранены; влияние длины нужно будет проверить при оценке поиска.",
      unit='Символы Unicode, включая пробелы и переводы строк',highlights=stats['length']['outlier_ids'])
    years=list(range(int(stats['published_min'][:4]),int(stats['published_max'][:4])+1))
    bars('05_years','Публикации по годам',[str(y) for y in years],[sum(r['published_at'].startswith(str(y)) for r in rows) for y in years],
      'Публикации относятся к 2004–2021 годам. В ряде лет статей нет, поэтому по этому набору нельзя судить о частоте событий или изменении новостной повестки. Разделение на train, validation и test выполнено по сюжетам, а не по времени.',highlights=[])
    labels=['Заголовок*','Текст*','Дата*','Источник*','Авторство*','Допуск*','Лицензия*','original_url','original_title']
    values=[stats['missing_required'][k] for k in ['title','text','published_at','source_id','author_credit','rights_status','license']]+[optional['original_url'],optional['original_title']]
    bars('06_missing','Пустые поля метаданных',labels,values,
      f"Обязательные поля заполнены у всех статей. У {optional['original_url']} авторских материалов Викиновостей нет original_url и original_title, поскольку отдельного первоначального издателя у них нет. Эти статьи оставлены в наборе. Обязательные поля отмечены звёздочкой.",unit='Число статей с пустым полем')
    heat('07_overlaps','Общие значения между частями',['train / val','train / test','val / test'],['Сюжет','Хеш текста','Издатель','Строка авторства'],
      [[x[k] for x in stats['overlaps']] for k in ['story_id','sha256','source_id','author_credit']],
      'Сюжетные группы и хеши текстов между выборками не пересекаются. При этом в разных частях встречаются одни и те же издатели и строки авторства. Значит, разделение защищает от повторов сюжетов, но не позволяет проверить поиск на полностью новых редакциях. По строкам авторства нельзя точно установить состав отдельных авторов.',
      sub='Число общих уникальных значений поля; пары частей clean')
    heat('08_source_topics','Связь темы с первоначальным издателем',TOPICS,[sources[s] for s in sources],
      [[sum(r['source_id']==s and r['topic']==t for r in rows) for t in TOPICS] for s in sources],
      'Все 4 статьи на тему бьюти происходят из NEWSru.com. Из-за этого особенности источника могут совпадать с признаками темы. Для поиска подготовлены только заголовки и тексты. При добавлении данных нужно разнообразить источники и проверить влияние упоминаний редакций в самих статьях.')
    return specs

if __name__ == '__main__':
    run()
