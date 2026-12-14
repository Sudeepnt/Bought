const params=new URLSearchParams(location.search),theme=params.get('theme')||'atlas',tall=params.get('ratio')==='tall',W=tall?720:1280,H=tall?1280:720;
const canvas=document.getElementById('c');canvas.style.width=W+'px';canvas.style.height=H+'px';canvas.width=W*1.5;canvas.height=H*1.5;const ctx=canvas.getContext('2d');ctx.scale(1.5,1.5);
let data,world,images={},bases={},paths={};const dark=theme==='atlas',ink=dark?'#f1f6f7':'#102d3a',muted=dark?'#a9bdc4':'#5c747a',accent=dark?'#fa705a':'#137d7a',paper='#f2eddf';
const clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x)),ease=x=>{x=clamp(x);return x*x*(3-2*x)},lerp=(a,b,u)=>a+(b-a)*u;
function font(s,weight=500,family='Sans'){ctx.font=`${weight} ${s}px ${family}`;ctx.textBaseline='top'}
function text(s,x,y,size=24,color=ink,weight=500,family='Sans'){font(size,weight,family);ctx.fillStyle=color;ctx.fillText(s,x,y)}
function rect(x,y,w,h,color,r=0){ctx.fillStyle=color;ctx.beginPath();ctx.roundRect(x,y,w,h,r);ctx.fill()}
function line(x,y,x2,y2,color,width=1){ctx.strokeStyle=color;ctx.lineWidth=width;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x2,y2);ctx.stroke()}
function wrap(s,w,size=24,family='Sans',weight=500){font(size,weight,family);let lines=[],l='';for(const word of s.split(' ')){let test=l?l+' '+word:word;if(ctx.measureText(test).width>w&&l){lines.push(l);l=word}else l=test}if(l)lines.push(l);return lines}
function wrapped(s,x,y,w,size,color=ink,family='Sans',weight=500,leading=1.2){let ls=wrap(s,w,size,family,weight);ls.forEach((l,i)=>text(l,x,y+i*size*leading,size,color,weight,family));return ls.length*size*leading}
function fit(s,x,y,w,h,size,color=ink,family='Sans',weight=500){while(wrap(s,w,size,family,weight).length*size*1.18>h&&size>15)size--;return wrapped(s,x,y,w,size,color,family,weight,1.18)}
function photo(img,x,y,w,h,u=0,contain=false){ctx.save();ctx.beginPath();ctx.roundRect(x,y,w,h,dark?12:2);ctx.clip();let z=contain?1:1.035+.055*clamp(u),scale=(contain?Math.min(w/img.width,h/img.height):Math.max(w/img.width,h/img.height))*z;let dw=img.width*scale,dh=img.height*scale;ctx.fillStyle='#0d2028';ctx.fillRect(x,y,w,h);ctx.drawImage(img,x+(w-dw)/2+Math.sin(u)*3,y+(h-dh)/2,dw,dh);ctx.restore()}
function buildPaths(){for(const f of world){const p=new Path2D();for(const poly of f.polygons)for(const ring of poly){if(!ring.length)continue;let prev=ring[0][0];for(let i=0;i<ring.length;i++){let [lon,lat]=ring[i];while(lon-prev>180)lon-=360;while(lon-prev< -180)lon+=360;let x=(lon+180)/360*4096,y=(90-lat)/180*2048;i?p.lineTo(x,y):p.moveTo(x,y);prev=lon}p.closePath()}paths[f.code]=p}
for(const kind of ['dark','paper']){let c=document.createElement('canvas');c.width=4096;c.height=2048;let g=c.getContext('2d');g.fillStyle=kind==='dark'?'#071f35':'#e5e8dd';g.fillRect(0,0,4096,2048);if(kind==='dark'&&images.earth){g.globalAlpha=.65;g.drawImage(images.earth,0,0,4096,2048);g.globalAlpha=1;g.fillStyle='#03192866';g.fillRect(0,0,4096,2048)}for(const f of world){if(kind==='paper'){g.fillStyle='#cbd5c9';g.fill(paths[f.code],'evenodd')}g.strokeStyle=kind==='dark'?'#b8d6cf55':'#9aaea0';g.lineWidth=kind==='dark'?.75:1;g.stroke(paths[f.code])}g.strokeStyle=kind==='dark'?'#b6ddf312':'#718f861b';g.lineWidth=.8;for(let lon=0;lon<=4096;lon+=4096/12){g.beginPath();g.moveTo(lon,0);g.lineTo(lon,2048);g.stroke()}for(let lat=0;lat<=2048;lat+=2048/6){g.beginPath();g.moveTo(0,lat);g.lineTo(4096,lat);g.stroke()}bases[kind]=c}}
function activeAt(s,code){let w=s.words.find(w=>({USA:['us','washington'],CHN:['chinese','china','chinas','beijing'],GBR:['uk'],JPN:['japanese'],AUS:['australian'],IND:['bengaluru']}[code]||[]).includes(w.word.toLowerCase().replace(/[^a-z]/g,'')));return w?.start??s.start+.18}
function map(s,t,x,y,w,h,focus,showLabels=true){
 ctx.save();ctx.beginPath();ctx.rect(x,y,w,h);ctx.clip();let u=ease((t-s.start)/.85),from=s.prevFocus||[0,25,330];let f=[lerp(from[0],focus[0],u),lerp(from[1],focus[1],u),lerp(from[2],focus[2],u)];f[2]*=1-.045*clamp((t-s.start)/(s.end-s.start));let scale=w/(f[2]/360*4096),ox=x+w/2-(f[0]+180)/360*4096*scale,oy=y+h*.47+(tall?40:0)-(90-f[1])/180*2048*scale;
 const proj=(lon,lat)=>[ox+(lon+180)/360*4096*scale,oy+(90-lat)/180*2048*scale];
 const pulseAt=()=>Math.max(0,...(s.map_pulses||[]).map(e=>{let d=t-e.start;return d>=0&&d<1.3?Math.sin(Math.PI*d/1.3):0}));let spokenPulse=pulseAt();
 ctx.save();ctx.translate(ox,oy);ctx.scale(scale,scale);ctx.drawImage(bases.dark,0,0);
 for(const code of s.country||[]){let age=t-activeAt(s,code),a=ease(age/.65);if(!a)continue;let activation=age<1.4?Math.sin(clamp(age/1.4)*Math.PI):0;
  ctx.save();ctx.clip(paths[code],'evenodd');ctx.fillStyle=`rgba(250,112,90,${a*(.28+spokenPulse*.09)})`;ctx.fillRect(0,0,4096,2048);
  // A restrained scan/hatch texture gives the country a visibly active surface.
  ctx.strokeStyle=`rgba(255,145,127,${.10+a*.12})`;ctx.lineWidth=.65/scale;let spacing=8/scale,offset=(t*6/scale)%spacing;ctx.beginPath();for(let yy=-spacing+offset;yy<2048;yy+=spacing){ctx.moveTo(0,yy);ctx.lineTo(4096,yy)}ctx.stroke();
  if(activation>0){let scanY=(1-clamp(age/1.4))*2048;ctx.fillStyle=`rgba(255,195,153,${activation*.1})`;ctx.fillRect(0,scanY,4096,14/scale)}ctx.restore();
  ctx.strokeStyle=`rgba(255,${Math.round(168+50*spokenPulse)},${Math.round(134+35*spokenPulse)},${a})`;ctx.lineWidth=(1.6+activation*1.2+spokenPulse*.9)/scale;ctx.shadowColor='#ff9c75';ctx.shadowBlur=(9+spokenPulse*12+activation*12)/scale;ctx.stroke(paths[code]);ctx.shadowBlur=0;
 }ctx.restore();
 if(oy>y){let edge=ctx.createLinearGradient(0,oy-1,0,oy+80);edge.addColorStop(0,'#071721');edge.addColorStop(1,'#07172100');ctx.fillStyle=edge;ctx.fillRect(x,oy-1,w,81)}
 const list=s.country.map(code=>{let [lon,lat,label]={KOR:[128,36,'SOUTH KOREA'],JPN:[138,37,'JAPAN'],GBR:[-2,54,'UK'],FRA:[2,46,'FRANCE'],BEL:[4,50,'BELGIUM'],AUS:[134,-25,'AUSTRALIA'],IND:[80,22,'INDIA'],USA:[-98,38,'USA'],CHN:[101,35,'CHINA']}[code];return {lon,lat,code,label,countryData:true,detail:'COUNTRY',flag:''}});
 if(showLabels)for(const pin of list){let at=pin.word?(s.words.find(z=>z.word.toLowerCase().replace(/[^a-z]/g,'')===pin.word)?.start??activeAt(s,pin.code)):activeAt(s,pin.code);let age=t-at;if(age<0)continue;let [px,py]=proj(pin.lon,pin.lat);if(px<x+12||px>x+w-12||py<y+24||py>y+h-24)continue;let vis=ease(age/.45),pulse=(age%2.5)/2.5;
  ctx.save();ctx.globalAlpha=vis;for(let ring=0;ring<2;ring++){let z=(pulse+ring*.5)%1;ctx.strokeStyle=`rgba(255,143,117,${(1-z)*(.45+spokenPulse*.3)})`;ctx.lineWidth=1.3;ctx.beginPath();ctx.arc(px,py,9+z*(24+spokenPulse*6),0,7);ctx.stroke()}
  if(pin.countryData){ctx.fillStyle='#ffd6b6';ctx.beginPath();ctx.arc(px,py,5,0,7);ctx.fill()}
  else{ctx.shadowColor='#ff9276';ctx.shadowBlur=10+spokenPulse*12;ctx.fillStyle='#ff735f';ctx.strokeStyle='#ffe5d6';ctx.lineWidth=1.5;ctx.beginPath();ctx.moveTo(px,py);ctx.bezierCurveTo(px-3,py-6,px-10,py-11,px-10,py-17);ctx.arc(px,py-17,10,Math.PI,0);ctx.bezierCurveTo(px+10,py-11,px+3,py-6,px,py);ctx.fill();ctx.stroke();ctx.shadowBlur=0;ctx.fillStyle='#fff6ec';ctx.beginPath();ctx.arc(px,py-17,3.4,0,7);ctx.fill()}
  let size=tall?13:11; font(size,600,'Mono');let ww=Math.max(ctx.measureText(pin.label).width,(()=>{font(tall?9:8,500,'Mono');return ctx.measureText(pin.detail).width})())+45;let safeRight=tall?x+w-8:Math.min(x+w-8,720);let lx=px+16;if(lx+ww>safeRight)lx=px-ww-16;lx=clamp(lx,x+8,safeRight-ww);let ly=clamp(py-21,y+8,y+h-46);rect(lx,ly,ww,43,'#061823ed',4);ctx.strokeStyle='#ffb28b55';ctx.lineWidth=.7;ctx.strokeRect(lx,ly,ww,43);text(pin.flag,lx+7,ly+6,21,'#fff',400,"'Apple Color Emoji'");text(pin.label,lx+36,ly+7,size,'#fff5e9',600,'Mono');text(pin.detail,lx+36,ly+25,tall?9:8,'#b8cbd1',500,'Mono');ctx.restore();
 }
 ctx.restore();
}

