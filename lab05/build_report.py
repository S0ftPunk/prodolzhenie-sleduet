"""Build the standalone LR5 Word report from the computed EDA outputs."""
from pathlib import Path
import json
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT

BASE=Path(__file__).resolve().parent
RESULT=BASE/'results'
S=json.loads((RESULT/'summary.json').read_text(encoding='utf-8'))
F=json.loads((RESULT/'figures.json').read_text(encoding='utf-8'))
E=json.loads((RESULT/'examples.json').read_text(encoding='utf-8'))
CARD=json.loads((BASE/'data_card.json').read_text(encoding='utf-8'))
d=Document()
sec=d.sections[0]
sec.page_width=Cm(21);sec.page_height=Cm(29.7)
sec.left_margin=Cm(2.3);sec.right_margin=Cm(2.1);sec.top_margin=Cm(1.8);sec.bottom_margin=Cm(1.8)
for name,size in [('Normal',11),('Title',18),('Subtitle',12),('Heading 1',14),('Heading 2',11.5),('Caption',10),('Footer',9)]:
    st=d.styles[name];st.font.name='Times New Roman';st.font.size=Pt(size);st.font.color.rgb=RGBColor(0,0,0)
    st.paragraph_format.space_after=Pt(5);st.paragraph_format.line_spacing=1.04
    fonts=st._element.get_or_add_rPr().rFonts
    for attr in list(fonts.attrib):
        if 'Theme' in attr or 'theme' in attr:del fonts.attrib[attr]
    for x in ['ascii','hAnsi','eastAsia','cs']:fonts.set(qn('w:'+x),'Times New Roman')
for tag in list(d.styles.element.iter(qn('w:pBdr'))):tag.getparent().remove(tag)
for name in ['Heading 1','Heading 2']:
    d.styles[name].paragraph_format.space_before=Pt(8)
    d.styles[name].paragraph_format.keep_with_next=True

def p(text='',bold=False):
    par=d.add_paragraph();par.add_run(text).bold=bold
    return par

def heading(text,level=1):return d.add_heading(text,level)

def page(text):
    d.add_page_break();heading(text)

def link(par,label,url):
    e=OxmlElement('w:hyperlink');e.set(qn('r:id'),par.part.relate_to(url,RT.HYPERLINK,is_external=True))
    r=OxmlElement('w:r');props=OxmlElement('w:rPr')
    color=OxmlElement('w:color');color.set(qn('w:val'),'000000');props.append(color)
    r.append(props);t=OxmlElement('w:t');t.text=label;r.append(t);e.append(r);par._p.append(e)

def table(headers,rows,widths,size=10):
    t=d.add_table(rows=0,cols=len(headers));t.autofit=False
    for col,w in zip(t.columns,widths):col.width=Cm(w)
    borders=OxmlElement('w:tblBorders')
    for side in ['top','left','bottom','right','insideH','insideV']:
        e=OxmlElement('w:'+side);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'4');e.set(qn('w:color'),'D9D9D9');borders.append(e)
    t._tbl.tblPr.append(borders)
    margin=OxmlElement('w:tblCellMar')
    for side in ['top','left','bottom','right']:
        e=OxmlElement('w:'+side);e.set(qn('w:w'),'70');e.set(qn('w:type'),'dxa');margin.append(e)
    t._tbl.tblPr.append(margin)
    for i,values in enumerate([headers]+list(rows)):
        row=t.add_row();row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
        if i==0:row._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
        for j,(cell,value,w) in enumerate(zip(row.cells,values,widths)):
            cell.width=Cm(w);cell.vertical_alignment=1
            par=cell.paragraphs[0];par.paragraph_format.line_spacing=1
            par.paragraph_format.space_after=Pt(2);par.paragraph_format.space_before=Pt(2)
            run=par.add_run(str(value));run.font.size=Pt(size);run.bold=i==0
            if i==0:
                shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'E8EDF1');cell._tc.get_or_add_tcPr().append(shade)
    d.add_paragraph().paragraph_format.space_after=Pt(0)
    return t

