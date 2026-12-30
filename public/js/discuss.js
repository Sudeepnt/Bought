/* Bought. Daily — discussion threads on every story, plus today's open thread for the whole issue.
   Reddit-style: nested replies, up/down votes, Best/Top/New, collapse, reply, edit, delete, report.
   Public comments are stored on Bought. The browser keeps the reader key and preferred display name. */

const CMX={
 name:store.get("bought-cm-name",""),
 legacy:{}, threads:{}, counts:{}, errors:{}, ui:{},
 pending:0, revision:0, poll:null
};
const cmRandom=length=>Array.from(crypto.getRandomValues(new Uint8Array(length)),b=>b.toString(16).padStart(2,"0")).join("");
let cmReaderKey="";
function discussionReaderKey(create=false){
 cmReaderKey=store.get("bought-discussion-key",cmReaderKey);
 if(/^[a-f0-9]{64}$/.test(cmReaderKey))return cmReaderKey;
 if(!create)return "";
 cmReaderKey=cmRandom(32);store.set("bought-discussion-key",cmReaderKey);
 return cmReaderKey;
}
const cmThread=tid=>String(tid)==="issue"?"issue":S[+tid]?.uid;
async function cmRequest(date, thread, fields){
 const query=new URLSearchParams({issue:date});
 if(thread)query.set("thread",thread);
 const headers={};
 if(fields)headers["Content-Type"]="application/json";
 const reader=discussionReaderKey(!!fields);
 if(reader)headers.Authorization="Bearer "+reader;
 const response=await fetch("/api/discussion?"+query,{cache:"no-store",headers,
  method:fields?"POST":"GET",body:fields?JSON.stringify(fields):undefined,signal:AbortSignal.timeout?.(12000)});
 const result=await response.json();
 if(!response.ok)throw new Error(result.error||"Discussion is temporarily unavailable.");
 return result;
}
/* the name used when the reader leaves theirs blank: "Reader" and four characters, no space, the same in this browser every time.
   The older long form ("Reader 43DD12AB") keeps its first four characters, so a returning reader stays recognisable. */
const cmShort=n=>typeof n==="string"?n.replace(/^Reader ([A-Z0-9]{4})[A-Z0-9]{4}$/,"Reader$1"):n;
const cmReaderName=(()=>{
 const saved=store.get("bought-cm-reader-id","");
 let id=cmShort(saved);
 if(typeof id!=="string"||!/^Reader[A-Z0-9]{4}$/.test(id)){
  let random;
  try{random=Array.from(crypto.getRandomValues(new Uint8Array(2)),b=>b.toString(16).padStart(2,"0")).join("").toUpperCase()}
  catch{random=Math.random().toString(36).slice(2,6).padEnd(4,"0").toUpperCase()}
  id="Reader"+random;
 }
 if(id!==saved)store.set("bought-cm-reader-id",id);
 return id;
})();
const cmRemember=v=>{v=String(v||"").trim().slice(0,24);if(v!==CMX.name){CMX.name=v;store.set("bought-cm-name",v)}};
const cmAge=m=>m<1?"now":m<60?Math.round(m)+"m":m<1440?Math.floor(m/60)+"h":Math.floor(m/1440)+"d";

