/* Bought. Daily: loads a published issue into the page. The funnel writes issues/index.json and issues/<date>/issue.json (pipeline/funnel/publish.py). */

let PUBLISH_LABEL="06:00 UTC", ISSUES=[], LATEST=null, PODCAST=null, ISSUE_STATS=null, ISSUE_META=null, LANG="en";
/* "08:55 NZ-CHAT" is the desk's clock (pipeline/desk.py ZONES). Readers get it in their own time; any other label is shown as it is. */
const PUBLISH_ZONES={IST:"Asia/Kolkata",UTC:"UTC","NZ-CHAT":"Pacific/Chatham"};
function readerTime(label){
 const m=/^(\d{1,2}):(\d{2}) (\S+)$/.exec(label||""),zone=m&&PUBLISH_ZONES[m[3]];if(!zone)return label;
 try{const now=new Date(),at=z=>Date.parse(now.toLocaleString("en-US",{timeZone:z})),ahead=Math.round((at(zone)-at("UTC"))/6e4);
  now.setUTCHours(0,+m[1]*60+ +m[2]-ahead,0,0);return now.toLocaleTimeString([],{hour:"numeric",minute:"2-digit"})+" your time"}catch{return label}
}
const getJSON=async u=>{const b=booted(u);if(b!==undefined)return b;const r=await fetch(u,{cache:"no-cache"});if(!r.ok)throw new Error(u+" "+r.status);return r.json()};
const clearObj=o=>Object.keys(o).forEach(k=>delete o[k]);
let NEWSROOM_TOTALS=null, NEWSROOM_TOTALS_FAILED=false;
const Data={
 lead(){return S.find(story=>story.sz==="lead")||S[0]},
 async refreshTotals(){
  try{const r=await fetch("/api/newsroom/stats",{cache:"no-store"});if(!r.ok)throw Error("Totals unavailable");NEWSROOM_TOTALS=await r.json();NEWSROOM_TOTALS_FAILED=false;}catch{NEWSROOM_TOTALS_FAILED=true;}
  if($("engine"))$("engine").innerHTML=engineHTML(ISSUE_DAY);
 },
 followLatest:true,checking:false,
 async refreshIndex(){
  const idx=await getJSON("issues/index.json");ISSUES=idx.dates||[];LATEST=idx.latest||ISSUES[0]||null;
  PUBLIC_ISSUE_NUMBERS=idx.issue_numbers||{};if(idx.publish_label)PUBLISH_LABEL=readerTime(idx.publish_label);
  TODAY=istISO();$$("[data-next-time]").forEach(el=>{el.textContent=PUBLISH_LABEL});return idx;
 },
 /* the list of issues, then the newest (or the one a shared link asks for) */
 async boot(want){
  Data.refreshTotals();
  try{await Data.refreshIndex()}catch{ISSUES=[];LATEST=null}
  Data.followLatest=!want||want===LATEST||!ISSUES.includes(want);
  $$("[data-next-time]").forEach(el=>{el.textContent=PUBLISH_LABEL});
  if(!LATEST)return false;
  return await Data.load(ISSUES.includes(want)?want:LATEST)||(want&&await Data.load(LATEST));
 },
 async load(date){
  let d;try{d=await getJSON(`issues/${date}/issue.json`)}catch{return false}
  ISSUE_DAY=date;ISSUE_META=d;PODCAST=d.podcast||null;ISSUE_STATS=d.stats||null;
  S.length=0;
  for(const original of d.stories){
   const article={...original};
   // Old issues can use a video poster as their article image.
   if(article.picture===article.poster||article.picture===article.reel_poster)article.picture=null;
   for(const key of ["video","poster","reel","reel_poster","cc"])delete article[key];
   article.media=article.picture?"pic":"none";
   article.len=0;
   article.share=false; // Open the text reader even for legacy video-share URLs.
   article.quick=article.min<=2;
   S.push(article);
  }
  const videoCovered=new Set((d.videos||[]).flatMap(v=>(v.chapters||[]).map(ch=>ch.id)));
  clearObj(LAYOUT);CATS.forEach(c=>{const ids=S.filter(s=>s.cat===c.name&&!["lead","top"].includes(s.sz)&&(date<"2026-12-29"||!videoCovered.has(s.uid)));LAYOUT[c.name]={main:ids.filter(s=>s.sz!=="b").map(s=>s.id),briefs:ids.filter(s=>s.sz==="b").map(s=>s.id)}});
  const lead=Data.lead();
  ORDER.length=0;
  if(lead)ORDER.push(lead.id);
  ORDER.push(...S.filter(s=>s!==lead&&s.sz==="top").map(s=>s.id),...CATS.flatMap(c=>[...LAYOUT[c.name].main,...LAYOUT[c.name].briefs].filter(id=>id!==lead?.id)));
  NUMS.length=0;NUMS.push(...(d.nums||[]));BRIEF.length=0;BRIEF.push(...(d.brief||[]));
  clearObj(POLLS);Object.assign(POLLS,d.polls||{});clearObj(RX);Object.assign(RX,d.rx||{});
  P.read=new Set(store.get("bought-read-"+date,[]));
  Engagement.data=null;Engagement.request++;
  Discuss.reset(date);
  VS.clear();
  Data.langOptions();
  await Data.applyLang(store.get("bought-lang","en"));
  Radio.load();
  Live.winners(date);
  return true;
 },
 langOptions(){
  const list=(ISSUE_META&&ISSUE_META.translations)||[];
  $("lang").innerHTML=`<option value="en">English</option>`+list.map(l=>`<option value="${esc(l)}">${esc(LANG_NAMES[l]||l)}</option>`).join("");
 },
 /* headlines and summaries change language; audio and video stay in English */
 async applyLang(l){
  const list=(ISSUE_META&&ISSUE_META.translations)||[];
  if(!list.includes(l))l="en";
  let tr=null;
  if(l!=="en"){try{tr=await getJSON(`issues/${ISSUE_DAY}/translations/${l}.json`)}catch{l="en"}}
  const base=ISSUE_META.stories;
  S.forEach((s,i)=>{
   s._en=s._en||{t:s.t,dek:s.dek,gist:s.gist,body:s.body};
   const x=tr&&tr[s.uid];
   if(x&&x.headline){s.t=x.headline;s.dek=x.summary||"";s.gist=[];s.body=[]}else Object.assign(s,s._en);
  });
  BRIEF.forEach(b=>{const s=S[b[0]];if(s)b[1]=tr&&s.t!==s._en.t?s.t:(ISSUE_META.brief.find(o=>o[0]===b[0])||b)[1]});
  LANG=l;$("lang").value=l;
 },
 async setLang(l){store.set("bought-lang",l);await Data.applyLang(l);if(S.length){Reader.close();Paper.render();Radio.load();Issue.settle()}},
 async checkLatest(){
  if(Data.checking||document.hidden)return;Data.checking=true;
  try{
   Data.refreshTotals();
   await Data.refreshIndex();
   const occupied=["reader","sheetwrap","ov"].some(id=>$(id)&&!$(id).hidden)||$$('video').some(v=>!v.paused&&!(v.muted&&v.loop));
   if(Data.followLatest&&LATEST&&ISSUE_DAY!==LATEST&&!occupied)await Issue.go("today");
   else Issue.nav();
  }catch{/* keep the currently readable edition during a temporary network failure */}
  finally{Data.checking=false}
 },
 watch(){setInterval(Data.checkLatest,5*60*1000);document.addEventListener("visibilitychange",()=>{if(!document.hidden)Data.checkLatest()});window.addEventListener("focus",Data.checkLatest)}
};