d.add_paragraph('Лабораторная работа 5',style='Title')
d.add_paragraph('Разведочный анализ и проверка качества данных',style='Subtitle')
p('Проект «Продолжение следует»',True)
p('Дата анализа и оформления — 29.11.2026. Исходный корпус получен 25.11.2026.')
heading('1 Цель и исходные данные')
p('Цель работы — изучить состав набора новостей, проверить качество данных и определить, что нужно учесть при разработке поиска связанных публикаций. Для анализа взяты данные из ЛР4: 24 русскоязычные статьи по шести темам. Они относятся к 14 сюжетным группам. Тексты и разделение на обучающую, валидационную и тестовую выборки оставлены прежними.')
p('Материалы получены через Русские Викиновости. Для перепечаток в реестре указан первоначальный издатель; всего таких источников шесть. До очистки и после неё в рабочем наборе по 24 статьи. Ещё на этапе ЛР4 были рассмотрены 34 кандидата: 9 не вошли из-за ограничения объёма, у одного не удалось полностью проверить условия использования.')
heading('2 Вопросы анализа и решения')
questions=[
('1','Равномерны ли темы?','Не вводить частотные веса без дисбаланса; проверить разнообразие историй.'),
('2','Какие издатели преобладают?','Расширить источники и ограничить выводы о переносе на новые редакции.'),
('3','Есть ли все темы в каждой части?','Добрать независимые истории, сохраняя группы целиком.'),
('4','Насколько различается длина?','Просмотреть выбросы; проверить нормализацию и фрагменты при поиске.'),
('5','Каков временной охват?','Не считать архив текущим потоком или временным экспериментом.'),
('6','Какие метаданные пропущены?','Различать обязательные поля и допустимые пустые значения.'),
('7','Есть ли пересечения между частями?','Проверить группы и хеши; отдельно учесть издателей и авторство.'),
('8','Связаны ли тема и издатель?','Исключить служебные поля из признаков; проверить издательские подсказки.')]
table(['№','Вопрос','Как результат повлияет на работу'],questions,[.7,5.6,10.3],10)
p('Графики построены скриптом eda.py по файлу news.jsonl из ЛР4. На рисунках 1–6 и 8 подсчитываются статьи, на рисунке 7 — общие значения полей между выборками. Числа для построения сохранены в results/figures.json.')

page('3 Проверки качества данных')
p('Проверки выполнены скриптом eda.py. В таблице отметка «Пройдено» означает, что ошибок по этому условию не найдено. Отметка «Учесть» обозначает особенность набора, которая может повлиять на дальнейшую работу. По результатам проверки удалять статьи не потребовалось.')
statuses={'PASS':'Пройдено','REVIEW':'Учесть','FAIL':'Ошибка'}
table(['Код','Проверка','Результат','Итог'],[(c['code'],c['check'],c['result'],statuses[c['status']]) for c in S['checks']],[1.05,9.3,4.55,1.7],9.5)
p('В строках с тремя числами порядок сравнений: train/validation, train/test, validation/test. Строка авторства сравнивается после приведения к нижнему регистру, замены «ё» на «е» и нормализации пробелов; она не идентифицирует отдельного человека.')
p(f"Для поиска близких копий сравнены {S['cross_split_pairs']} пар статей из разных выборок. Тексты разбиты на последовательности из пяти слов, затем рассчитан коэффициент Жаккара — доля общих последовательностей среди всех различных. Максимальное значение — {S['max_cross_split_jaccard']:.6f} при пороге проверки 0,65. Этот способ проверяет совпадение формулировок, но не смысловую связь.")
p('Для всех 24 статей заново выполнено извлечение текста из сохранённого HTML по правилам ЛР4. Результат совпал с рабочими файлами JSONL, CSV и TXT. Также пересчитаны длины текстов и контрольные суммы SHA-256. Сведения об условиях использования взяты из реестра ЛР4.')

for pair,title in [(range(0,2),'4 Состав корпуса'),(range(2,4),'5 Разделение и длина текстов'),(range(4,6),'6 Даты публикаций и полнота метаданных'),(range(6,8),'7 Пересечения и зависимость от источника')]:
    page(title)
    for index in pair:
        fig=F[index]
        par=d.add_paragraph();par.paragraph_format.space_after=Pt(2)
        par.add_run().add_picture(str(RESULT/'figures'/(fig['file']+'.png')),width=Cm(16.6))
        caption=d.add_paragraph(f"Рисунок {index+1} {fig['title']}",style='Caption')
        caption.paragraph_format.keep_with_next=True
        p(fig['interpretation'])

page('8 Просмотр типичных и проблемных публикаций')
p('Для проверки выбраны шесть публикаций: обычная короткая заметка, два самых длинных текста, самый короткий текст и два случая с неоднозначной темой или группировкой. В заголовках стоят ссылки на сохранённые редакции. Полные тексты и сведения об авторстве находятся в папке input_lr4/texts.')
news=[json.loads(s) for s in (BASE/'input_lr4/data/news.jsonl').read_text(encoding='utf-8').splitlines()]
byid={r['id']:r for r in news}
for e in E:
    heading(e['id']+' '+e['kind'],2)
    par=p();link(par,e['title'],e['revision_url'])
    p(f"{byid[e['id']]['published_at']}; {e['chars']} символов; {e['split']}; {e['source']}.")
    p(e['review'])
p('Эти примеры показывают различия в длине, жанре и содержании статей. Пока оцениваются сами данные. Для проверки качества поисковой выдачи ещё нужна разметка связанных публикаций.')