function cmAll(tid){
 return (CMX.threads[cmThread(tid)]||[]).map(c=>({...c,me:!!c.mine,age:Math.max(0,(Date.now()-c.created)/60000)}));
}
function cmCount(tid){return CMX.counts[cmThread(tid)]||0}
function cmScore(c){return c.score}
function cmLegacy(tid){
 return (CMX.legacy[tid]||[]).filter(c=>typeof c.id==="string"&&typeof c.body==="string"&&!c.author&&c.u==null&&!c.deleted&&!c.published);
}
function cmLegacyHTML(tid){
 return cmLegacy(tid).map(c=>`<div class="thr-note"><p>Saved on this browser</p><p>${esc(c.body)}</p>
  <button type="button" class="chip-btn" data-cpublish="${esc(c.id)}">Publish saved comment</button></div>`).join("");
}
function cmSort(list,sort){
 const best=c=>(c.me&&c.age<30?1e9:0)+(c.pin?2e9:0)+cmScore(c)/Math.pow(c.age/60+2,.35);
 const f=sort==="new"?(a,b)=>(b.pin-a.pin)||a.age-b.age:sort==="top"?(a,b)=>(b.pin-a.pin)||cmScore(b)-cmScore(a):(a,b)=>best(b)-best(a);
 return list.slice().sort(f);
}
const cmUI=tid=>CMX.ui[tid]||(CMX.ui[tid]={sort:"best",shown:5,collapsed:new Set()});

/* ---------- markup ---------- */
function cmWho(c,tid){
 return {n:cmShort(c.name),h:"var(--ink)"};
}
function cmHTML(c,kidsOf,tid,depth){
 const ui=cmUI(tid), w=cmWho(c,tid), kids=cmSort(kidsOf[c.id]||[],"best"), col=ui.collapsed.has(c.id), v=c.vote, rep=c.reported;
 const desc=n=>(kidsOf[n.id]||[]).reduce((a,k)=>a+1+desc(k),0), nk=desc(c);
 const badge=c.desk||c.me?`<span class="cm-badge${c.me?" me":""}">${c.desk?"Editor":"You"}</span>`:"";
 const body=c.deleted?`<p class="cm-gone">Comment deleted.</p>`:rep?`<p class="cm-gone">You reported this comment. <button type="button" class="linkbtn" data-cunreport="${c.id}">Undo</button></p>`:`<p>${esc(c.b||c.body)}</p>${c.edited?'<small class="cm-ed">edited</small>':""}`;
 return `<li class="cm${col?" collapsed":""}${c.me?" mine":""}${c.desk?" staff":""}${c.pin?" pinned":""}" id="cm-${c.id}" data-cid="${c.id}" style="--uc:${w.h}">
  <button type="button" class="cm-rail" data-ccollapse="${c.id}" aria-label="${col?"Expand":"Collapse"} thread"></button>
  <div class="cm-main">
   <div class="cm-h"><span class="cm-av" aria-hidden="true">${esc(w.n[0].toUpperCase())}</span><b class="cm-n">${esc(w.n)}</b>${badge}<span class="cm-t">${c.pin?"Pinned · ":""}${cmAge(c.age)}</span>${col?`<button type="button" class="cm-more" data-ccollapse="${c.id}">${cmScore(c)} points${nk?` · ${nk} ${nk===1?"reply":"replies"}`:""} · show</button>`:""}</div>
   <div class="cm-b">${body}</div>
   ${c.deleted?"":`<div class="cm-a">
    <span class="cm-v${v>0?" up":v<0?" down":""}"><button type="button" data-cvote="${c.id}:1" aria-label="Upvote" aria-pressed="${v>0}">${ICON_UP}</button><b>${num(cmScore(c))}</b><button type="button" data-cvote="${c.id}:-1" aria-label="Downvote" aria-pressed="${v<0}">${ICON_DOWN}</button></span>
    ${depth<3?`<button type="button" data-creply="${c.id}">Reply</button>`:""}
    <button type="button" data-cshare="${c.id}">Share</button>
    ${c.me?`<button type="button" data-cedit="${c.id}">Edit</button><button type="button" data-cdel="${c.id}">Delete</button>`:rep?"":`<button type="button" data-creport="${c.id}">Report</button>`}
   </div>`}
   <div class="cm-slot"></div>
   ${kids.length?`<ol class="cm-kids">${kids.map(k=>cmHTML(k,kidsOf,tid,depth+1)).join("")}</ol>`:""}
  </div></li>`;
}
const ICON_UP=`<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 3.5 13 9H9.8v3.5H6.2V9H3z"/></svg>`;
const ICON_DOWN=`<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 12.5 3 7h3.2V3.5h3.6V7H13z"/></svg>`;
const ICON_CM=`<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 3.5h10a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1H7.5L4.5 14v-2.5H3a1 1 0 0 1-1-1v-6a1 1 0 0 1 1-1z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>`;

