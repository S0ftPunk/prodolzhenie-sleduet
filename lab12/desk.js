"use strict";
const $ = id => document.getElementById(id);
let articles, rules, review = false, generation = 0;
const statusText = {pending_review:"На проверке", accepted:"Принято для новой версии",
  declined:"Правка отклонена", cleared:"Замечание снято", excluded:"Пара исключена"};
const errors = {review_pending:"Пара уже на проверке.", not_pending:"Решение уже принято.",
  pair_excluded:"Пара исключена.", candidate_unavailable:"Кандидат недоступен.",
  indexes_unavailable:"Оба поиска недоступны.", journal_unavailable:"Журнал недоступен. Действие не сохранено."};
const elem = (name, text="", cls="") => {
  const x = document.createElement(name); x.textContent = text; x.className = cls; return x;
};
function link(url, label) {
  const a = elem("a",label); a.href=url; a.target="_blank"; a.rel="noreferrer noopener"; return a;
}
function credit(row) {
  const box=elem("div"), line=elem("p",row.published_at+" · "+row.author_credit+" · ");
  line.append(link(row.revision_url,"Источник"));
  const d=elem("details"); d.append(elem("summary","Авторство и условия использования"),
    elem("p",row.license+" · "+row.rights_status),link(row.history_url,"История правок"));
  row.license_urls.forEach((url,i)=>d.append(" · ",link(url,"Лицензия "+(i+1))));
  d.append(elem("p",row.processing_note)); box.append(line,d); return box;
}
async function request(path,data) {
  const res=await fetch(path,data ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)} : {});
  const obj=await res.json();
  if(!res.ok) throw new Error(errors[obj.error] || "Запрос отклонён. Проверьте источник и обновите список.");
  return obj;
}
function showError(e) { $("notice").textContent=e.message; }
function button(text, fn, cls="") {
  const b=elem("button",text,cls);
  b.onclick=async()=>{b.disabled=true; try{await fn();}catch(e){showError(e);}finally{b.disabled=false;}};return b;
}
function choose(labels,title) {
  const s=elem("select"); s.setAttribute("aria-label",title);
  for(const [key,value] of Object.entries(labels)) s.add(new Option(value,key));
  return s;
}
function label(ev) {
  if(!ev) return "Решение не принято";
  if(ev.action==="select") return "В отборе";
  if(ev.action==="reject") return "Отклонено редактором";
  return statusText[ev.status]+(ev.proposed_relation?" · "+rules.relations[ev.proposed_relation]:"");
}
async function act(route,body) {
  const event=await request(route,body);
  await refresh();
  $("notice").textContent="Запись № "+event.id+" · "+label(event)+". Модель и архив не изменены.";
}
function card(item,source) {
  const row=elem("article"), top=elem("div","","line"), ev=item.decision;
  top.append(elem("span",item.rank+" / "+item.id+"   ·   Сходство "+item.score.toFixed(4).replace(".",",")),
    elem("span",label(ev),"dec"));
  row.append(top,elem("h3",item.title),credit(item));
  const k=item.knowledge;
  const topic=k.topics.length?"Общая тема по заголовкам — "+k.topics.join(", ")+".":"Общая тема по словарю не подтверждена.";
  const day={earlier:"Опубликовано раньше исходной статьи.",later:"Опубликовано позже исходной статьи.",same_day:"Обе статьи вышли в один день."};
  row.append(elem("p",topic+" "+day[k.chronology],"knowledge"));
  if(ev?.reason) row.append(elem("p",rules.escalation[ev.reason]||rules.review_reasons[ev.reason]));
  if(ev?.status==="pending_review" || ev?.status==="excluded" ||
     (ev?.status==="accepted" && ev.proposed_relation==="unrelated")) return row;
  const submit=(action,extra={})=>act("/feedback",{article_id:source,candidate_id:item.id,actor:"editor_demo",action,...extra});
  const actions=elem("div","","actions");
  actions.append(button("В отбор",()=>submit("select"),"primary"),button("Отклонить",()=>submit("reject"),"danger"));
  const correct=elem("details"), controls=elem("div","","actions");
  const rel=choose(rules.relations,"Предлагаемый тип связи"), reason=choose(rules.escalation,"Причина проверки");
  controls.append(rel,button("Предложить правку",()=>submit("correct",{proposed_relation:rel.value})),
    reason,button("Передать на проверку",()=>submit("escalate",{reason:reason.value})));
  correct.append(elem("summary","Предложить тип связи или сообщить о сомнении"),controls);
  row.append(actions,correct);return row;
}
function pending(ev) {
  const box=elem("article");
  box.append(elem("small","ЗАЯВКА № "+ev.id+"   /   "+ev.mode),
    elem("h3",ev.proposed_relation?"Предложение · "+rules.relations[ev.proposed_relation]:rules.escalation[ev.reason]));
  for(const id of [ev.article_id,ev.candidate_id]){
    const record=articles.find(a=>a.id===id);
    if(!record){box.append(elem("p","Статья недоступна. Решение приостановлено."));return box;}
    box.append(elem("p",id+" · "+record.title),credit(record));
  }
  const opts=ev.action==="correct"?[["accept","source_confirms"],["decline","source_conflicts"],["decline","not_enough_evidence"]]:
    [["clear","verified"],["exclude","exclude"],["exclude","not_enough_evidence"]];
  const names={accept:"Принять",decline:"Отклонить",clear:"Снять замечание",exclude:"Исключить"};
  const controls=elem("div","","actions");
  for(const [action,reason] of opts) controls.append(button(names[action]+" · "+rules.review_reasons[reason],
    ()=>act("/review",{actor:"reviewer_demo",event_id:ev.id,action,reason})));
  box.append(controls);return box;
}
async function refresh(){
  const rev=++generation;
  $("list").replaceChildren();$("notice").textContent="";$("mode").textContent="";
  $("query").hidden=review;$("editor").classList.toggle("active",!review);$("reviewer").classList.toggle("active",review);
  if(review){
    $("heading").textContent="Очередь проверки";$("caption").textContent="Откройте обе публикации и зафиксируйте основание решения.";
    const q=await request("/queue",{actor:"reviewer_demo"});if(rev!==generation)return;
    $("list").append(...q.pending.map(pending));
    if(!q.pending.length)$("list").append(elem("p","Нет открытых заявок."));return;
  }
  $("heading").textContent="Кандидаты для проверки";$("short").textContent="";$("credit").replaceChildren();
  $("caption").textContent="Сходство и общая тема не доказывают продолжение события. Сверьте даты и источники.";
  const r=await request("/search",{article_id:$("source").value});if(rev!==generation)return;
  $("credit").replaceChildren(credit(r.source));
  $("short").textContent="В отборе для "+r.article_id+" · "+(r.shortlist.join(", ")||"пока нет материалов");
  $("mode").textContent=(r.mode==="minilm"?"MiniLM":"TF-IDF")+" · "+r.items.length;
  if(r.mode==="tfidf")$("list").append(elem("p","Резервный поиск может пропустить контекст.","warn"));
  if(!r.items.length)$("list").append(elem("p","Совпадений нет. Проверьте архив вручную."));
  $("list").append(...r.items.map(i=>card(i,r.article_id)));
}
async function init(){
  const data=await request("/catalog");articles=data.articles;rules=data.rules;
  for(const a of articles)$("source").add(new Option(a.id+" · "+a.title,a.id));
  review=new URLSearchParams(location.search).get("view")==="review";
  $("source").onchange=()=>refresh().catch(showError);
  $("editor").onclick=()=>{review=false;refresh().catch(showError);};
  $("reviewer").onclick=()=>{review=true;refresh().catch(showError);};
  await refresh();
}
init().catch(showError);
