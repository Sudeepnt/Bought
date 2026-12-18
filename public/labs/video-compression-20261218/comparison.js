'use strict';
const $=id=>document.getElementById(id),mb=n=>(n/1e6).toFixed(1)+' MB',clock=n=>Math.floor(n/60)+':'+String(Math.floor(n%60)).padStart(2,'0');
let manifest,quality='1080p';
const sides=['original','compressed'],state={};
function info(side){return side==='original'?manifest.original:manifest.versions[quality]}
function message(side,text){$('state-'+side).textContent=text}
function reset(side){
 const video=$(side);video.pause();video.removeAttribute('src');video.load();video.parentElement.classList.remove('loaded');
 if(state[side]?.wait)clearTimeout(state[side].wait);
 state[side]={start:0,first:0,stalls:0,seeking:false,wait:0};
 document.querySelector(`[data-first="${side}"]`).textContent='Not played';
 document.querySelector(`[data-stalls="${side}"]`).textContent='0';
 document.querySelector(`[data-buffer="${side}"]`).textContent='—';
 document.querySelector(`.play[data-play="${side}"]`).textContent='▶ Play '+(side==='original'?'original':'compressed');
 message(side,'Ready when you are.');
}
function load(side){
 const video=$(side);
 if(!video.hasAttribute('src')){
  // A fresh URL makes initial loading tests comparable despite an earlier visit.
  const url=new URL(info(side).url,location.href);url.searchParams.set('trial',Date.now()+'-'+side);
  video.src=url.href;video.load();video.parentElement.classList.add('loaded');
 }
 return video;
}
function choose(key){
 quality=key;
 document.querySelectorAll('[data-quality]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.quality===key)));
 const v=manifest.versions[key];
 $('optimized-label').textContent=v.label;$('optimized-size').textContent=mb(v.bytes);
 $('optimized-resolution').textContent=v.width+' × '+v.height;
 $('saving').textContent=v.reduction_pct+'%';$('right-title').textContent=v.label;
 $('right-size').textContent=mb(v.bytes);reset('compressed');
}
async function play(side){
 const video=$(side),s=state[side];
 if(!video.paused){video.pause();return;}
 $(sides.find(other=>other!==side)).pause();
 if(!s.first&&!s.start)s.start=performance.now();
 if(video.error){video.removeAttribute('src');}
 load(side);if(video.ended)video.currentTime=0;
 message(side,'Loading video…');
 try{await video.play()}catch(error){message(side,error.name==='AbortError'?'Playback paused.':'Could not start. Use the video’s Play button or try again.');}
}
function attach(side){
 const video=$(side);
 video.addEventListener('play',()=>{
  $(sides.find(other=>other!==side)).pause();
  const s=state[side];if(!s.first&&!s.start)s.start=performance.now();
 });
 video.addEventListener('playing',()=>{
  const s=state[side];clearTimeout(s.wait);
  if(!s.first&&s.start){s.first=performance.now()-s.start;document.querySelector(`[data-first="${side}"]`).textContent=(s.first/1000).toFixed(2)+' s';}
  message(side,'Playing.');document.querySelector(`.play[data-play="${side}"]`).textContent='Ⅱ Pause';
 });
 video.addEventListener('waiting',()=>{
  const s=state[side];clearTimeout(s.wait);
  if(s.first&&!s.seeking)s.wait=setTimeout(()=>{if(state[side]===s&&!video.paused&&video.readyState<3){s.stalls++;document.querySelector(`[data-stalls="${side}"]`).textContent=s.stalls;message(side,'Buffering…');}},250);
 });
 video.addEventListener('pause',()=>{clearTimeout(state[side].wait);if(video.hasAttribute('src')){message(side,video.ended?'Finished.':'Paused.');document.querySelector(`.play[data-play="${side}"]`).textContent=video.ended?'↻ Replay':'▶ Resume';}});
 video.addEventListener('ended',()=>{message(side,'Finished.');document.querySelector(`.play[data-play="${side}"]`).textContent='↻ Replay';});
 video.addEventListener('seeking',()=>{state[side].seeking=true;clearTimeout(state[side].wait)});
 video.addEventListener('seeked',()=>{state[side].seeking=false});
 video.addEventListener('error',()=>{if(video.hasAttribute('src'))message(side,'Video could not load. Press Play to retry.');});
}
document.querySelectorAll('[data-quality]').forEach(button=>button.addEventListener('click',()=>{if(manifest)choose(button.dataset.quality)}));
document.querySelectorAll('[data-play]').forEach(button=>button.addEventListener('click',()=>{if(manifest)play(button.dataset.play)}));
$('frame-time').addEventListener('input',()=>{$('frame-label').textContent=clock(+$('frame-time').value)});
$('same-frame').addEventListener('click',async()=>{
 if(!manifest)return;
 const button=$('same-frame');button.disabled=true;button.textContent='Loading matching frames…';
 try{
  await Promise.all(sides.map(async side=>{
   const v=load(side);v.pause();
   if(v.readyState<1)await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(new Error('Timed out')),30000);v.addEventListener('loadedmetadata',()=>{clearTimeout(timer);resolve()},{once:true});v.addEventListener('error',()=>{clearTimeout(timer);reject(new Error('Video failed'))},{once:true});});
   const target=Math.min(+$('frame-time').value,v.duration-.1);
   if(Math.abs(v.currentTime-target)>.05||v.readyState<2)await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(new Error('Timed out seeking')),30000);
    v.addEventListener('seeked',()=>{clearTimeout(timer);resolve()},{once:true});v.currentTime=target;
   });
   message(side,'Paused at '+clock(v.currentTime)+' — compare fine details.');
  }));
 }catch{for(const side of sides)message(side,'Frame is taking too long to load. Try Play first.');}
 finally{button.disabled=false;button.textContent='Show same frame';}
});
setInterval(()=>{
 for(const side of sides){const v=$(side);let ahead=0;for(let i=0;i<v.buffered.length;i++)if(v.currentTime>=v.buffered.start(i)&&v.currentTime<=v.buffered.end(i))ahead=v.buffered.end(i)-v.currentTime;document.querySelector(`[data-buffer="${side}"]`).textContent=v.hasAttribute('src')?ahead.toFixed(1)+' s':'—';}
},500);
fetch('comparison.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw new Error('Manifest unavailable');return r.json()}).then(data=>{
 manifest=data;quality=data.default;
 $('original-size').textContent=mb(data.original.bytes);$('left-size').textContent=mb(data.original.bytes);
 $('frame-time').max=Math.floor(data.original.duration-1);
 for(const side of sides){reset(side);$(side).poster=data.poster;attach(side)}
 choose(quality);
}).catch(()=>{$('page-error').hidden=false;$('page-error').textContent='The comparison is still being prepared. Please refresh in a moment.';});