function composerHTML(tid,parent,val=""){
 return `<form class="cm-form${parent?" reply":""}" data-ctid="${tid}" data-cparent="${parent||""}" novalidate>
  <label class="cm-name"><span>Name shown with your comment (optional)</span><input name="displayName" maxlength="24" autocomplete="nickname" value="${esc(CMX.name)}" placeholder="${esc(cmReaderName)}"><small>Leave blank to use ${esc(cmReaderName)}. Your choice is saved in this browser.</small></label>
  <label class="vh" for="cmt-${tid}-${parent||"top"}">${parent?"Your reply":"Your comment"}</label>
  <textarea id="cmt-${tid}-${parent||"top"}" name="body" rows="${parent?2:3}" maxlength="1000" placeholder="${parent?"Write a reply":"Add to the discussion"}">${esc(val)}</textarea>
  <div class="cm-ff"><small class="cm-err" role="alert"></small><small class="cm-rule">Be kind. Argue with ideas, not people.</small>${parent?`<button type="button" class="chip-btn" data-ccancel>Cancel</button>`:""}<button type="submit" class="btn sm">${parent?"Reply":"Comment"}</button></div>
 </form>`;
}
function discussHTML(tid,{title}={}){
 const ui=cmUI(tid), all=cmAll(tid), kidsOf={};
 all.forEach(c=>{if(c.parent){(kidsOf[c.parent]=kidsOf[c.parent]||[]).push(c)}});
 const tops=cmSort(all.filter(c=>!c.parent&&(!c.deleted||kidsOf[c.id]?.length)),ui.sort), shown=tops.slice(0,ui.shown), left=tops.length-shown.length, n=cmCount(tid);
 return `<section class="thr" data-thread="${tid}" id="thr-${tid}" aria-label="Discussion">
  <header class="thr-h"><h3>${title||"Discussion"}</h3><span class="thr-n">${n} ${n===1?"comment":"comments"}</span>
   <div class="thr-sort" role="group" aria-label="Sort comments">${[["best","Best"],["top","Top"],["new","New"]].map(([k,l])=>`<button type="button" data-csort="${tid}:${k}" aria-pressed="${ui.sort===k}">${l}</button>`).join("")}</div></header>
  <p class="thr-note">Comments and display names are public.</p>
  <p class="thr-note" data-discussion-status role="status" ${CMX.errors[tid]?"":"hidden"}>${CMX.errors[tid]?"Discussion is temporarily unavailable.":""}</p>
  <div data-saved-comments>${cmLegacyHTML(tid)}</div>
  ${composerHTML(tid,null)}
  <ol class="cm-list">${shown.map(c=>cmHTML(c,kidsOf,tid,0)).join("")}</ol>
  ${left>0?`<button type="button" class="thr-more" data-cmore="${tid}">Show ${Math.min(5,left)} more of ${left} threads</button>`:""}
 </section>`;
}

