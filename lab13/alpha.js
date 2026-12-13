"use strict";
const $=id=>document.getElementById(id);
function el(tag,text="",cls=""){
  const item=document.createElement(tag);item.textContent=text;item.className=cls;return item;
}
function link(text,url){
  const a=el("a",text);a.href=url;a.target="_blank";a.rel="noopener noreferrer";return a;
}
const messages={
  empty_article_id:"Выберите исходную статью и повторите поиск.",
  indexes_unavailable:"Оба поиска недоступны. Повторите позже или проверьте архив вручную.",
  journal_unavailable:"Журнал недоступен. Проверьте состояние отбора после восстановления.",
  review_pending:"Статья уже на проверке. Обновите результаты.",
  pair_excluded:"Пара исключена из отбора. Обновите результаты."
};
async function api(path,body){
  const response=await fetch(path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});
  const data=await response.json();
  if(!response.ok)throw new Error("HTTP "+response.status+" · "+(messages[data.error]||"Запрос отклонён. Повторите поиск."));
  return data;
}
function notice(text,error=false){
  $("notice").textContent=text;$("notice").className=error?"error":"";
}
function busy(value){
  document.querySelectorAll("button,select,input").forEach(x=>x.disabled=value);
  $("search").setAttribute("aria-busy",String(value));
}
function reset(){
  for(const name of ["source","warn","shortlist","list","notice"])$(name).replaceChildren();
  $("heading").textContent="Поиск по архиву";
}
function credit(item){
  const box=el("details");
  box.append(el("summary","Авторство и условия использования"),
    el("div",item.author_credit+" · "+item.license+" · "+item.rights_status),
    link("История правок",item.history_url));
  item.license_urls.forEach((url,i)=>box.append(" · ",link("Лицензия "+(i+1),url)));
  box.append(el("p",item.processing_note));return box;
}
function card(item){
  const row=el("article"), content=el("div"), tools=el("div","","tools"), k=item.knowledge;
  const time={earlier:"Раньше",later:"Позже",same_day:"В тот же день"}[k.chronology];
  const topic=k.topics.length?k.topics.join(", "):"Общая тема по словарю не подтверждена";
  content.append(el("small",item.id+"   /   "+item.published_at+"   /   "+time),
    el("h3",item.title),el("span",topic,"tag"),"  ",link("Источник",item.revision_url),credit(item));
  tools.append(el("span","Сходство "+item.score.toFixed(4).replace(".",","),"meta"),
    el("span","Место до фильтра · "+item.rank,"meta"));
  const ev=item.decision;
  if(ev?.status==="pending_review")tools.append(el("strong","На проверке"));
  else if(ev?.status==="excluded"||(ev?.status==="accepted"&&ev.proposed_relation==="unrelated"))
    tools.append(el("strong","Пара исключена"));
  else{
    const b=el("button",item.selected?"Убрать из отбора":"В отбор",item.selected?"ghost":"");
    b.onclick=()=>load({candidate_id:item.id,action:item.selected?"reject":"select"});
    tools.append(b);
  }
  row.append(content,tools);return row;
}
async function load(change){
  const article_id=$("article").value, later_only=$("later").checked;
  reset();busy(true);notice(change?"Сохраняем решение…":"Ищем публикации…");
  let ack="";
  try{
    if(change){
      const ev=await api("/feedback",{actor:"editor_demo",article_id,...change});
      ack="Запись № "+ev.id+" · "+ev.candidate_id+(ev.selected?" добавлена в отбор.":" удалена из отбора.");
    }
    const r=await api("/search",{article_id,later_only});
    $("source").append(r.source.published_at+" · ",link("Исходная публикация",r.source.revision_url),credit(r.source));
    $("heading").textContent=(r.fallback?"TF-IDF":"MiniLM")+" · Найдено "+r.items.length+" из "+r.before_filter;
    $("shortlist").textContent="В отборе для "+article_id+" · "+(r.shortlist.join(", ")||"пока пусто");
    if(r.fallback)$("warn").textContent="MiniLM недоступна. Работает резервный поиск TF-IDF. Порядок и состав выдачи могут измениться.";
    $("list").append(...r.items.map(card));
    notice([ack,!r.items.length?(later_only&&r.before_filter?"Более поздних совпадений нет. Снимите фильтр по дате и повторите поиск.":"Совпадений нет. Проверьте архив вручную."):""].filter(Boolean).join(" "));
  }catch(err){
    notice((ack?ack+" ":"")+(err instanceof TypeError?"Связь с сервером потеряна. После восстановления проверьте отбор.":err.message),true);
  }finally{busy(false);}
}
$("search").onsubmit=e=>{e.preventDefault();load();};
$("article").onchange=$("later").onchange=reset;
async function init(){
  try{
    notice("Загружаем каталог…");
    const catalog=await api("/catalog");
    for(const a of catalog.articles)$("article").add(new Option(a.id+" · "+a.title,a.id));
    if(catalog.articles.length)$("article").selectedIndex=1;
    await load();
  }catch{notice("Не удалось загрузить каталог. Проверьте сервер и обновите страницу.",true);}
}
init();
