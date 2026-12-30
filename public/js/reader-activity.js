/* Public votes and reactions, plus private reading progress on explicitly connected browsers. */
async function readerActivityRequest(path, fields){
 const reader=discussionReaderKey(!!fields),headers={};
 if(reader)headers.Authorization="Bearer "+reader;
 if(fields)headers["Content-Type"]="application/json";
 const response=await fetch("/api/"+path,{headers,cache:"no-store",
  method:fields?"POST":"GET",body:fields?JSON.stringify(fields):undefined,signal:AbortSignal.timeout?.(12000)});
 const data=await response.json();
 if(!response.ok)throw Error(data.error||"Temporarily unavailable. Please try again.");
 return data;
}

const Engagement={
 data:null,request:0,pending:false,
 endpoint(date){return "engagement?issue="+encodeURIComponent(date)},
 target(id){return id==="pulse"?"pulse":S[+id]?.uid},
 entry(kind,id){return Engagement.data?.[kind]?.[Engagement.target(id)]},
 show(data){
  if(JSON.stringify(data)===JSON.stringify(Engagement.data))return;
  Engagement.data=data;
  $$("[data-poll]").forEach(el=>{el.outerHTML=pollHTML(el.dataset.poll)});
  $$("[data-rx]").forEach(el=>{el.outerHTML=rxHTML(el.dataset.rx)});
 },
 async load(){
  if(Engagement.pending||(!Object.keys(POLLS).length&&!Object.keys(RX).length))return;
  const date=ISSUE_DAY,request=++Engagement.request;
  try{
   const data=await readerActivityRequest(Engagement.endpoint(date));
   if(date===ISSUE_DAY&&request===Engagement.request)Engagement.show(data);
  }catch{/* the vote totals remain unavailable until the next successful check */}
 },
 async choose(kind,id,index){
  if(Engagement.pending)return;
  const entry=Engagement.entry(kind,id), target=Engagement.target(id);
  if(!target||(kind==="poll"&&entry?.mine!=null))return;
  const date=ISSUE_DAY,request=++Engagement.request;
  const choice=kind==="reaction"&&entry?.mine===index?null:index;
  Engagement.pending=true;
  try{
   const data=await readerActivityRequest(Engagement.endpoint(date),{kind,target,choice});
   if(date!==ISSUE_DAY||request!==Engagement.request)return;
   Engagement.show(data);
   if(kind==="reaction"&&choice!==null)$$(`[data-react="${id}:${choice}"]`).forEach(b=>b.classList.add("bump"));
  }catch(e){toast(e.message||"Your choice could not be saved.")}
  finally{Engagement.pending=false}
 }
};

