/* Bought. Daily: tells our own server what readers do, for the desk's dashboard. No cookie, no id, nothing sent elsewhere.
   The server counts a visitor once a day by a hash it forgets the day after (pipeline/analytics.py). This page keeps only
   the date of its first visit, to say whether a visit is a new reader. */
const Stats={
 sent:new Set(),open:null,
 send(k,o={}){
  const b=JSON.stringify({k,i:ISSUE_DAY||"",...o});
  try{if(!(navigator.sendBeacon&&navigator.sendBeacon("api/hit",new Blob([b],{type:"text/plain"}))))fetch("api/hit",{method:"POST",body:b,keepalive:true}).catch(()=>{})}catch{}
 },
 once(key,k,o){if(Stats.sent.has(key))return;Stats.sent.add(key);Stats.send(k,o)},
 visit(view){
  const first=store.get("bought-first",null);if(!first)store.set("bought-first",new Date().toISOString().slice(0,10));
  let zone="";try{zone=Intl.DateTimeFormat().resolvedOptions().timeZone||""}catch{}
  /* a link in our newsletter ends in ?from=mail: the visit is counted as one from the newsletter, and the mark leaves the address bar so a shared link does not carry it */
  let mail=false;try{const u=new URL(location.href);mail=u.searchParams.get("from")==="mail";if(mail){u.searchParams.delete("from");history.replaceState(history.state,"",u.pathname+u.search+u.hash)}}catch{}
  Stats.send("visit",{n:!first,v:view,l:LANG,r:mail?"newsletter":document.referrer||"",z:zone});
 },
 /* time on a story: from opening it to closing it (or leaving the tab) */
 start(id){Stats.stop();const s=S[id];if(!s||!s.uid)return;Stats.open={uid:s.uid,t:Date.now()};Stats.send("read",{s:s.uid})},
 stop(){const o=Stats.open;if(!o)return;Stats.open=null;const d=Math.round((Date.now()-o.t)/1000);if(d>=1)Stats.send("time",{s:o.uid,d})}
};
/* the paper itself: which story cards were on screen, for how long, which were scrolled past, and how far down the reader got.
   The browser watches the cards (IntersectionObserver), so scrolling costs nothing. What changed goes in one small message a
   minute at most, and when the reader leaves. Seen = half the card (or half the screen) for a second. The clock stops when
   the tab is hidden, a story or a sheet is open, or nothing has moved for a minute.
   Boxes are the parts of the paper the desk's map shows (the films, the numbers, a page's first card...): the same clock, where
   the reader touched or clicked them (which of 12 x 8 squares, nothing finer) and whether they copied text. Never the text itself. */