page('9 Утечки и дальнейшие решения')
heading('Признаки для поиска',2)
p('Для первого варианта поиска будут использоваться заголовок и текст статьи — поля title и text. Они сохранены в results/search_features.json вместе с id, который нужен только для определения записи. Имена файлов и ID нельзя включать в признаки: номера статей идут по темам и могут дать лишнюю подсказку.')
p('Тема, группа, выборка, источник, авторство, лицензия, ссылки, хеши и длина текста нужны для проверки данных. Принадлежность к одной группе сама по себе не означает, что одна новость продолжает другую. Если в поиске будет учитываться время, нужно использовать дату публикации published_at и отдельно учитывать дату сохранённой редакции revision_timestamp.')
heading('Обнаруженные риски',2)
table(['Риск','Свидетельство','Решение'],[
('Связь источника с темой','13/24 статей — NEWSru.com; все статьи бьюти взяты из этого источника.','Не включать источник в признаки. Добавить материалы других редакций; проверить влияние упоминаний источников в самом тексте.'),
('Неполный состав выборок','В validation и test отсутствуют по три темы.','Добавить независимые истории недостающих тем. После изменения набора заново выполнить разделение и проверки.'),
('Различие длины и жанра','N002 и N018 дают 38,7% символов.','Сохранить оригиналы; после разметки сравнить TF-IDF с нормализацией длины и поиск по фрагментам.'),
('Широкая группа по компании','G13 объединяет новости компании Unilever за разные годы.','Оставить группу в одной выборке. При разметке отдельно проверить, связаны ли конкретные события.'),
('Риск временной утечки','Все 24 сохранённые редакции позднее дня публикации.','Для архивного поиска сохранить эти версии. Для прогноза на прошлую дату потребуются редакции, доступные в тот день.')],[3.2,5.1,8.3],10)
heading('План следующего этапа',2)
p('1. Проверить инструкцию разметки на нескольких парах из train. Уточнить, как отличать развитие события от общей темы или совпадения компании. Отдельно отмечать потенциал продолжения и спорные случаи.')
p('2. Расширить корпус независимыми историями недостающих тем и другими издателями. Сохранять версии, атрибуцию и журнал отбора; не добавлять вымышленные новости.')
p('3. При проверке TF-IDF рассчитывать словарь и IDF только по train, настройки выбирать по validation, итоговую оценку проводить на test. Исключать исходную статью из собственной выдачи. Если состав данных изменится, результаты нужно будет пересчитать.')

page('10 Обновлённый паспорт данных и воспроизводимость')
p('По результатам анализа паспорт данных обновлён до версии 1.1-eda от 29.11.2026. Состав набора остался прежним. В паспорт добавлены результаты проверок и ограничения. Отдельная копия сохранена в data_card.json.')
table(['Поле','Содержание'],[
('Проект и назначение','«Продолжение следует»: учебный архив для поиска связанных новостей и подготовки вопросов о развитии историй.'),
('Состав','24 оригинальные статьи; 6 тем; 6 первоначальных издателей; 14 сюжетных групп; только русский язык.'),
('Версия и очистка','1.1-eda; raw 24 → clean 24; новых исключений 0. Предварительный просмотр — 34 кандидата. Тексты не переписывались.'),
('Разделение','Train 12, validation 6, test 6. Сюжетные группы и хеши не пересекаются; издатели и строки авторства пересекаются.'),
('Объём текстов',f"{S['length']['total']} символа; от {S['length']['min']} до {S['length']['max']}; медиана {S['length']['median']:g}. Использованы опубликованные тексты без пересказа."),
('Период публикаций',S['published_min']+' — '+S['published_max']+'. Все сохранённые редакции позднее дня публикации.'),
('Происхождение и условия','Использован набор ЛР4. Сохранены версии публикаций, история, сведения об авторстве и лицензиях. Фото и видео в набор не входят.'),
('Ограничения','Небольшой архив с временными пробелами; одна площадка получения; преобладание NEWSru.com; неполный охват тем в выборках; разные длина и жанр текстов; нет экспертных меток.'),
('Файлы проверок','17 проверок в results/quality_checks.csv; журнал исключений results/exclusions.csv. При добавлении статей проверки нужно повторить.'),
('Следующий этап','Пробная разметка, добавление независимых сюжетов и других источников, затем оценка поиска.')],[4.1,12.5],10)
heading('Повторный запуск',2)
p('Из папки комплекта выполнить: python eda.py. Зависимости для графиков устанавливаются командой python -m pip install -r requirements.txt. Скрипт работает без сети и перезаписывает только результаты EDA и data_card.json. Входной снимок ЛР4 не изменяется.')
p('Для повторной сборки отчёта после анализа: python build_report.py. Графики сохранены в SVG и PNG, числовые данные — в results/figures.json; проверки и вопросы — в CSV. Контрольные суммы входных файлов находятся в results/input_manifest.json.')
heading('11 Вывод')
p('В ходе работы проанализированы 24 статьи из ЛР4. Пропусков обязательных полей, точных дубликатов и пересечений сюжетных групп между выборками не найдено. Все статьи оставлены в наборе. Основные ограничения — преобладание одного источника, отсутствие части тем в validation и test, большая разница в длине текстов и поздние редакции публикаций. Перед оценкой поиска нужно проверить инструкцию разметки и дополнить набор независимыми историями.')

footer=sec.footer.paragraphs[0];footer.alignment=1
field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field)
d.core_properties.title='Лабораторная работа 5 Продолжение следует'
d.core_properties.author=''
d.core_properties.comments=''
d.save(BASE/'ЛР5_для_сдачи_редакция.docx')
print('Report created with 8 figures, 17 checks, 6 reviewed examples and Data Card 1.1-eda')
