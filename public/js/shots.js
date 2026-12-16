/* Issue-level roundups, distributed through the text newspaper. */
const Shots={
 videos(){return Array.isArray(ISSUE_META?.videos)?ISSUE_META.videos:[]},
 covered(){return new Set(Shots.videos().flatMap(video=>(video.chapters||[]).map(chapter=>chapter.id)))},
 active:0,muted:true,userPaused:false,visible:false,intersecting:true,observer:null,swipedAt:0,
 stop(except=null){
  $$(".shot-inline-player").forEach(player=>{if(player!==except)player.pause()});
 },
 icon(index){
  const paths=['<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4"/>','<path d="M4 20h16M6 20V7l6-3 6 3v13M10 9h4m-4 4h4m-4 4h4"/>','<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c5 5 5 13 0 18-5-5-5-13 0-18Z"/>'];
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">${paths[index%paths.length]}</svg>`;
 },
 place(){
  const host=$("shots");if(!host)return;
  const seen=new Set(),articles=$$("#pages #lead,#pages .card,#pages .inbrief li[data-id]").filter(el=>{const id=el.id==='lead'?0:+el.dataset.id;if(seen.has(id))return false;seen.add(id);return true;});
  const anchor=articles[Math.min(5,articles.length)-1];if(!anchor)return;
  if(anchor.tagName==='LI'){const slot=document.createElement('li');slot.className='shot-list-slot';anchor.after(slot);slot.append(host);}else anchor.after(host);
 },
 show(){const host=$("shots");if(!host)return;scrollTo({top:Math.max(0,scrollY+host.getBoundingClientRect().top-$("appbar").offsetHeight-12),behavior:reduce?'instant':'smooth'});},
 chapters(video,index){
  return `<ol class="shot-chapters">${(video.chapters||[]).map((chapter,number)=>{
   const story=S.find(story=>story.uid===chapter.id);
   if(!story)return "";
   const thumbnail=story.picture?`<img class="shot-chapter-thumb" src="${esc(story.picture)}" width="32" height="28" alt="" decoding="async" referrerpolicy="no-referrer">`:"";
   return `<li><span>${String(number+1).padStart(2,"0")}</span>${thumbnail}<div><button type="button" class="shot-read" data-shot-read="${story.id}" data-shot-list="${index}">${esc(story.t)}</button><small>${geographyHTML(story)}</small></div>${video.video?`<button type="button" class="shot-time" data-shot-seek="${index}:${chapter.start}" aria-label="Watch story ${number+1} at ${fmt(chapter.start)}">${fmt(chapter.start)}</button>`:""}</li>`;
  }).join("")}</ol>`;
 },
 render(){
  Shots.stop();Shots.observer?.disconnect();Shots.intersecting=false;
  const host=$("shots"),videos=Shots.videos();if(!host)return;host.classList.add("shots-inline");
  const option=$("pfilter").querySelector('[value="video"]');option.hidden=option.disabled=!videos.length;
  host.hidden=false;
  if(!videos.length){host.innerHTML='<div class="watch-empty"><span class="eyebrow">Watch the news</span><h1>The next brief is on its way.</h1><p>You can read the newspaper or listen to this issue.</p><button class="btn" data-go="paper">Read the newspaper</button></div>';if(P.filter==="video")P.filter="all";return;}
  Shots.active=Math.min(Shots.active,videos.length-1);
  host.innerHTML=`<div class="watch-shell"><header class="watch-heading"><span class="eyebrow"><i></i>WATCH THE NEWS / IN MOTION</span><span class="watch-status">Auto-playing · sound off</span></header><div class="watch-stage" aria-roledescription="carousel" aria-label="News videos">${videos.map((video,index)=>`<article class="watch-card" data-watch-card="${index}" style="--offset:0"><img class="watch-poster" src="${esc(video.poster||"")}" alt="" decoding="async"><video class="watch-video shot-inline-player" data-watch-video="${index}" data-watch-toggle playsinline muted preload="metadata" ${video.poster?`poster="${esc(video.poster)}"`:""} ${video.video?`src="${esc(video.video)}"`:""} aria-label="${esc(video.title)}"></video><button class="watch-cover" type="button" data-watch-select="${index}" tabindex="-1" aria-label="Watch ${esc(video.title)}"></button><span class="watch-film">BRIEF ${String(index+1).padStart(2,"0")}</span><button class="watch-pause" type="button" data-watch-toggle aria-label="Pause video">Ⅱ</button><button class="watch-sound" type="button" data-watch-sound><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M4 9h4l5-4v14l-5-4H4z"/><path class="watch-mute-mark" d="m17 9 5 6m0-6-5 6"/></svg> <b>Tap for sound</b></button><p class="shot-error" hidden role="status">This video couldn't load. You can read its stories below.</p></article>`).join("")}</div><div class="watch-navigation"><button class="watch-arrow" type="button" data-watch-step="-1" aria-label="Previous video">←</button><div class="watch-dots" aria-label="Choose a video">${videos.map((v,i)=>`<button type="button" data-watch-select="${i}" aria-label="${esc(v.title)}" title="${esc(v.title)}">${Shots.icon(i)}<i></i></button>`).join("")}</div><button class="watch-arrow" type="button" data-watch-step="1" aria-label="Next video">→</button></div><div class="watch-caption"><div><span class="eyebrow" data-watch-count></span><h2 data-watch-title></h2><p>${esc(dayLong(ISSUE_DAY))}${ISSUE_META?.review_only?" · Preview edition":""}</p></div><button type="button" class="btn watch-read" data-shot-text="0">Read these stories ↗</button></div><div class="watch-progress"><input type="range" min="0" max="1000" value="0" aria-label="Video progress"><span data-watch-time>0:00</span></div><p class="watch-paper-link"><button class="linkbtn" data-watch-continue>Continue reading ↓</button><span>Swipe to change the brief</span></p></div>`;
  host.querySelectorAll("video").forEach((player,index)=>{
   player.addEventListener("ended",()=>{if(Shots.visible&&index===Shots.active){Shots.userPaused=false;Shots.select(index+1);}});
   player.addEventListener("timeupdate",()=>{if(index!==Shots.active)return;host.querySelector('input[type="range"]').value=player.duration?Math.round(player.currentTime/player.duration*1000):0;host.querySelector('[data-watch-time]').textContent=fmt(player.currentTime)+' / '+fmt(videos[index].duration_s);});
   for(const event of ['play','pause'])player.addEventListener(event,()=>Shots.controls());
   player.addEventListener('error',()=>{player.closest('.watch-card').querySelector('.shot-error').hidden=false;});
  });
  host.querySelector('input[type="range"]').addEventListener('input',event=>{const player=Shots.player();if(player?.duration)player.currentTime=player.duration*event.target.value/1000;});
  let pointer=null;
  host.addEventListener('pointerdown',event=>{if(event.button!==0||event.target.closest('button,input,a'))return;pointer={x:event.clientX,y:event.clientY};});
  host.addEventListener('pointerup',event=>{if(!pointer)return;const dx=event.clientX-pointer.x,dy=event.clientY-pointer.y;pointer=null;if(Math.abs(dx)>45&&Math.abs(dx)>Math.abs(dy)*1.3){Shots.swipedAt=Date.now();Shots.userPaused=false;Shots.select(Shots.active+(dx<0?1:-1));}});
  host.addEventListener('pointercancel',()=>{pointer=null;});
  host.addEventListener('keydown',event=>{if(event.target.matches('input')||!['ArrowLeft','ArrowRight'].includes(event.key))return;event.preventDefault();event.stopPropagation();Shots.userPaused=false;Shots.select(Shots.active+(event.key==='ArrowRight'?1:-1));});
  if('IntersectionObserver' in window){Shots.observer=new IntersectionObserver(([entry])=>{Shots.intersecting=entry.isIntersecting;$$('[data-go="watch"]').forEach(button=>{if(entry.isIntersecting&&VIEW==='paper')button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');});if(!entry.isIntersecting)Shots.stop();else Shots.resume();},{threshold:.25});Shots.observer.observe(host.querySelector('.watch-stage'));}
  Shots.select(Shots.active,{autoplay:false});
 },
 player(){return document.querySelector(`[data-watch-video="${Shots.active}"]`)},
 controls(){
  const host=$("shots"),player=Shots.player();if(!player)return;
  host.querySelectorAll('[data-watch-toggle]:not(video)').forEach(button=>{button.textContent=player.paused?'▶':'Ⅱ';button.setAttribute('aria-label',player.paused?'Play video':'Pause video');});
  host.querySelectorAll('[data-watch-sound] b').forEach(label=>label.textContent=Shots.muted?'Tap for sound':'Sound on');
  host.querySelectorAll('[data-watch-sound]').forEach(button=>button.setAttribute('aria-pressed',String(!Shots.muted)));
  const status=host.querySelector('.watch-status');if(status)status.textContent=(player.paused?'Paused':'Auto-playing')+' · '+(Shots.muted?'sound off':'sound on');
 },
 select(index,{autoplay=true,start=null}={}){
  const videos=Shots.videos();if(!videos.length)return;Shots.active=(index+videos.length)%videos.length;
  const host=$("shots"),player=Shots.player();Shots.stop(player);
  host.querySelectorAll('[data-watch-card]').forEach((card,i)=>{let offset=(i-Shots.active+videos.length)%videos.length;if(offset>videos.length/2)offset-=videos.length;card.style.setProperty('--offset',offset);card.dataset.position=String(offset);card.setAttribute('aria-hidden',String(offset!==0));});
  host.querySelectorAll('.watch-dots button').forEach((dot,i)=>dot.setAttribute('aria-current',String(i===Shots.active)));
  host.querySelector('[data-watch-title]').textContent=videos[Shots.active].title;
  host.querySelector('[data-watch-count]').textContent=String(Shots.active+1).padStart(2,'0')+' / '+String(videos.length).padStart(2,'0')+' · '+videos[Shots.active].chapters.length+' STORIES';
  host.querySelector('[data-shot-text]').dataset.shotText=Shots.active;
  player.muted=Shots.muted;
  host.querySelector('input[type="range"]').value=player.duration?Math.round(player.currentTime/player.duration*1000):0;
  host.querySelector('[data-watch-time]').textContent=fmt(player.currentTime)+' / '+fmt(videos[Shots.active].duration_s);
  if(start!==null){if(player.readyState)player.currentTime=start;else player.addEventListener('loadedmetadata',()=>player.currentTime=start,{once:true});}
  if(autoplay)Shots.resume();Shots.controls();
 },
 resume(){const player=Shots.player();if(!player||!Shots.visible||!Shots.intersecting||Shots.userPaused||document.hidden||READER_ID!==null||!$("ov").hidden)return;Radio.pause();player.play().catch(()=>Shots.controls());},
 enter(){Shots.visible=true;Shots.select(Shots.active);},
 leave(){Shots.visible=false;Shots.stop();},
 play(index,start=null){Shots.userPaused=false;go("watch");Shots.select(index,{start});},
 open(index,returnTo=null){
  const video=Shots.videos()[index];
  if(!video)return;
  Shots.stop();
  Radio.pause();
  Ov.open(`<section class="shot-dialog" aria-labelledby="shot-dialog-title"><header><span class="eyebrow">${esc(dayShort(ISSUE_DAY))}${ISSUE_META?.review_only?" · "+esc(ISSUE_META.review_label||"Preview edition"):""}</span><h2 id="shot-dialog-title">${esc(video.title)}</h2></header><h3>Read these stories</h3>${Shots.chapters(video,index)}</section>`,false);
  $("ov").classList.add("shots-open");
  $("ov").setAttribute("role","dialog");
  $("ov").setAttribute("aria-modal","true");
  $("ov").setAttribute("aria-labelledby","shot-dialog-title");
  $("ov").scrollTop=returnTo?.scrollTop||0;
  if(returnTo)$("ov").querySelector(`[data-shot-read="${returnTo.storyId}"]`)?.focus({preventScroll:true});
 },
 click(event){
  const target=event.target,selected=target.closest('[data-watch-select]'),step=target.closest('[data-watch-step]'),sound=target.closest('[data-watch-sound]'),toggle=target.closest('[data-watch-toggle]'),watch=target.closest("[data-shot]"),read=target.closest("[data-shot-text]"),
   story=target.closest("[data-shot-read]"),seek=target.closest("[data-shot-seek]");
  if(target.closest('[data-watch-continue]')){const host=$("shots"),next=$$('#pages #lead,#pages .card,#pages .inbrief li[data-id]').find(el=>!el.contains(host)&&(host.compareDocumentPosition(el)&Node.DOCUMENT_POSITION_FOLLOWING));Shots.stop();if(next)scrollTo({top:scrollY+next.getBoundingClientRect().top-$("appbar").offsetHeight-12,behavior:reduce?'instant':'smooth'});return true;}
  if(target.closest('#shots')&&Date.now()-Shots.swipedAt<350){event.preventDefault();return true;}
  if(selected){Shots.userPaused=false;Shots.select(+selected.dataset.watchSelect);return true;}
  if(step){Shots.userPaused=false;Shots.select(Shots.active+ +step.dataset.watchStep);return true;}
  if(sound){Shots.muted=!Shots.muted;const player=Shots.player();if(player)player.muted=Shots.muted;Shots.controls();return true;}
  if(toggle){const player=Shots.player();if(player){Shots.userPaused=!player.paused;if(player.paused)Shots.resume();else player.pause();Shots.controls();}return true;}
  if(watch){Shots.play(+watch.dataset.shot);return true}
  if(read){Shots.open(+read.dataset.shotText);return true}
  if(story){
   const returnTo={index:+story.dataset.shotList,issue:ISSUE_DAY,storyId:+story.dataset.shotRead,scrollTop:$("ov").scrollTop};
   Ov.close();Reader.open(returnTo.storyId,returnTo);return true;
  }
  if(seek){
   const [index,start]=seek.dataset.shotSeek.split(":").map(Number);
   Ov.close();
   Shots.play(index,start);
   return true;
  }
  // Native video controls retain their own behavior inside a surrounding article.
  return !!target.closest("#shots");
 }
};
document.addEventListener("play",event=>{
 if(event.target.matches?.(".shot-inline-player")){
  Radio.pause();
  Shots.stop(event.target);
 }
},true);
// Source images may move or refuse hotlinks. Leave the compact text row intact.
document.addEventListener("error",event=>{
 if(event.target.matches?.(".shot-chapter-thumb"))event.target.remove();
},true);
document.addEventListener("keydown",event=>{
 if(event.key!=="Tab"||$("ov").hidden||!$("ov").classList.contains("shots-open"))return;
 const list=$$('button,a[href],video[controls],[tabindex="0"]',$("ov")),first=list[0],last=list.at(-1);
 if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus()}
 else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus()}
});

document.addEventListener("visibilitychange",()=>{if(document.hidden)Shots.stop();else if(VIEW==="paper")Shots.resume()});
