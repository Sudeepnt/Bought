/* Issue-level roundups, distributed through the text newspaper. */
const Shots={
 videos(){return Array.isArray(ISSUE_META?.videos)?ISSUE_META.videos:[]},
 covered(){return new Set(Shots.videos().flatMap(video=>(video.chapters||[]).map(chapter=>chapter.id)))},
 active:0,muted:true,userPaused:false,visible:false,intersecting:true,observer:null,swipedAt:0,
 stop(except=null){
  // stopLoad aborts the master playlist, which startLoad cannot fetch again.
  // Let the tiny playlist finish, but stop requesting segments off screen.
  $$(".shot-inline-player").forEach(player=>{
   if(player===except)return;
   player.pause();player._hls?.pauseBuffering();Shots.clearStall(player);
  });
 },
 icon(index){
  const paths=['<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4"/>','<path d="M4 20h16M6 20V7l6-3 6 3v13M10 9h4m-4 4h4m-4 4h4"/>','<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c5 5 5 13 0 18-5-5-5-13 0-18Z"/>'];
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">${paths[index%paths.length]}</svg>`;
 },
 place(){
  const host=$("shots");if(!host)return;
  const seen=new Set(),articles=$$("#pages #lead,#pages .card,#pages .inbrief li[data-id]").filter(el=>{const id=+el.dataset.id;if(seen.has(id))return false;seen.add(id);return true;});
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
  Shots.closeExpanded();
  Shots.cancelSwipe?.();
  Shots.stop();$("shots")?.querySelectorAll("video").forEach(player=>player._hls?.destroy());$("shots")?.querySelectorAll("video[src]").forEach(player=>{player.removeAttribute("src");player.load();});Shots.observer?.disconnect();Shots.intersecting=false;
  const host=$("shots"),videos=Shots.videos();if(!host)return;host.classList.add("shots-inline");
  const option=$("pfilter").querySelector('[value="video"]');if(option)option.hidden=option.disabled=!videos.length; /* Paper.applyFilter takes it out when no story fits */
  host.hidden=false;
  if(!videos.length){host.innerHTML='<div class="watch-empty"><span class="eyebrow">Watch the news</span><h1>The next brief is on its way.</h1><p>You can read the newspaper or listen to this issue.</p><button class="btn" data-go="paper">Read the newspaper</button></div>';if(P.filter==="video")P.filter="all";return;}
  Shots.active=Math.min(Shots.active,videos.length-1);
  host.innerHTML=`<div class="watch-shell"><header class="watch-heading"><span class="eyebrow"><i></i>WATCH THE NEWS / IN MOTION</span><span class="watch-status">Auto-playing · sound off</span></header><div class="watch-stage" aria-roledescription="carousel" aria-label="News videos">${videos.map((video,index)=>`<article class="watch-card" data-watch-card="${index}" style="--offset:0"><img class="watch-poster" src="${esc(video.poster||"")}" alt="" decoding="async"><video class="watch-video shot-inline-player" data-watch-video="${index}" data-watch-toggle playsinline muted preload="none" tabindex="0" role="button" ${video.poster?`poster="${esc(video.poster)}"`:""} ${video.video?`data-src="${esc(video.video)}"`:""} aria-label="${esc(video.title)}"></video><button class="watch-cover" type="button" data-watch-select="${index}" tabindex="-1" aria-label="Watch ${esc(video.title)}"></button><button class="watch-pause" type="button" data-watch-toggle aria-label="Pause video">Ⅱ</button><button class="watch-restart" type="button" data-watch-restart aria-label="Restart video from beginning" title="Restart video"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M4 10a8 8 0 1 1 1 8M4 4v6h6"/></svg></button><button class="watch-sound" type="button" data-watch-sound aria-label="Play from the beginning with sound"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M4 9h4l5-4v14l-5-4H4z"/><path class="watch-speaker-waves" d="M17 8a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14"/><path class="watch-speaker-muted" d="m17 9 6 6m0-6-6 6"/></svg></button><button class="watch-fullscreen" type="button" data-watch-fullscreen aria-label="Enter fullscreen" title="Fullscreen"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5"/></svg></button><span class="watch-loading" hidden role="status">Loading video…</span><button type="button" class="shot-error" data-watch-retry hidden>Video couldn’t load. Tap to retry</button></article>`).join("")}</div><div class="watch-navigation"><button class="watch-arrow" type="button" data-watch-step="-1" aria-label="Previous video">←</button><div class="watch-dots" aria-label="Choose a video">${videos.map((v,i)=>`<button type="button" data-watch-select="${i}" aria-label="${esc(v.title)}" title="${esc(v.title)}">${Shots.icon(i)}<i></i></button>`).join("")}</div><button class="watch-arrow" type="button" data-watch-step="1" aria-label="Next video">→</button></div><div class="watch-caption"><div><span class="eyebrow" data-watch-count></span><h2 data-watch-title></h2><p>${esc(dayLong(ISSUE_DAY))}${ISSUE_META?.review_only?" · "+esc(ISSUE_META.review_label||"Reviewed edition"):""}</p></div><button type="button" class="btn watch-read" data-shot-text="0">Read these stories ↗</button></div><p class="watch-paper-link"><button class="linkbtn" data-watch-continue>Continue reading ↓</button><span>Swipe to change the brief</span></p></div>`;
  host.querySelectorAll("video").forEach((player,index)=>{
   const video=videos[index];
   player.dataset.src=video.playback||video.video;
   if(video.hls)player.dataset.hls=video.hls;
   if(video.preview&&video.preview_bytes<=1024*1024){
    player.dataset.preview=video.preview;player.dataset.mode='preview';
    player.preload='auto';player.src=video.preview;player.loop=true;player.load();
   }
   player.addEventListener("ended",()=>{if(Shots.visible&&Shots.intersecting&&!Shots.muted&&index===Shots.active){Shots.userPaused=false;Shots.select(index+1,{start:0});}});
   player.addEventListener('loadedmetadata',()=>{if(player.dataset.start!==undefined){player.currentTime=+player.dataset.start;delete player.dataset.start;}});
   for(const event of ['waiting','stalled','seeking'])player.addEventListener(event,()=>Shots.watchStall(player));
   player.addEventListener('playing',()=>{
    Shots.clearStall(player);
    player.closest('.watch-card').querySelector('.shot-error').hidden=true;
    // Only prepare a playlist while previewing. No full video bytes until play.
    if(player.dataset.mode==='preview'&&Shots.canPlay(player)&&!navigator.connection?.saveData)Shots.playlist(player);
   });
   player.addEventListener('timeupdate',()=>{
    if(player._stallTimer&&!player.seeking&&player.readyState>=2&&player.currentTime>player._stallAt+.05)Shots.clearStall(player);
   });
   player.addEventListener('pause',()=>{if(player.paused)Shots.clearStall(player);});
   for(const event of ['play','pause'])player.addEventListener(event,()=>Shots.controls());
   player.addEventListener('error',()=>{if(player.error&&player.isConnected)Shots.failed(player);});
   player.addEventListener('volumechange',()=>{if(index!==Shots.active)return;Shots.muted=player.muted;player.loop=player.dataset.mode==='preview'||Shots.muted;Shots.controls();});
   for(const event of ['webkitbeginfullscreen','webkitendfullscreen'])player.addEventListener(event,()=>{if(player.webkitDisplayingFullscreen)Shots.intersecting=true;Shots.fullControls();Shots.controls();});
  });
  const stage=host.querySelector('.watch-stage');
  Shots.bindSwipe(stage);
  host.querySelector('.watch-shell').addEventListener('keydown',event=>{if(event.target.matches('video')&&['Enter',' '].includes(event.key)){event.preventDefault();event.stopPropagation();Shots.toggle();return;}if(event.target.matches('input')||!['ArrowLeft','ArrowRight'].includes(event.key))return;event.preventDefault();event.stopPropagation();Shots.userPaused=false;Shots.select(Shots.active+(event.key==='ArrowRight'?1:-1));});
  if('IntersectionObserver' in window){Shots.observer=new IntersectionObserver(([entry])=>{Shots.intersecting=entry.isIntersecting||!!Shots.expanded||!!Shots.player()?.webkitDisplayingFullscreen||!!document.fullscreenElement?.matches('.watch-card');$$('[data-go="watch"]').forEach(button=>{if(entry.isIntersecting&&VIEW==='paper')button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');});if(!Shots.intersecting)Shots.stop();else Shots.resume();},{threshold:.25});Shots.observer.observe(host.querySelector('.watch-stage'));}
  Shots.select(Shots.active,{autoplay:false});
 },
 bindSwipe(stage){
  // Fresh nodes own their listeners; re-rendering cannot duplicate gestures.
  const cards=[...stage.querySelectorAll('.watch-card')],count=cards.length;
  let pointer=null,frame=0,progress=0,settling=false,offsets=[];
  const reset=()=>{
   cancelAnimationFrame(frame);frame=0;pointer=null;progress=0;settling=false;
   stage.classList.remove('is-dragging');
   for(const card of cards)for(const prop of ['transform','opacity','z-index'])card.style.removeProperty(prop);
  };
  Shots.cancelSwipe=reset;
  const paint=value=>{
   progress=value;
   cards.forEach((card,index)=>{
    let position=offsets[index]+value;
    // The rear card wraps at the outer edge while transparent, not across the front.
    position=((position+count/2)%count+count)%count-count/2;
    const distance=Math.abs(position),depth=Math.min(1,distance);
    const fade=distance>1?Math.max(0,(count/2-distance)/(count/2-1)):1;
    card.style.transform=`translate(-50%,-50%) translateX(${position*78}%) rotateY(${-position*16}deg) rotate(${-position*8}deg) scale(${1-depth*.14})`;
    card.style.opacity=String((1-depth*.28)*fade);
    card.style.zIndex=distance<.5?'3':'1';
   });
  };
  const settle=step=>{
   cancelAnimationFrame(frame);pointer=null;settling=true;Shots.swipedAt=Date.now();
   const from=progress,to=-step,start=performance.now();
   const duration=reduce?0:Math.min(300,160+Math.abs(to-from)*120);
   const tick=time=>{
    const t=duration?Math.min(1,(time-start)/duration):1;
    paint(from+(to-from)*(1-Math.pow(1-t,3)));
    if(t<1){frame=requestAnimationFrame(tick);return;}
    Shots.swipedAt=Date.now();
    if(step){Shots.userPaused=false;Shots.select(Shots.active+step);}else reset();
   };
   frame=requestAnimationFrame(tick);
  };
  stage.addEventListener('pointerdown',event=>{
   if(Shots.isFull())return;
   if(!event.isPrimary||event.button!==0||pointer||count<2||event.target.closest('[data-watch-fullscreen],[data-watch-restart]'))return;
   if(settling){Shots.swipedAt=Date.now();return;}
   pointer={id:event.pointerId,x:event.clientX,y:event.clientY,lastX:event.clientX,time:performance.now(),velocity:0,dx:0,horizontal:false,spacing:cards[Shots.active].offsetWidth*.78};
   offsets=cards.map(card=>+card.dataset.position);
   // Capture the actual button/video so ordinary taps retain their target.
   event.target.setPointerCapture?.(event.pointerId);
  });
  stage.addEventListener('pointermove',event=>{
   if(!pointer||event.pointerId!==pointer.id)return;
   const dx=event.clientX-pointer.x,dy=event.clientY-pointer.y,time=performance.now();
   if(!pointer.horizontal){
    if(Math.abs(dy)>8&&Math.abs(dy)>Math.abs(dx)*1.15){pointer=null;return;}
    if(Math.abs(dx)<8||Math.abs(dx)<Math.abs(dy)*1.15)return;
    pointer.horizontal=true;stage.classList.add('is-dragging');
   }
   pointer.velocity=(event.clientX-pointer.lastX)/Math.max(1,time-pointer.time);
   pointer.lastX=event.clientX;pointer.time=time;pointer.dx=dx;
   cancelAnimationFrame(frame);
   const value=Math.max(-1,Math.min(1,dx/pointer.spacing));
   frame=requestAnimationFrame(()=>{frame=0;paint(value);});
  });
  stage.addEventListener('pointerup',event=>{
   if(!pointer||event.pointerId!==pointer.id)return;
   if(!pointer.horizontal){pointer=null;return;}
   const dx=event.clientX-pointer.x;
   const velocity=performance.now()-pointer.time<90?pointer.velocity:0;
   const far=Math.abs(dx)>Math.max(45,Math.min(90,pointer.spacing*.24));
   const flick=Math.abs(dx)>14&&Math.abs(velocity)>.45&&dx*velocity>0;
   paint(Math.max(-1,Math.min(1,dx/pointer.spacing)));
   settle(far||flick?(dx<0?1:-1):0);
  });
  for(const type of ['pointercancel','lostpointercapture'])stage.addEventListener(type,event=>{
   if(pointer?.id!==event.pointerId)return;
   if(pointer.horizontal)settle(0);else pointer=null;
  });
  stage.addEventListener('dragstart',event=>event.preventDefault());
 },
 tap:null,
 isFull(player=Shots.player()){const card=player?.closest('.watch-card');return !!card&&(document.fullscreenElement===card||Shots.expanded?.card===card)},
 clearTap(){if(Shots.tap)clearTimeout(Shots.tap.timer);Shots.tap=null},
 tapVideo(event,player){
  if(!Shots.isFull(player)||event.detail===0){Shots.clearTap();Shots.toggle();return;}
  const rect=player.getBoundingClientRect(),side=event.clientX<rect.left+rect.width/2?-1:1,previous=Shots.tap;
  Shots.clearTap();
  if(previous&&previous.player===player&&previous.side===side&&performance.now()-previous.at<=300){Shots.seekBy(side*10);return;}
  Shots.tap={player,side,at:performance.now(),timer:setTimeout(()=>{Shots.tap=null;if(player===Shots.player()&&Shots.isFull(player))Shots.toggle()},300)};
 },
 seekBy(seconds){
  const player=Shots.player();if(!player||!Number.isFinite(player.duration)||player.duration<=0)return;
  const target=Math.max(0,Math.min(Math.max(0,player.duration-.05),player.currentTime+seconds));
  delete player.dataset.start;
  if(player._hls?.levels?.length&&player.readyState<2)player._hls.startLoad(target);
  player.currentTime=target;
  const card=player.closest('.watch-card');let feedback=card.querySelector('.watch-seek-feedback');
  if(!feedback){feedback=document.createElement('span');feedback.className='watch-seek-feedback';feedback.setAttribute('role','status');card.append(feedback)}
  clearTimeout(feedback._hide);feedback.dataset.side=seconds<0?'left':'right';feedback.textContent=seconds<0?'↶ 10 seconds':'10 seconds ↷';feedback.hidden=false;
  feedback._hide=setTimeout(()=>{feedback.hidden=true},650);
 },
 expanded:null,fullAttempt:0,
 fullControls(){
  if(!Shots.isFull())Shots.clearTap();
  document.querySelectorAll('[data-watch-fullscreen]').forEach(button=>{
   const card=button.closest('.watch-card'),active=document.fullscreenElement===card||Shots.expanded?.card===card||!!card.querySelector('video')?.webkitDisplayingFullscreen;
   button.setAttribute('aria-label',active?'Exit fullscreen':'Enter fullscreen');button.title=active?'Exit fullscreen':'Fullscreen';button.setAttribute('aria-pressed',String(active));
  });
 },
 expand(card){
  if(Shots.expanded)return;
  const anchor=document.createComment('inline video'),box=document.createElement('dialog');
  card.before(anchor);box.className='watch-fullview';box.setAttribute('aria-label','News video full view');
  document.body.append(box);box.append(card);card.classList.add('watch-expanded');
  Shots.expanded={card,anchor,box,overflow:document.body.style.overflow};document.body.style.overflow='hidden';
  box.addEventListener('cancel',event=>{event.preventDefault();Shots.closeExpanded()});
  box.addEventListener('close',()=>Shots.closeExpanded());
  if(box.showModal)box.showModal();else box.setAttribute('open','');
  Shots.intersecting=true;Shots.fullControls();card.querySelector('[data-watch-fullscreen]').focus({preventScroll:true});
 },
 closeExpanded(){
  Shots.clearTap();Shots.fullAttempt++;const state=Shots.expanded;if(!state)return;Shots.expanded=null;
  state.card.classList.remove('watch-expanded');state.anchor.replaceWith(state.card);
  document.body.style.overflow=state.overflow;if(state.box.open&&state.box.close)state.box.close();state.box.remove();
  Shots.fullControls();state.card.querySelector('[data-watch-fullscreen]')?.focus({preventScroll:true});
 },
 async fullscreen(){
  const player=Shots.player(),card=player?.closest('.watch-card');if(!player||!card)return;
  if(Shots.expanded){Shots.closeExpanded();return;}
  if(document.fullscreenElement){await document.exitFullscreen();return;}
  if(player.webkitDisplayingFullscreen){player.webkitExitFullscreen?.();return;}
  const preview=player.dataset.mode==='preview';
  Shots.muted=false;Shots.userPaused=false;Shots.visible=true;Shots.intersecting=true;
  player.muted=false;player.loop=false;
  Shots.source(player,true,preview?0:null);Shots.resume();Shots.controls();
  const attempt=++Shots.fullAttempt;
  setTimeout(()=>{if(Shots.fullAttempt===attempt&&player===Shots.player()&&Shots.visible&&!document.fullscreenElement&&!player.webkitDisplayingFullscreen&&!Shots.expanded){Shots.expand(card);Shots.resume();}},900);
  // iPhone may expose no element API, or reject native video fullscreen while
  // metadata is loading. Keep a usable black full-view player in either case.
  if(card.requestFullscreen&&document.fullscreenEnabled!==false){
   try{await card.requestFullscreen();Shots.fullControls();return;}catch{}
  }
  // The shared full-view fallback retains custom tap controls on iPhone.
  Shots.expand(card);Shots.resume();Shots.controls();
 },
 player(){return document.querySelector(`[data-watch-video="${Shots.active}"]`)},
 controls(){
  const host=$("shots"),player=Shots.player();if(!player)return;
  document.querySelectorAll('[data-watch-card]').forEach(card=>{card.dataset.muted=String(Shots.muted);card.dataset.paused=String(player.paused);card.dataset.started=String(player.dataset.mode==='full');});
  document.querySelectorAll('[data-watch-toggle]').forEach(button=>{if(button.tagName!=='VIDEO')button.textContent=player.paused?'▶':'Ⅱ';button.setAttribute('aria-label',(player.paused?'Play':'Pause')+' video');});
  document.querySelectorAll('[data-watch-sound]').forEach(button=>{button.setAttribute('aria-pressed',String(!Shots.muted));button.setAttribute('aria-label',Shots.muted?(player.dataset.mode==='preview'?'Play from the beginning with sound':'Unmute video'):'Mute video');});
  const status=host.querySelector('.watch-status');if(status)status.textContent=(player.paused?'Paused':'Auto-playing')+' · '+(Shots.muted?'sound off':'sound on');
 },
 select(index,{autoplay=true,start=null}={}){
  Shots.cancelSwipe?.();
  const videos=Shots.videos();if(!videos.length)return;
  Shots.clearTap();
  const next=(index+videos.length)%videos.length;
  if(next!==Shots.active&&document.fullscreenElement?.matches('.watch-card'))document.exitFullscreen().catch(()=>{});
  if(next!==Shots.active)Shots.closeExpanded();
  Shots.active=next;
  const host=$("shots"),player=Shots.player();Shots.stop(player);
  // Keep already-fetched previews and playback buffers when changing cards.
  // Only an explicit play/sound action promotes a preview to a full movie.
  host.querySelectorAll('[data-watch-card]').forEach((card,i)=>{let offset=(i-Shots.active+videos.length)%videos.length;if(offset>videos.length/2)offset-=videos.length;card.style.setProperty('--offset',offset);card.dataset.position=String(offset);card.setAttribute('aria-hidden',String(offset!==0));card.querySelectorAll('video,button:not(.watch-cover)').forEach(control=>control.tabIndex=offset===0?0:-1);});
  host.querySelectorAll('.watch-dots button').forEach((dot,i)=>dot.setAttribute('aria-current',String(i===Shots.active)));
  host.querySelector('[data-watch-title]').textContent=videos[Shots.active].title;
  host.querySelector('[data-watch-count]').textContent=String(Shots.active+1).padStart(2,'0')+' / '+String(videos.length).padStart(2,'0')+' · '+videos[Shots.active].chapters.length+' STORIES';
  host.querySelector('[data-shot-text]').dataset.shotText=Shots.active;
  if(start!==null||!Shots.muted)Shots.source(player,true,start);
  player.muted=Shots.muted;player.loop=player.dataset.mode==='preview'||Shots.muted;
  if(start!==null){if(player.readyState)player.currentTime=start;else player.dataset.start=start;}
  if(autoplay)Shots.resume();Shots.controls();
 },
 restart(){
  const player=Shots.player();if(!player)return;
  Shots.userPaused=false;Shots.source(player,true,0);player.loop=Shots.muted;Shots.resume();Shots.controls();
 },
 canPlay(player){
  return player===Shots.player()&&Shots.visible&&Shots.intersecting&&!Shots.userPaused&&!document.hidden&&READER_ID===null&&$("ov").hidden;
 },
 clearStall(player){
  clearTimeout(player._stallTimer);player._stallTimer=null;
  player.closest('.watch-card').querySelector('.watch-loading').hidden=true;
 },
 watchStall(player){
  // A stalled download can still be playing from the buffer.
  if(player._stallTimer||player.paused||player.readyState>=3||!Shots.canPlay(player))return;
  if(!player.closest('.watch-card').querySelector('.shot-error').hidden)return;
  player._stallAt=player.currentTime;
  player.closest('.watch-card').querySelector('.watch-loading').hidden=false;
  const timeout=player.dataset.fullSource?(player.readyState?6000:4000):8000;
  player._stallTimer=setTimeout(()=>{
   Shots.clearStall(player);
   if(!player.paused&&Shots.canPlay(player)&&player.readyState<3)Shots.failed(player);
  },timeout);
 },
 failed(player){
  Shots.clearStall(player);
  if(player.dataset.fullSource){
   // Switch once to the fast-start MP4 at the same position, even on native HLS.
   const at=Number(player.dataset.start??player.currentTime);
   const hls=player._hls;player._hls=null;hls?.destroy();
   delete player.dataset.fullSource;delete player.dataset.hls;
   player.dataset.start=at;
   if(Shots.canPlay(player)){Shots.source(player,true,at);Shots.resume();}
   else {player.removeAttribute('src');player.load();}
   return;
  }
  // A failed preview or MP4 should always offer a way back into the player.
  // Leave slow but viable transfers running. Playback hides the retry button.
  player.closest('.watch-card').querySelector('.shot-error').hidden=false;
 },
 retry(){
  const player=Shots.player();if(!player)return;
  const preview=player.dataset.mode==='preview',at=preview?0:Number(player.dataset.start??player.currentTime);
  const hls=Shots.videos()[Shots.active].hls;
  if(hls)player.dataset.hls=hls;
  if(preview){Shots.muted=false;player.muted=false;player.loop=false;}
  Shots.userPaused=false;
  Shots.clearStall(player);player.removeAttribute('src');
  Shots.source(player,true,at);Shots.resume();Shots.controls();
 },
 playlist(player){
  if(player._hls)return player._hls;
  if(!player.dataset.hls||!window.Hls?.isSupported())return null;
  const hls=player._hls=new Hls({enableWorker:true,autoStartLoad:false,startLevel:0,maxBufferLength:20,
   maxMaxBufferLength:40,backBufferLength:30,maxBufferSize:20000000,
   abrEwmaDefaultEstimate:350000,capLevelToPlayerSize:true});
  hls.on(Hls.Events.ERROR,(_event,data)=>{
   if(!data.fatal||player._hls!==hls)return;
   if(player.dataset.fullSource)Shots.failed(player);
   else {player._hls=null;hls.destroy();}
  });
  hls.on(Hls.Events.MANIFEST_PARSED,()=>{
   if(player._hls===hls&&player.dataset.fullSource&&!player.paused&&Shots.canPlay(player))Shots.loadSegments(player);
  });
  hls.loadSource(player.dataset.hls);
  return hls;
 },
 loadSegments(player){
  const hls=player._hls;
  if(!player.dataset.fullSource||!hls?.levels?.length)return;
  if(!hls.loadingEnabled)hls.startLoad(Number(player.dataset.start??0));
  else hls.resumeBuffering();
 },
 adaptive(player,start){
  if(player.dataset.fullSource===player.dataset.hls){
   if(start!==null){if(player.readyState)player.currentTime=start;else player.dataset.start=start;}
   return true;
  }
  const hls=Shots.playlist(player);
  if(!hls&&!player.canPlayType('application/vnd.apple.mpegurl'))return false;
  player.dataset.mode='full';player.dataset.fullSource=player.dataset.hls;
  player.dataset.start=start??0;
  if(hls)hls.attachMedia(player);
  else {player.src=player.dataset.hls;player.preload='auto';player.load();}
  return true;
 },
 source(player,full,start=null){
  const url=full?player.dataset.src:player.dataset.preview||player.dataset.src;
  if(!url)return;
  if(full&&player.dataset.mode!=='full')Shots.clearStall(player);
  player.closest('.watch-card').querySelector('.shot-error').hidden=true;
  if(full&&player.dataset.hls&&Shots.adaptive(player,start))return;
  if(player.error||player.getAttribute('src')!==url){
   if(start!==null)player.dataset.start=start;
   player.dataset.mode=full?'full':player.dataset.preview?'preview':'full';
   player.preload='auto';player.src=url;player.load();
  }else if(start!==null){if(player.readyState)player.currentTime=start;else player.dataset.start=start;}
 },
 resume(){
  const player=Shots.player();if(!player||!Shots.canPlay(player))return;
  if(player.error)return;
  Radio.pause();
  if(!player.hasAttribute("src")&&!player.dataset.fullSource)Shots.source(player,player.dataset.mode==='full'||!Shots.muted);
  Shots.loadSegments(player);
  player.play().catch(()=>{if(player.paused)Shots.clearStall(player);Shots.controls();});
  Shots.watchStall(player);
 },
 toggle(){const player=Shots.player();if(!player)return;if(player.error){Shots.retry();return;}if(player.dataset.mode==='preview'){Shots.muted=false;player.muted=false;player.loop=false;Shots.userPaused=false;Shots.source(player,true,0);Shots.resume();}else{Shots.userPaused=!player.paused;if(player.paused)Shots.resume();else player.pause();}Shots.controls();},
 enter(){Shots.visible=true;Shots.select(Shots.active);},
 leave(){Shots.closeExpanded();Shots.visible=false;Shots.stop();},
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
  if(!target.matches('video[data-watch-toggle]'))Shots.clearTap();
  if(target.closest('[data-watch-continue]')){const host=$("shots"),next=$$('#pages #lead,#pages .card,#pages .inbrief li[data-id]').find(el=>!el.contains(host)&&(host.compareDocumentPosition(el)&Node.DOCUMENT_POSITION_FOLLOWING));Shots.stop();if(next)scrollTo({top:scrollY+next.getBoundingClientRect().top-$("appbar").offsetHeight-12,behavior:reduce?'instant':'smooth'});return true;}
  if(target.closest('#shots')&&Date.now()-Shots.swipedAt<350){event.preventDefault();return true;}
  if(target.closest('[data-watch-retry]')){Shots.retry();return true;}
  if(target.closest('[data-watch-restart]')){Shots.restart();return true;}
  if(target.closest('[data-watch-fullscreen]')){Shots.fullscreen();return true;}
  if(selected){Shots.userPaused=false;Shots.select(+selected.dataset.watchSelect);return true;}
  if(step){Shots.userPaused=false;Shots.select(Shots.active+ +step.dataset.watchStep);return true;}
  if(sound){Shots.muted=!Shots.muted;const player=Shots.player();if(player){player.muted=Shots.muted;player.loop=Shots.muted;if(!Shots.muted){Shots.userPaused=false;Shots.source(player,true,player.dataset.mode==='preview'?0:null);Shots.resume();}}Shots.controls();return true;}
  if(toggle){if(toggle.tagName==='VIDEO')Shots.tapVideo(event,toggle);else{Shots.clearTap();Shots.toggle();}return true;}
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
  // A queued play event from the previous card must not pause its successor.
  if(event.target.paused||event.target!==Shots.player())return;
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

// Keep the exit action accessible after either the button or Escape is used.
document.addEventListener('fullscreenchange',()=>Shots.fullControls());
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&Shots.expanded){event.preventDefault();event.stopImmediatePropagation();Shots.closeExpanded();}},true);

// Suppress native double-click actions only on our full-view tap surface.
document.addEventListener("dblclick",event=>{if(event.target.matches?.("video[data-watch-toggle]")&&Shots.isFull(event.target))event.preventDefault()});