/* ---------- actions ---------- */
const Discuss={
 reset(date){
  CMX.legacy=store.get("bought-cm-"+date,{})||{};
  CMX.threads={};CMX.counts={};CMX.errors={};CMX.ui={};CMX.revision++;
 },
 refresh(tid, background=false){
  if(tid!==undefined){
   const el=$("thr-"+tid);
   if(el){
    const count=cmCount(tid);
    el.querySelector(".thr-n").textContent=count+(count===1?" comment":" comments");
    const status=el.querySelector("[data-discussion-status]");
    status.hidden=!CMX.errors[tid];
    status.textContent=CMX.errors[tid]?"Discussion is temporarily unavailable.":"";
    if(!background||!el.querySelector(".cm-form.edit,.cm-form.reply")){
     const html=document.createElement("template");html.innerHTML=discussHTML(tid);
     for(const selector of [".cm-list",".thr-more","[data-saved-comments]"]){
      const old=el.querySelector(selector), fresh=html.content.querySelector(selector);
      if(old&&fresh)old.replaceWith(fresh);
      else if(old)old.remove();
      else if(fresh)el.append(fresh);
     }
     el.querySelectorAll("[data-csort]").forEach(b=>{b.setAttribute("aria-pressed",String(b.dataset.csort.endsWith(":"+cmUI(tid).sort)))});
    }
   }
  }
  $$("[data-ccount]").forEach(b=>{b.querySelector("b").textContent=cmCount(b.dataset.ccount)});
  Talk.render();Paper.progress();
 },
 async load(tid){
  const date=ISSUE_DAY, thread=cmThread(tid), revision=CMX.revision;
  if(!thread||CMX.pending)return;
  try{
   const data=await cmRequest(date,thread);
   if(date!==ISSUE_DAY||revision!==CMX.revision||CMX.pending)return;
   const changed=JSON.stringify(CMX.threads[thread])!==JSON.stringify(data.comments);
   const countsChanged=JSON.stringify(CMX.counts)!==JSON.stringify(data.counts);
   const failed=!!CMX.errors[tid];
   CMX.threads[thread]=data.comments;CMX.counts=data.counts;delete CMX.errors[tid];
   if(changed||countsChanged||failed)Discuss.refresh(tid,true);
  }catch{
   if(date===ISSUE_DAY&&revision===CMX.revision){
    CMX.errors[tid]=true;const el=$("thr-"+tid)?.querySelector("[data-discussion-status]");
    if(el){el.textContent="Discussion is temporarily unavailable.";el.hidden=false;}
   }
  }
 },
 watch(){
  const check=()=>{if(VIEW==="paper"&&!document.hidden)Discuss.load(READER_ID??"issue")};
  clearInterval(CMX.poll);CMX.poll=setInterval(check,30000);
  window.addEventListener("focus",check);
  document.addEventListener("visibilitychange",check);
 },
 async mutate(tid,fields){
  const date=ISSUE_DAY,thread=cmThread(tid);
  if(!thread||CMX.pending)throw new Error("Please wait for the previous action to finish.");
  CMX.pending++;CMX.revision++;
  try{
   const data=await cmRequest(date,thread,fields);
   if(date!==ISSUE_DAY)return null;
   CMX.threads[thread]=data.comments;CMX.counts=data.counts;delete CMX.errors[tid];
   return data;
  }finally{CMX.pending--}
 },
 scrollTo(tid,cid){
  const el=cid?$("cm-"+cid):$("thr-"+tid);if(!el)return;
  const box=el.closest("#rdbody");
  if(box){box.scrollTo({top:el.offsetTop-box.offsetTop-12,behavior:reduce?"auto":"smooth"})}else{const r=el.getBoundingClientRect();scrollTo({top:scrollY+r.top-110,behavior:reduce?"auto":"smooth"})}
  if(cid){el.classList.add("flash");setTimeout(()=>el.classList.remove("flash"),2000)}
 },
 async submit(form){
  const tid=form.dataset.ctid, edit=form.dataset.ceditForm, body=form.elements.namedItem("body").value.trim();
  const err=form.querySelector(".cm-err"), button=form.querySelector('[type="submit"]');
  const bad=message=>{err.textContent=message;form.classList.add("err")};
  if(body.length<2)return bad("Write a few words first.");
  const chosen=form.elements.namedItem("displayName")?.value.trim()||"";
  if(!edit)cmRemember(chosen);
  button.disabled=true;
  try{
   const requestId=form.dataset.requestId||(form.dataset.requestId=cmRandom(16));
   const result=await Discuss.mutate(tid,edit?{action:"edit",id:edit,body}:{
    action:"post",requestId,parent:form.dataset.cparent||null,name:chosen||cmReaderName,body});
   if(!result)return;
   if(!edit)form.elements.namedItem("body").value="";
   delete form.dataset.requestId;
   if(form.dataset.cparent)cmUI(tid).collapsed.delete(form.dataset.cparent);
   Discuss.refresh(tid);
   requestAnimationFrame(()=>Discuss.scrollTo(tid,result.id));
  }catch(e){bad(e.message||"The comment could not be saved. Please try again.")}
  finally{button.disabled=false}
 },
 async publishSaved(tid,button){
  const c=cmLegacy(tid).find(row=>row.id===button.dataset.cpublish);
  if(!c)return;
  const parent=(CMX.legacy[tid]||[]).find(row=>row.id===c.parent);
  if(parent&&!parent.deleted&&!parent.published){toast("Publish the saved parent comment first.");return}
  button.disabled=true;
  try{
   const result=await Discuss.mutate(tid,{action:"post",requestId:c.id,parent:parent?.published||null,
    body:c.body,name:cmShort(c.n)||cmReaderName});
   if(!result)return;
   c.published=result.id;
   store.set("bought-cm-"+ISSUE_DAY,CMX.legacy);
   Discuss.refresh(tid);toast("Comment published.");
   requestAnimationFrame(()=>Discuss.scrollTo(tid,result.id));
  }catch(e){toast(e.message||"Could not publish the saved comment.")}
  finally{button.disabled=false}
 },
 async action(tid,fields){
  try{
   if(!await Discuss.mutate(tid,fields))return;
   Discuss.refresh(tid);
   if(fields.action==="delete")toast("Comment deleted.",{label:"Undo",run:()=>Discuss.action(tid,{action:"restore",id:fields.id})});
  }catch(e){toast(e.message||"Could not save the change.")}
 },
 async open(tid,cid){
  if(tid==="issue"){Reader.close();if(VIEW!=="paper")go("paper");}
  else{if(VIEW!=="paper")go("paper");if(READER_ID!==+tid)Reader.open(+tid);}
  if(cid){
   cmUI(tid).shown=Infinity;
   await Discuss.load(tid);
   Discuss.refresh(tid);
  }
  requestAnimationFrame(()=>Discuss.scrollTo(tid,cid));
 },
 click(e){
  const t=e.target;
  const ds=t.closest("[data-discuss]");if(ds){e.preventDefault();Discuss.open(ds.dataset.discuss);return true}
  const tid=t.closest(".thr")?.dataset.thread;
  if(tid===undefined)return false;
  const cid=t.closest(".cm")?.dataset.cid;
  const c=cid&&cmAll(tid).find(row=>row.id===cid);
  const cv=t.closest("[data-cvote]");
  if(cv&&c){const d=+cv.dataset.cvote.split(":")[1];Discuss.action(tid,{action:"vote",id:cid,value:c.vote===d?0:d});return true}
  const so=t.closest("[data-csort]");if(so){cmUI(tid).sort=so.dataset.csort.split(":")[1];Discuss.refresh(tid);return true}
  if(t.closest("[data-cmore]")){cmUI(tid).shown+=5;Discuss.refresh(tid);return true}
  if(t.closest("[data-ccollapse]")&&cid){const ui=cmUI(tid);ui.collapsed.has(cid)?ui.collapsed.delete(cid):ui.collapsed.add(cid);Discuss.refresh(tid);return true}
  const rp=t.closest("[data-creply]");
  if(rp&&cid){const slot=rp.closest(".cm").querySelector(":scope > .cm-main > .cm-slot");if(slot.firstChild){slot.innerHTML="";return true}slot.innerHTML=composerHTML(tid,cid);slot.querySelector("textarea").focus();return true}
  const cc=t.closest("[data-ccancel]");if(cc){cc.closest(".cm-slot").innerHTML="";return true}
  if(t.closest("[data-cshare]")&&cid){
   const url=new URL(location.href);url.hash=`c-${ISSUE_DAY}-${cmThread(tid)}-${cid}`;
   if(navigator.clipboard)navigator.clipboard.writeText(url.href).then(()=>toast("Link to this comment copied."),()=>toast("Could not copy the link."));
   return true;
  }
  const saved=t.closest("[data-cpublish]");if(saved){Discuss.publishSaved(tid,saved);return true}
  if(t.closest("[data-creport]")&&cid){Discuss.action(tid,{action:"report",id:cid});return true}
  if(t.closest("[data-cunreport]")&&cid){Discuss.action(tid,{action:"unreport",id:cid});return true}
  if(t.closest("[data-cdel]")&&cid){Discuss.action(tid,{action:"delete",id:cid});return true}
  if(t.closest("[data-cedit]")&&c?.me){
   const b=$("cm-"+cid).querySelector(":scope > .cm-main > .cm-b");
   b.innerHTML=`<form class="cm-form edit" data-ctid="${tid}" data-cedit-form="${cid}" novalidate><textarea name="body" rows="3" maxlength="1000">${esc(c.body)}</textarea><div class="cm-ff"><small class="cm-err" role="alert"></small><button type="button" class="chip-btn" data-cedit-cancel>Cancel</button><button type="submit" class="btn sm">Save</button></div></form>`;
   b.querySelector("textarea").focus();return true;
  }
  if(t.closest("[data-cedit-cancel]")){Discuss.refresh(tid);return true}
  return false;
 }
};
document.addEventListener("submit",e=>{
 const f=e.target.closest(".cm-form");if(!f)return;e.preventDefault();Discuss.submit(f);
});
document.addEventListener("input",e=>{const f=e.target.closest&&e.target.closest(".cm-form.err");if(f){f.classList.remove("err");f.querySelector(".cm-err").textContent=""}});
/* the name is remembered as it is typed, not only when a comment is sent, and every open comment box shows it */
document.addEventListener("input",e=>{
 const t=e.target;if(!t.matches||!t.matches('.cm-form input[name="displayName"]'))return;
 cmRemember(t.value);
 $$('.cm-form input[name="displayName"]').forEach(x=>{if(x!==t&&x.value.trim()!==CMX.name)x.value=CMX.name});
});
document.addEventListener("keydown",e=>{if((e.metaKey||e.ctrlKey)&&e.key==="Enter"){const f=e.target.closest&&e.target.closest(".cm-form");if(f){e.preventDefault();f.requestSubmit()}}});

