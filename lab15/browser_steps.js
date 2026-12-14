// Шаги для локальной технической проверки. Ответы сервера и исходные карточки не изменяются.
(async () => {
  const traces=[];
  const id = name => document.getElementById(name);
  async function ready() {
    for(let i=0;i<200;i++){
      if(!id("go").disabled && id("search").getAttribute("aria-busy")==="false")return;
      await new Promise(resolve=>setTimeout(resolve,35));
    }
    throw Error("Нет ответа от страницы");
  }
  async function snap(step) {
    await ready();
    traces.push({
      step,
      source:id("article").value,
      later_only:id("later").checked,
      heading:id("heading").innerText,
      items:[...document.querySelectorAll("article")].map(x=>({
        label:x.querySelector("small").innerText,title:x.querySelector("h3").innerText,
        tag:x.querySelector(".tag").innerText
      })),
      shortlist:id("shortlist").innerText,
      notice:id("notice").innerText,
      warning:id("warn").innerText
    });
  }
  async function search(q,step){
    id("article").value=q;
    id("article").dispatchEvent(new Event("change"));
    id("go").click();
    await snap(step);
  }
  function selectN004(){
    const row=[...document.querySelectorAll("article")].find(x=>x.querySelector("small").innerText.includes("N004"));
    row.querySelector("button").click();
  }
  try{
    await ready();
    if(SCENARIO==="flow"){
      await snap("T1.start");
      selectN004();
      await snap("T1.saved");
      id("go").click();
      await snap("T1.repeat");
      await search("N008","T2.start");
      id("later").click();
      id("go").click();
      await snap("T2.context");
      await search("N021","T3.continue");
    } else if(SCENARIO==="fresh"){
      await search("N021","T3.fresh");
    } else if(SCENARIO==="fallback"){
      await snap("T4.A");
      selectN004();
      await snap("T4.saved");
    } else await snap("T4.B");
  }catch(e){traces.push({error:String(e)})}
  const out=document.createElement("script");out.type="application/json";out.id="walk-report";
  out.textContent=JSON.stringify(traces);document.body.appendChild(out);
})();