const Front={
 cards:new Map(),boxes:new Map(),els:new WeakMap(),io:null,issue:"",deep:-1,moved:0,running:false,IDLE:60000,
 watch(){
  if(!("IntersectionObserver" in window))return;
  Front.sync(false);
  if(Front.issue!==ISSUE_DAY){Front.flush();Front.cards.clear();Front.boxes.clear();Front.deep=-1;Front.issue=ISSUE_DAY}
  Front.io?.disconnect();Front.els=new WeakMap();
  Front.io=new IntersectionObserver(Front.change,{threshold:[0,.1,.2,.3,.4,.5,.6]});
  for(const b of Front.boxes.values()){b.n=0;b.vis=false;b.on=null}
  const seen=new Set(),nth={};let p=0;
  $$("#pages #lead,#pages .card,#pages .inbrief li[data-id]").forEach(el=>{
   const s=S[el.id==="lead"?0:+el.dataset.id];
   if(!s?.uid||seen.has(s.uid)||p>=250)return;
   seen.add(s.uid);
   const c=Front.cards.get(s.uid)||{uid:s.uid,state:0,sent:0,ms:0};
   c.p=p++;c.page=+(el.closest(".page")?.dataset.page||0);c.vis=false;c.on=null;
   const row=el.tagName==="LI",k=nth[c.page]=(nth[c.page]||0)+!row;
   c.box=Front.box(el.id==="lead"?"lead":!c.page?"tops":`p${c.page}.${row?"brief":k<4?k:"more"}`,c.page);
   Front.cards.set(s.uid,c);Front.els.set(el,c);Front.io.observe(el);
  });
  for(const [name,at] of [["brief",".brief30"],["films","#shots"],["pulse","#pulse"],["numbers","#nums"],["talk","#talk"],["index",".pindex"],["thread","#issue-thread"],["join",".subrow"]]){
   const el=$$("#pages "+at)[0];if(!el)continue;
   const c={vis:false,box:Front.box(name,name==="films"?null:+(el.closest(".page")?.dataset.page||0))};
   Front.els.set(el,c);Front.io.observe(el);
  }
  Front.sync();
 },
 /* a part of the paper, and the page it stands on. The films are on their own: they move from page to page. */
 box(name,page=null){
  let b=Front.boxes.get(name);
  if(!b){b={name,state:0,sent:0,tap:0,copy:0,spots:new Set(),told:new Set(),ms:0,n:0,vis:false,on:null,up:page===null?null:Front.box("p"+page)};Front.boxes.set(name,b)}
  return b;
 },
 all(){return [...Front.cards.values(),...Front.boxes.values()]},
 change(entries){
  const t=performance.now();
  for(const e of entries){
   const c=Front.els.get(e.target),vis=e.isIntersecting&&(e.intersectionRatio>=.5||e.intersectionRect.height>=innerHeight/2);
   if(!c||vis===c.vis)continue;
   if(c.uid)Front.turn(c,vis,t);else c.vis=vis;
   for(let b=c.box;b;b=b.up){b.n+=vis?1:-1;if(b.vis!==b.n>0)Front.turn(b,b.n>0,t)}
  }
 },
 turn(c,vis,t){
  c.vis=vis;
  if(vis){if(Front.running)Front.begin(c,t)}
  else if(c.on!==null){Front.settle(c,t);c.on=null;if(!c.state)c.state=1}
 },
 begin(c,t){c.on=c.from=t;if(c.p>Front.deep)Front.deep=c.p},
 settle(c,t){
  if(c.on===null)return;
  const end=Math.min(t,Front.moved+Front.IDLE);
  if(end>c.from)c.ms+=end-c.from;
  if(end-c.on>=1000)c.state=2;
  c.from=t;
 },
 /* start or stop every clock, whichever the page now calls for */
 sync(on=VIEW==="paper"&&READER_ID===null&&!document.hidden&&$("ov").hidden&&$("sheetwrap").hidden){
  if(on===Front.running)return;
  Front.running=on;const t=performance.now();if(on)Front.moved=t;
  for(const c of Front.all())if(on){if(c.vis)Front.begin(c,t)}else{Front.settle(c,t);c.on=null}
 },
 move(){const t=performance.now();if(t-Front.moved>Front.IDLE)for(const c of Front.all())Front.settle(c,t);Front.moved=t},
 opened(id){const c=Front.cards.get(S[id]?.uid);if(c?.vis)c.state=2},
 part(el){while(el&&!Front.els.has(el))el=el.parentElement;return el},
 /* a finger or a mouse, on anything: a button, a picture or plain text. Clicks made by a script are not a reader's. */
 touched(e){
  const el=e.isTrusted&&Front.part(e.target),own=el&&Front.els.get(el).box;if(!own)return;
  for(let b=own;b;b=b.up){b.tap=1;b.state=2}
  if(!e.clientX&&!e.clientY)return;                    // the keyboard: a tap, but without a place
  const r=el.getBoundingClientRect(),at=(v,from,size,n)=>Math.max(0,Math.min(n-1,Math.floor((v-from)/size*n)));
  const cell=at(e.clientX,r.left,r.width,12)+12*at(e.clientY,r.top,r.height,8);
  if(!own.told.has(cell))own.spots.add(cell);
 },
 copied(e){
  if(!e.isTrusted||e.target.closest?.("input,textarea"))return;
  const at=getSelection()?.anchorNode,from=(at?.nodeType===1?at:at?.parentElement)||e.target;
  const story=uid=>Stats.once("copy:"+ISSUE_DAY+uid,"copy",{s:uid});
  if(from.closest?.("#reader")){const s=S[READER_ID];if(s?.uid)story(s.uid);return}
  const el=Front.part(from),c=el&&Front.els.get(el);if(!c)return;
  for(let b=c.box;b;b=b.up){b.copy=1;b.state=2}
  if(c.uid)story(c.uid);
 },
 flush(){
  const t=performance.now(),rows=[];
  for(const c of Front.cards.values()){
   Front.settle(c,t);
   if(c.state>c.sent||c.ms>=500){rows.push([c.uid,c.p,c.page,c.state,Math.round(c.ms/100)/10]);c.sent=c.state;c.ms=0}
  }
  while(rows.length)Stats.send("front",{i:Front.issue,p:Front.deep,c:rows.splice(0,40)});
  const boxes=[];let room=100;                          // touched squares: the message must stay under the server's 2 KB
  for(const b of Front.boxes.values()){
   Front.settle(b,t);
   const now=(b.state===2)+2*b.tap+4*b.copy,spots=[...b.spots].slice(0,Math.min(20,room));
   if(now!==b.sent||b.ms>=500||spots.length){boxes.push([b.name,+(b.state===2),b.tap,b.copy,Math.round(b.ms/100)/10,spots]);b.sent=now;b.ms=0;room-=spots.length;for(const s of spots){b.spots.delete(s);b.told.add(s)}}
  }
  if(boxes.length)Stats.send("boxes",{i:Front.issue,b:boxes});
 }
};
(()=>{
 const after=(o,k,f)=>{const was=o[k];o[k]=function(){const r=was.apply(this,arguments);f(arguments);return r}};
 after(Paper,"render",()=>Front.watch());
 for(const [o,k] of [[Reader,"close"],[Ov,"open"],[Ov,"close"],[Sheet,"open"],[Sheet,"close"]])after(o,k,()=>Front.sync());
 after(Reader,"open",a=>{Front.opened(a[0]);Front.sync()});
 /* comments opened: the comment button, or a tap into the discussion under a story. Scrolling past it is not opening it. */
 const comments=id=>{const s=S[id];if(s?.uid)Stats.once("comments:"+ISSUE_DAY+s.uid,"comments",{s:s.uid})};
 after(Discuss,"open",a=>{if(a[0]!=="issue")comments(+a[0])});
 document.addEventListener("focusin",e=>{if(READER_ID!==null&&e.target.closest?.("#reader .thr"))comments(READER_ID)});
 for(const k of ["scroll","pointerdown","pointermove","keydown"])addEventListener(k,Front.move,{passive:true});
 document.addEventListener("click",Front.touched,true);
 document.addEventListener("copy",Front.copied,true);
 /* someone watching a film with the sound on is not idle */
 document.addEventListener("timeupdate",e=>{if(e.target.matches?.(".watch-video")&&!e.target.muted)Front.move()},true);
 document.addEventListener("visibilitychange",()=>{Front.sync();if(document.hidden)Front.flush()});
 addEventListener("pagehide",()=>{Front.sync(false);Front.flush()});
 addEventListener("pageshow",()=>Front.sync());
 setInterval(()=>{if(Front.running)Front.flush()},60000);
})();
(()=>{
 const open=Reader.open,close=Reader.close;
 Reader.open=function(id){Stats.start(id);return open.apply(this,arguments)};
 Reader.close=function(){Stats.stop();return close.apply(this,arguments)};
 const goTo=go;
 go=function(v){if(typeof BOOTED!=="undefined"&&BOOTED&&VIEW!==v)Stats.once("view:"+v,"view",{v});const r=goTo.apply(this,arguments);Front.sync();return r};
 document.addEventListener("visibilitychange",()=>{if(document.hidden)Stats.stop();else if(READER_ID!==null&&S[READER_ID])Stats.open={uid:S[READER_ID].uid,t:Date.now()}});
 addEventListener("pagehide",()=>Stats.stop());
 document.addEventListener("play",e=>{if(Radio.audio&&e.target===Radio.audio)Stats.once("listen:"+ISSUE_DAY,"listen")},true);
 document.addEventListener("click",e=>{
  const sh=e.target.closest("[data-share]");if(sh){const s=S[+sh.dataset.share];if(s&&s.uid)Stats.send("share",{s:s.uid});return}
  const src=e.target.closest("#reader .rd-acts a,#reader .vsrc");if(src&&READER_ID!==null&&S[READER_ID])Stats.send("source",{s:S[READER_ID].uid});
 },true);
})();