function caption(s,t,x,y,w,size){let words=s.words||[],idx=words.findIndex(z=>t>=z.start&&t<z.end);if(idx<0){idx=words.findLastIndex(z=>t>=z.start);if(idx<0)return;if(t>words[idx].end+.32)return}let groups=[],group=[];for(let i=0;i<words.length;i++){group.push(i);if(group.length>=5||/[.!?]$/.test(words[i].word)){groups.push(group);group=[]}}if(group.length)groups.push(group);let g=groups.find(g=>g.includes(idx));if(!g)return;let phrase=g.map(j=>words[j].word).join(' '),lines=wrap(phrase,w-48,size,'Sans',600),height=lines.length*size*1.2+26;rect(x,y,w,height,dark?'#06121ce8':'#113643',dark?12:2);let yy=y+13,captionWord=0;for(const l of lines){font(size,600);let tw=ctx.measureText(l).width;let xx=x+(w-tw)/2;let offset=0;for(const word of l.split(' ')){let wi=g[captionWord++];let active=wi===idx;text(word,xx+offset,yy,size,active?(dark?'#ffad83':'#ffd397'):'#f7f6ef',600);offset+=ctx.measureText(word+' ').width}yy+=size*1.2}}
function headline(s,x,y,w,h,t){ctx.save();ctx.globalAlpha=ease((t-s.start-.3)/.6);rect(x,y,w,h,'#f4f1e8',10);rect(x,y,w,38,'#0b1823',10);rect(x,y+25,w,13,'#0b1823');text(s.publisher.toUpperCase(),x+16,y+12,tall?13:12,'#f8f6ef',600,'Mono');text(s.date,x+w-108,y+13,11,'#c7d4d7',400,'Mono');
 let size=tall?25:24,available=h-69;while(wrap(s.headline,w-36,size,'Editorial',500).length*size*1.18>available&&size>15)size--;let lines=wrap(s.headline,w-36,size,'Editorial',500),cursor=0;
 for(let row=0;row<lines.length;row++){let l=lines[row],begin=s.headline.indexOf(l,cursor),last=begin+l.length,yy=y+52+row*size*1.18;cursor=last;font(size,500,'Editorial');const offset=n=>{n=clamp(n,0,l.length);let a=Math.floor(n);return ctx.measureText(l.slice(0,a)).width+(n-a)*ctx.measureText(l.slice(a,a+1)).width};
  for(const cue of s.headline_cues||[]){if(t<cue.start)continue;let done=clamp((t-cue.start)/Math.max(.12,cue.end-cue.start)),reveal=cue.first+(cue.last-cue.first)*ease(done),a=Math.max(begin,cue.first),b=Math.min(last,reveal);if(b<=a)continue;let xx=x+18+offset(a-begin),ww=offset(b-begin)-offset(a-begin);ctx.fillStyle=done<1?'#f29cafcc':'#f5b0bdab';ctx.fillRect(xx-1,yy+3,ww+2,size*1.04)}
  text(l,x+18,yy,size,'#17242a',500,'Editorial');
 }
 text('BOUGHT HEADLINE · SOURCE ABOVE',x+18,y+h-22,10,'#65716f',500,'Mono');ctx.restore()}

