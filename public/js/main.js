/* Bought. Daily — boot + global events */

VIEW_HOOKS.paper={enter(){Shots.enter();Vids.wake();Motion.scan($("v-paper"));Pager.i=-1;requestAnimationFrame(()=>Pager.spy())},leave(){Shots.leave();Vids.stop();stopAds();Reader.close()}};

/* one click handler for the whole app */
document.addEventListener("click",e=>{
 const t=e.target;
 if(t.closest("#themebtn")){Theme.toggle();return}
 const g=t.closest("[data-go]");if(g){e.preventDefault();Sheet.close();Reader.close();Ov.close();go(g.dataset.go);return}
 const ed=t.closest("[data-edition]");if(ed){Theme.edition(+ed.dataset.edition);Paper.render();Spec.render();toast(`Previewing ${EDITION.name}. Only the edition name and accent change.`);return}
 if(t.closest("[data-x]")){Sheet.close();return}
 if(t.closest("#rdx")){Reader.close(true);return}
 if(t.closest("#ovx")){Ov.close();return}
 const as=t.closest("[data-adv-spot]");if(as){e.preventDefault();Ov.close();Reader.close();Adv.openSpot(as.dataset.advSpot);return}
 const pgo=t.closest("[data-page-go]");if(pgo){e.preventDefault();const n=+pgo.dataset.pageGo;if(VIEW!=="paper"){go("paper");setTimeout(()=>Pager.show(n),60)}else Pager.show(n);return}
 const trn=t.closest("[data-turn]");if(trn){e.preventDefault();trn.dataset.turn==="prev"?Pager.prev():Pager.next();return}
 if(Issue.click(e))return;
 if(Discuss.click(e))return;
 if(Reading.click(t))return;
 if(Adv.click(e))return;
 if(Paper.click(e))return;
});
$("sheetwrap").addEventListener("click",e=>{if(e.target===$("sheetwrap"))Sheet.close()});
$("ov").addEventListener("click",e=>{if(e.target===$("ov"))Ov.close()});
$("rdscrim").addEventListener("click",()=>Reader.close(true));
document.addEventListener("keydown",e=>{
 /* Enter in a sign-in field moves on, like its button */
 if(e.key==="Enter"&&Bid.st&&e.target.matches&&e.target.matches("#sheet #b-email,#sheet .otp input,#sheet #b-name")){e.preventDefault();Bid.next();return}
 if(e.key==="Escape"){if(!$("sheetwrap").hidden)Sheet.close();else if(!$("ov").hidden)Ov.close();else Reader.close(true);return}
 const el=e.target.closest&&e.target.closest(".vid,.bv");
 if(el&&!e.target.closest("a")&&(e.key==="Enter"||e.key===" ")){e.preventDefault();el.click();return}
 if(Reader.key(e))return;
 if(VIEW==="paper"&&READER_ID===null&&$("sheetwrap").hidden&&$("ov").hidden&&!/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)&&!e.metaKey&&!e.ctrlKey&&!e.altKey){
  if(e.key==="ArrowRight"){e.preventDefault();Pager.next()}else if(e.key==="ArrowLeft"){e.preventDefault();Pager.prev()}
 }
});
/* the country box beside the email: the server guesses it from the IP address (api/geo), else from the browser's time zone; the reader can change it */
const Country=(()=>{
 const CODES="AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS XK YE YT ZA ZM ZW".split(" ");
 let dn=null;try{dn=new Intl.DisplayNames(["en"],{type:"region"})}catch{}
 const name=c=>{try{return(dn&&dn.of(c))||c}catch{return c}};
 const flag=c=>String.fromCodePoint(...[...c].map(x=>127397+x.charCodeAt(0)));
 const GLOBE='<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M2 8h12M8 2c2 1.8 2 10.2 0 12M8 2c-2 1.8-2 10.2 0 12" fill="none" stroke="currentColor" stroke-width="1.3"/></svg>';
 let sel,touched=false;
 function paint(){const c=sel.value;$("ctry-f").innerHTML=c?flag(c):GLOBE;$("ctry-c").textContent=c||"";sel.title=c?name(c):"Choose your country"}
 function set(c){c=String(c||"").toUpperCase();if(CODES.includes(c)){sel.value=c;paint()}}
 function zone(){try{return Intl.DateTimeFormat().resolvedOptions().timeZone||""}catch{return""}}
 async function init(){
  sel=$("country");
  sel.innerHTML='<option value="">Choose your country</option>'+CODES.map(c=>[c,name(c)]).sort((a,b)=>a[1].localeCompare(b[1])).map(([c,n])=>`<option value="${c}">${n}</option>`).join("");
  sel.addEventListener("change",()=>{touched=true;paint()});paint();
  /* nothing is shown until the reader has typed an address with an @ in it (autofill included) */
  const em=$("email"),box=sel.closest(".ctry"),reveal=()=>{if(box.hidden&&em.value.includes("@"))box.hidden=false};
  ["input","change","blur","animationstart"].forEach(ev=>em.addEventListener(ev,reveal));reveal();[400,1500].forEach(ms=>setTimeout(reveal,ms));
  let c="";try{const r=await fetch("api/geo?tz="+encodeURIComponent(zone()),{cache:"no-store"});if(r.ok)c=(await r.json()).country||""}catch{}
  if(!touched)set(c);
 }
 return{init,value:()=>sel?sel.value:"",zone};
})();
Country.init();
$("subform").addEventListener("submit",async e=>{e.preventDefault();const v=$("email").value.trim(),t=$("toast-sub");t.hidden=false;
 if(!/^\S+@\S+\.\S+$/.test(v)){t.textContent="Enter a full email address, like you@company.com.";return}
 t.textContent="Signing you up…";
 try{const r=await fetch("api/subscribe",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({email:v,country:Country.value(),timezone:Country.zone()})}),d=await r.json();t.textContent=d.message||d.error||"Couldn't sign you up. Please try again."}
 catch{t.textContent="Couldn't sign you up right now. Please try again later."}
});
document.addEventListener("visibilitychange",()=>{if(document.hidden)Vids.stop();else if(READER_ID===null&&VIEW==="paper")Vids.wake()});
addEventListener("resize",()=>{Toasts.place();clearTimeout(window._bal);window._bal=setTimeout(()=>Paper.balance(),150)},{passive:true});