const Reading={
 enabled:store.get("bought-reading-sync",false),busy:false,timer:null,changed:new Map(),
 mount(){
  const note=document.querySelector(".page.back .pe-note");
  if(note&&!$("reading-sync")){
   note.insertAdjacentHTML("afterend",'<button type="button" id="reading-sync" class="linkbtn" data-reading-sync>Sync reading progress</button>');
  }
  if(Reading.enabled)Reading.refresh();
 },
 accept(date,data){
  Reading.enabled=data.enabled;
  store.set("bought-reading-sync",Reading.enabled);
  if(date!==ISSUE_DAY||!data.read)return;
  const read=new Set(data.read);
  Paper.mergeRead(S.filter(story=>read.has(story.uid)).map(story=>story.id));
 },
 async sync(action,date,extra={}){
  return await readerActivityRequest("reading-progress",{action,issue:date,...extra});
 },
 note(){
  if(!Reading.enabled)return;
  Reading.changed.set(ISSUE_DAY,[...P.read]);
  clearTimeout(Reading.timer);Reading.timer=setTimeout(Reading.refresh,350);
 },
 async refresh(){
  if(!Reading.enabled||Reading.busy||!S.length)return;
  Reading.busy=true;
  const date=ISSUE_DAY, pending=new Map([...Reading.changed].slice(0,31));
  if(!pending.has(date))pending.set(date,[...P.read]);
  try{
   const data=await Reading.sync("sync",date,{opened:Object.fromEntries(pending)});
   pending.forEach((items,day)=>{
    if(Reading.changed.get(day)===items)Reading.changed.delete(day);
   });
   Reading.accept(date,data);
  }catch{/* the next refresh retries locally cached progress */}
  finally{Reading.busy=false}
 },
 html(code=""){
  const heading='<div class="sh-top"><h3>Sync reading progress</h3><button type="button" class="chip-btn" data-x>Close</button></div>';
  const error='<p class="hint" data-reading-status role="status" hidden></p>';
  if(!Reading.enabled)return heading+`<div class="sh-body">
   <p>Keep your read marks in sync across browsers you connect. This shares your reading progress with Bought so it can sync.</p>
   <button type="button" class="btn sm" data-reading-action="enable">Turn on sync</button>
   <form id="reading-connect"><label class="fld">Code from another browser
    <input name="code" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="32" required></label>
    <button type="submit" class="chip-btn">Connect this browser</button></form>${error}</div>`;
  return heading+`<div class="sh-body"><p>Reading progress is syncing on this browser.</p>
   ${code?`<label class="fld">One-time connection code<input id="reading-code" value="${esc(code)}" readonly></label>
   <p class="hint">Enter this code in Sync reading progress on your other browser within 10 minutes.</p>
   <button type="button" class="chip-btn" data-reading-action="copy">Copy code</button>`:
   '<button type="button" class="btn sm" data-reading-action="code">Connect another browser</button>'}
   <button type="button" class="chip-btn" data-reading-action="disconnect">Disconnect this browser</button>${error}</div>`;
 },
 async action(action,button,code){
  const sheet=button.closest(".sh-body");
  if(Reading.busy&&action!=="copy"){toast("Reading progress is syncing. Try again in a moment.");return;}
  if(action==="copy"){
   const field=$("reading-code");
   field.focus();field.select();
   try{await navigator.clipboard.writeText(field.value);toast("Connection code copied.")}
   catch{toast("Copy the selected connection code.")}
   return;
  }
  Reading.busy=true;button.disabled=true;
  const date=ISSUE_DAY,opened={[date]:[...P.read]},payload=action==="disconnect"?{}:{opened};
  if(action==="connect")payload.code=code.trim().toLowerCase();
  try{
   if(action==="enable"||action==="connect"){
    if(!discussionReaderKey(true)||store.get("bought-discussion-key","")!==discussionReaderKey()){
     throw Error("Enable browser storage to keep this browser connected.");
    }
   }
   const data=await Reading.sync(action,date,payload);
   Reading.accept(date,data);
   if(!Reading.enabled)Reading.changed.clear();
   if(sheet.isConnected)Sheet.set(Reading.html(data.code));
   if(action==="enable"||action==="connect"){
    const days=ISSUES.filter(day=>day!==date&&store.get("bought-read-"+day,[]).length);
    for(let i=0;i<days.length;i+=32){
     const batch=Object.fromEntries(days.slice(i,i+32).map(day=>[day,store.get("bought-read-"+day,[])]));
     await Reading.sync("sync",date,{opened:batch});
    }
   }
  }catch(e){
   const status=sheet.querySelector("[data-reading-status]");
   const message=e.message||"Reading progress could not be synced.";
   if(sheet.isConnected&&status){status.hidden=false;status.textContent=message}
   else toast(message);
  }finally{Reading.busy=false;button.disabled=false}
 },
 click(target){
  if(target.closest("[data-reading-sync]")){
   Sheet.open(Reading.html(),{label:"Sync reading progress"});return true;
  }
  const button=target.closest("[data-reading-action]");
  if(button){Reading.action(button.dataset.readingAction,button);return true}
  return false;
 },
 watch(){
  const refresh=()=>{if(VIEW==="paper"&&!document.hidden){Engagement.load();Reading.refresh()}};
  setInterval(refresh,30000);
  addEventListener("focus",refresh);
  document.addEventListener("visibilitychange",refresh);
  document.addEventListener("submit",e=>{
   if(e.target.id!=="reading-connect")return;
   e.preventDefault();
   Reading.action("connect",e.submitter||e.target.querySelector("button"),e.target.elements.code.value);
  });
 }
};