window.draw=t=>{
 const s=data.chunks.findLast(s=>s.start<=t),u=clamp((t-s.start)/(s.end-s.start));
 rect(0,0,W,H,'#071721');
 let cam=([lon,lat,size])=>[lon+size*.43,lat,size*1.97];
 map({...s,prevFocus:cam(s.prevFocus)},t,0,0,W,H,cam(s.focus));
 let g=ctx.createLinearGradient(0,0,W,0);g.addColorStop(0,'#06131b33');g.addColorStop(.52,'#06131b55');g.addColorStop(1,'#06131bfa');ctx.fillStyle=g;ctx.fillRect(0,0,W,H);
 text('Bought.',48,35,47,ink,550,'Editorial');text(data.title.toUpperCase(),245,56,14,muted,500,'Mono');text('ARCHIVE  /  10 DEC 2026',1006,55,13,muted,500,'Mono');
 text(String(s.number).padStart(2,'0')+' / 10',52,119,16,'#ffb18a',600,'Mono');
 fit(s.title,52,491,646,105,49,ink,'Editorial',550);
 headline(s,744,128,488,175,t);
 if(s.photo){
  photo(images[s.slug],744,319,488,275,u);
  const credit=s.publisher.toUpperCase()+'  /  ARCHIVE';
  font(11,500,'Mono');rect(756,562,ctx.measureText(credit).width+20,22,'#071820ed',3);text(credit,766,568,11,'#fff',500,'Mono')
 }else{
  rect(744,319,488,275,'#0b2137ea',10);text('IN BRIEF',768,350,14,accent,600,'Mono');fit(s.dek,768,390,440,170,26,ink)
 }
 caption(s,t,56,610,1168,27);text('MAP: NASA / GSFC · NATURAL EARTH',48,687,9,muted,400,'Mono');
 for(let i=0;i<10;i++){let x=48+119*i;rect(x,704,113,3,'#5b7b8366');rect(x,704,113*(i+1<s.number?1:i+1===s.number?u:0),3,accent)}
};
window.ready=(async()=>{
 for(const name of ['Sans','Editorial','Mono'])await document.fonts.load('500 24px '+name);
 data=window.__timeline;world=window.__world;
 async function load(key,file){const im=new Image();im.src=file;await im.decode();images[key]=im}
 await load('earth','assets/earth-wikimedia.jpg');
 let last=[0,20,220];for(let s of data.chunks){s.prevFocus=last;last=s.focus;if(s.photo)await load(s.slug,'images/'+s.slug+'.jpg')}
 buildPaths();window.draw(0)
})();