/* every second: countdowns + auto-settle */
function tickCountdowns(){$$(".cdx[data-until]").forEach(el=>{const left=+el.dataset.until-now();el.textContent=hms(left);
 if(el.hasAttribute("data-urgent"))el.classList.toggle("urgent",left>0&&left<URGENT_MS)})}
if(!ADS_DORMANT)setInterval(()=>{tickCountdowns();tickAuction();Adv.tickSold();Me.paint();Reward.show()},1000);

$("lang").addEventListener("change",e=>Data.setLang(e.target.value));

/* The newsletter and shared stories can point to an earlier published issue. */
(async()=>{
 const h=location.hash.slice(1), link=h.match(/^s-(\d{4}-\d{2}-\d{2})-(\w+)$/),brief=h.match(/^brief-(\d{4}-\d{2}-\d{2})-([1-3])$/);
 const edition=h.match(/^issue-(\d{4}-\d{2}-\d{2})$/);
 const comment=h.match(/^c-(\d{4}-\d{2}-\d{2})-([\w-]+)-([a-f0-9]{32})$/);
 try{
 Theme.paint();
 if(!await Live.boot()&&!ADS_DORMANT)initAuction();ADV.date=AU.dates[0];Me.restore();   /* the prototype remembers a sign-in in this browser */
 await Data.boot(edition?.[1]||link?.[1]||brief?.[1]||comment?.[1]);
 Theme.edition(wdOf(ISSUE_DAY));document.body.classList.toggle("archive",!!LATEST&&ISSUE_DAY!==LATEST);
 Paper.render();Radio.init();Spec.render();
 Motion.init();Shell.init();Pager.init();
 const view=link?"paper":(VIEWS.includes(h)||h==="watch")?h:h==="listen"?"radio":"paper";
 ViewHistory.init(view==="watch"?"paper":view);go(view);
 }finally{document.body.classList.remove("booting")}   /* the page appears once, drawn: no empty frame first */
 BOOTED=true;Stats.visit(VIEW);Me.paint();Data.watch();Discuss.watch();Reading.watch();
 if(link){const s=S.find(x=>x.uid===link[2]);if(s)Reader.open(s.id)}
 if(comment&&ISSUE_DAY===comment[1]){const tid=comment[2]==="issue"?"issue":S.find(s=>s.uid===comment[2])?.id;if(tid!==undefined)Discuss.open(tid,comment[3]);}
 if(brief&&ISSUE_DAY===brief[1]){Shots.select(+brief[2]-1,{autoplay:false});requestAnimationFrame(()=>Shots.show());}
 if(document.fonts&&document.fonts.ready)document.fonts.ready.then(()=>Paper.balance());
 tickCountdowns();
})();