/* ---------- front page: most discussed today ---------- */
const Talk={
 render(){
  const el=$("talk");if(!el)return;
  const top=S.map(s=>({s,n:cmCount(s.id)})).filter(x=>x.n>0).sort((a,b)=>b.n-a.n).slice(0,3);
  el.hidden=!top.length;                 /* only stories readers really commented on; nothing to show, nothing shown */
  if(!top.length){el.innerHTML="";return}
  el.innerHTML=`<div class="talk-h"><span>Most discussed</span><button type="button" class="linkbtn" data-page-go="7">Today's open thread · ${cmCount("issue")}</button></div>
  <ol>${top.map(({s,n},i)=>{const best=cmSort(cmAll(s.id).filter(c=>!c.parent&&!c.deleted&&!c.reported),"top")[0],w=best?cmWho(best,s.id):null;
   return `<li style="--c:${catColor(s.cat)}"><button type="button" data-discuss="${s.id}"><span class="talk-r">${i+1}</span><span class="talk-t"><b>${esc(s.t)}</b>${best?`<q>${esc((best.b||best.body).length>110?(best.b||best.body).slice(0,108).replace(/\s+\S*$/,"")+"…":(best.b||best.body))}</q><small>${esc(w.n)} · ${num(cmScore(best))} points</small>`:""}</span><span class="talk-n">${ICON_CM}${n}</span></button></li>`}).join("")}</ol>`;
 }
};
