/* Issue-level roundups. Articles and Listen retain their own stable IDs. */
const Shots={
 lastFocus:null,
 videos(){return Array.isArray(ISSUE_META?.videos)?ISSUE_META.videos:[]},
 covered(){return new Set(Shots.videos().flatMap(v=>(v.chapters||[]).map(c=>c.id)))},
 chapters(v,index){return `<ol class="shot-chapters">${(v.chapters||[]).map((c,n)=>{const s=S.find(s=>s.uid===c.id);if(!s)return "";return `<li><span>${String(n+1).padStart(2,"0")}</span><div><button type="button" class="shot-read" data-shot-read="${s.id}">${esc(s.t)}</button><small>${geographyHTML(s)}</small></div>${v.video?`<button type="button" class="shot-time" data-shot-seek="${index}:${c.start}" aria-label="Watch story ${n+1} at ${fmt(c.start)}">${fmt(c.start)}</button>`:""}</li>`}).join("")}</ol>`},
 render(){
  const shelf=$("shots"),videos=Shots.videos();if(!shelf)return;shelf.hidden=!videos.length;
  const option=$("pfilter").querySelector('[value="video"]');
  option.hidden=option.disabled=!videos.length;
  if(!videos.length){shelf.innerHTML="";if(P.filter==="video")P.filter="all";return}
  const archive=ISSUE_META?.review_only||ISSUE_DAY!==TODAY;
  shelf.innerHTML=`<div class="shots-heading"><h2>Shots</h2><p>${archive?`Archive · ${esc(dayShort(ISSUE_DAY))}`:"The last 24 hours"}</p></div><div class="shots-row">${videos.map((v,i)=>`<article class="shot-tile"><button type="button" class="shot-watch" data-shot="${i}" aria-label="${v.video?"Watch":"Preview stories in"} ${esc(v.title)}">${v.poster?`<img src="${esc(v.poster)}" alt="" decoding="async">`:""}<span class="shot-number">${String(i+1).padStart(2,"0")}</span><span class="shot-play" aria-hidden="true">${v.video?"▶":"…"}</span><span class="shot-title"><b>${esc(v.title)}</b><small>${(v.chapters||[]).length} stories${v.video?` · ${fmt(v.duration_s)}`:" · Video pending"}</small></span></button><button type="button" class="shot-read-all" data-shot-text="${i}">Read these stories <span aria-hidden="true">↗</span></button></article>`).join("")}</div><p class="shots-note">Watch the brief, or read every story below.${ISSUE_META?.review_only?" Archive format preview.":""}</p>`;
 },
 open(index,textOnly=false){
  const v=Shots.videos()[index];if(!v)return;Radio.pause();Shots.lastFocus=document.activeElement;
  Ov.open(`<section class="shot-dialog" aria-labelledby="shot-dialog-title"><header><span class="eyebrow">${esc(dayShort(ISSUE_DAY))}${ISSUE_META?.review_only?" · Archive preview":""}</span><h2 id="shot-dialog-title">${esc(v.title)}</h2></header>${!textOnly&&v.video?`<video class="shot-player" controls playsinline preload="metadata" src="${esc(v.video)}"${v.poster?` poster="${esc(v.poster)}"`:""}></video><p class="shot-error" hidden role="status">This video couldn't load. You can still read every story below.</p>`:""}<h3>${textOnly?"Read these stories":"Stories in this video"}</h3>${Shots.chapters(v,index)}</section>`,false);
  $("ov").classList.add("shots-open");$("ov").setAttribute("role","dialog");$("ov").setAttribute("aria-modal","true");$("ov").setAttribute("aria-labelledby","shot-dialog-title");
  $("ov").scrollTop=0;
  const player=$("ovbox").querySelector(".shot-player");if(player){player.addEventListener("error",()=>{$("ovbox").querySelector(".shot-error").hidden=false});player.play().catch(()=>{})}
 },
 click(e){
  const t=e.target,watch=t.closest("[data-shot]"),read=t.closest("[data-shot-text]"),story=t.closest("[data-shot-read]"),seek=t.closest("[data-shot-seek]");
  if(watch){Shots.open(+watch.dataset.shot);return true}
  if(read){Shots.open(+read.dataset.shotText,true);return true}
  if(story){Ov.close();Reader.open(+story.dataset.shotRead);return true}
  if(seek){const [index,start]=seek.dataset.shotSeek.split(":").map(Number);let player=$("ovbox").querySelector(".shot-player");if(!player){Shots.open(index);player=$("ovbox").querySelector(".shot-player")}if(player){const jump=()=>{player.currentTime=start;player.scrollIntoView({block:"center"});player.play().catch(()=>{})};if(player.readyState)jump();else player.addEventListener("loadedmetadata",jump,{once:true})}return true}
  return false;
 }
};
document.addEventListener("keydown",e=>{
 if(e.key!=="Tab"||$("ov").hidden||!$("ov").classList.contains("shots-open"))return;
 const list=$$('button,a[href],video[controls],[tabindex="0"]',$("ov")),first=list[0],last=list.at(-1);
 if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus()}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus()}
});
