const canvas=document.getElementById('c'),ctx=canvas.getContext('2d');ctx.scale(1.5,1.5);
let data=window.__timeline,world=window.__world,images={};
const ink='#f3f0e7',muted='#a9bdc4',accent='#ffad83';
function text(s,x,y,size,color=ink,family='Sans'){ctx.fillStyle=color;ctx.font=size+'px '+family;ctx.textBaseline='top';ctx.fillText(s,x,y)}
function rect(x,y,w,h,c,r=0){ctx.fillStyle=c;ctx.beginPath();ctx.roundRect(x,y,w,h,r);ctx.fill()}
function wrap(s,w,size,family='Sans'){ctx.font=size+'px '+family;let lines=[],line='';for(const word of s.split(' ')){let next=line?line+' '+word:word;if(ctx.measureText(next).width>w&&line){lines.push(line);line=word}else line=next}if(line)lines.push(line);return lines}
function block(s,x,y,w,h,size,color=ink,family='Sans'){while(wrap(s,w,size,family).length*size*1.2>h)size--;wrap(s,w,size,family).forEach((l,i)=>text(l,x,y+i*size*1.2,size,color,family))}
function globe(s,t){
 const locations={USA:[-98,38],CHN:[104,35],GBR:[-2,54],AUS:[134,-25],JPN:[138,37]};
 let focus=s.focus||[15,20];
 if(s.country?.length>1){const other=locations[s.country[1]],u=Math.max(0,Math.min(1,((t-s.start)/(s.end-s.start)-.3)/.45));const eased=u*u*(3-2*u);focus=[focus[0]+(other[0]-focus[0])*eased,focus[1]+(other[1]-focus[1])*eased]}
 const cx=540,cy=832,r=126,rad=Math.PI/180,lon0=focus[0]*rad,lat0=focus[1]*rad;
 ctx.save();ctx.beginPath();ctx.arc(cx,cy,r,0,Math.PI*2);ctx.fillStyle='#102f42';ctx.fill();ctx.clip();
 function project(lon,lat){let d=lon*rad-lon0,p=lat*rad,z=Math.sin(lat0)*Math.sin(p)+Math.cos(lat0)*Math.cos(p)*Math.cos(d);return [cx+r*Math.cos(p)*Math.sin(d),cy-r*(Math.cos(lat0)*Math.sin(p)-Math.sin(lat0)*Math.cos(p)*Math.cos(d)),z]}
 for(const f of world){ctx.beginPath();for(const poly of f.polygons)for(const ring of poly){let drawing=false;for(const [lon,lat] of ring){let [x,y,z]=project(lon,lat);if(z<0){drawing=false;continue}if(drawing)ctx.lineTo(x,y);else ctx.moveTo(x,y);drawing=true}}
 const on=s.country?.includes(f.code)&&t>s.start+.4;ctx.fillStyle=on?'#ffad83':'#315664';ctx.fill('evenodd');ctx.strokeStyle=on?'#ffe0b9':'#73929a';ctx.lineWidth=on?1.3:.35;ctx.stroke()}
 ctx.restore();ctx.strokeStyle='#a9bdc466';ctx.lineWidth=1;ctx.beginPath();ctx.arc(cx,cy,r,0,Math.PI*2);ctx.stroke();
}
function caption(s,t){
 let index=s.words.findIndex(w=>t>=w.start&&t<w.end);
 if(index<0)index=s.words.findLastIndex(w=>t>=w.start&&t<w.end+.25);
 if(index<0)return;
 const start=Math.floor(index/5)*5,words=s.words.slice(start,start+5);
 rect(54,1040,594,140,'#f3f0e7',12);
 const lines=wrap(words.map(w=>w.word).join(' '),550,36);let k=0;
 for(let row=0;row<lines.length;row++){let line=lines[row];ctx.font='36px Sans';let x=(720-ctx.measureText(line).width)/2;for(const word of line.split(' ')){let active=start+k++===index;text(word,x,1060+row*45,36,active?'#a23d25':'#122b37');x+=ctx.measureText(word+' ').width}}
}
window.draw=t=>{
 const s=data.chunks.findLast(c=>c.start<=t)||data.chunks[0],intro=s.slug==='intro';
 rect(0,0,720,1280,'#071721');
 text('Bought.',36,58,58,ink,'Editorial');text('ARCHIVE · 10 DEC 2026',36,132,18,accent);
 block(data.title,36,166,648,80,31,muted);
 if(intro){
  block(s.text,36,303,648,280,58,ink,'Editorial');
  globe({focus:[18,24],country:[],start:0},t);
  text('FORMAT PREVIEW',36,900,22,accent);
 }else{
  const n=data.chunks.indexOf(s);
  text(String(n).padStart(2,'0')+' / 10',36,264,22,accent);
  block(s.headline,36,310,648,220,45,ink,'Editorial');
  if(images[s.slug]){
   const im=images[s.slug],x=36,y=565,w=648,h=320;
   ctx.save();ctx.beginPath();ctx.roundRect(x,y,w,h,10);ctx.clip();let scale=Math.max(w/im.width,h/im.height)*(1+.025*(t-s.start)/(s.end-s.start));ctx.drawImage(im,x+(w-im.width*scale)/2,y+(h-im.height*scale)/2,im.width*scale,im.height*scale);ctx.restore();
  }else{
   rect(36,565,648,320,'#15303d',10);
   block(s.dek,60,595,310,235,26,ink);
  }
  rect(390,680,294,300,'#071721',10);globe(s,t);
  block(s.label,36,921,348,70,25,accent);
  block(s.publisher,36,1000,648,36,19,muted);
 }
 caption(s,t);
 text('Archive format review · source links in newspaper',36,1225,17,muted);
 const progress=t/data.duration;rect(36,1254,648,3,'#31505d');rect(36,1254,648*progress,3,accent);
};
window.ready=(async()=>{
 await Promise.all(['Sans','Editorial'].map(f=>document.fonts.load('30px '+f)));
 for(const s of data.chunks){if(!s.photo)continue;const im=new Image();im.src='../three-roundups/images/'+s.slug+'.jpg';await im.decode();images[s.slug]=im}
 draw(0);
})();
