function map(s,t,x,y,w,h,focus,showLabels=true){
 ctx.save();ctx.beginPath();ctx.rect(x,y,w,h);ctx.clip();let u=ease((t-s.start)/1.2),from=s.prevFocus||[0,25,330];let f=[lerp(from[0],focus[0],u),lerp(from[1],focus[1],u),lerp(from[2],focus[2],u)];f[2]*=1-.045*clamp((t-s.start)/(s.end-s.start));let scale=w/(f[2]/360*4096),ox=x+w/2-(f[0]+180)/360*4096*scale,oy=y+h*.47+(tall?40:0)-(90-f[1])/180*2048*scale;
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
 const cityPins={trade:[{code:'CAN',lon:-75.6972,lat:45.4215,label:'OTTAWA',detail:'CANADA',flag:'🇨🇦'},{code:'IND',lon:77.209,lat:28.6139,label:'NEW DELHI',detail:'INDIA',flag:'🇮🇳'}],ev:[{code:'CHN',lon:104,lat:35,label:'CHINA',detail:'NATIONAL REGISTRATIONS',flag:'🇨🇳',countryData:true}],furiosa:[{code:'KOR',lon:126.978,lat:37.5665,label:'SEOUL',detail:'SOUTH KOREA',flag:'🇰🇷'}],openai:[{code:'CHN',lon:121.4737,lat:31.2304,label:'SHANGHAI',detail:'CHINA · SUPPLY-CHAIN UNIT',flag:'🇨🇳',word:'shanghai'}],nvidia:[{code:'USA',lon:-121.95,lat:37.35,label:'SANTA CLARA',detail:'NVIDIA · COMPANY HQ',flag:'🇺🇸'}]};
 const list=cityPins[s.slug]||[];
 // The sole bilateral story has a clearly labelled schematic link, not a physical shipment path.
 if(s.slug==='trade'&&t>s.link_start){let [ax,ay]=proj(list[0].lon,list[0].lat),[bx,by]=proj(list[1].lon,list[1].lat),cx=(ax+bx)/2,cy=Math.min(ay,by)-Math.min(100,Math.abs(bx-ax)*.17),elapsed=t-s.link_start,draw=ease(elapsed/1.25);
  const q=k=>[(1-k)*(1-k)*ax+2*(1-k)*k*cx+k*k*bx,(1-k)*(1-k)*ay+2*(1-k)*k*cy+k*k*by];
  ctx.save();ctx.strokeStyle='#ffb58d88';ctx.lineWidth=1.2;ctx.beginPath();for(let i=0;i<=80*draw;i++){let [px,py]=q(i/80);i?ctx.lineTo(px,py):ctx.moveTo(px,py)}ctx.stroke();ctx.strokeStyle='#ffd2a9';ctx.setLineDash([6,7]);ctx.lineDashOffset=-elapsed*19;ctx.lineWidth=1.7;ctx.beginPath();for(let i=0;i<=80*draw;i++){let [px,py]=q(i/80);i?ctx.lineTo(px,py):ctx.moveTo(px,py)}ctx.stroke();ctx.setLineDash([]);
  if(draw>.99){for(let k=0;k<2;k++){let z=(elapsed*.23+k*.5)%1,[px,py]=q(k?1-z:z);ctx.fillStyle='#ffebd0';ctx.shadowColor='#ff936c';ctx.shadowBlur=11;ctx.beginPath();ctx.arc(px,py,3.1,0,7);ctx.fill()}ctx.shadowBlur=0;let [mx,my]=q(.5),label=tall?'TRADE TALKS · TWO-WAY LINK':'BILATERAL TRADE · SCHEMATIC LINK';font(tall?10:9,500,'Mono');let ww=ctx.measureText(label).width;rect(mx-ww/2-8,my+17,ww+16,22,'#071721ed',3);text(label,mx-ww/2,my+23,tall?10:9,'#ffd2b2',500,'Mono')}
  ctx.restore();
 }
 if(showLabels)for(const pin of list){let at=pin.word?(s.words.find(z=>z.word.toLowerCase().replace(/[^a-z]/g,'')===pin.word)?.start??activeAt(s,pin.code)):activeAt(s,pin.code);let age=t-at;if(age<0)continue;let [px,py]=proj(pin.lon,pin.lat);if(px<x+12||px>x+w-12||py<y+24||py>y+h-24)continue;let vis=ease(age/.45),pulse=(age%2.5)/2.5;
  ctx.save();ctx.globalAlpha=vis;for(let ring=0;ring<2;ring++){let z=(pulse+ring*.5)%1;ctx.strokeStyle=`rgba(255,143,117,${(1-z)*(.45+spokenPulse*.3)})`;ctx.lineWidth=1.3;ctx.beginPath();ctx.arc(px,py,9+z*(24+spokenPulse*6),0,7);ctx.stroke()}
  if(pin.countryData){ctx.fillStyle='#ffd6b6';ctx.beginPath();ctx.arc(px,py,5,0,7);ctx.fill()}
  else{ctx.shadowColor='#ff9276';ctx.shadowBlur=10+spokenPulse*12;ctx.fillStyle='#ff735f';ctx.strokeStyle='#ffe5d6';ctx.lineWidth=1.5;ctx.beginPath();ctx.moveTo(px,py);ctx.bezierCurveTo(px-3,py-6,px-10,py-11,px-10,py-17);ctx.arc(px,py-17,10,Math.PI,0);ctx.bezierCurveTo(px+10,py-11,px+3,py-6,px,py);ctx.fill();ctx.stroke();ctx.shadowBlur=0;ctx.fillStyle='#fff6ec';ctx.beginPath();ctx.arc(px,py-17,3.4,0,7);ctx.fill()}
  let size=tall?13:11; font(size,600,'Mono');let ww=Math.max(ctx.measureText(pin.label).width,(()=>{font(tall?9:8,500,'Mono');return ctx.measureText(pin.detail).width})())+45;let safeRight=tall?x+w-8:Math.min(x+w-8,720);let lx=px+16;if(lx+ww>safeRight)lx=px-ww-16;lx=clamp(lx,x+8,safeRight-ww);let ly=clamp(py-21,y+8,y+h-46);rect(lx,ly,ww,43,'#061823ed',4);ctx.strokeStyle='#ffb28b55';ctx.lineWidth=.7;ctx.strokeRect(lx,ly,ww,43);text(pin.flag,lx+7,ly+6,21,'#fff',400,"'Apple Color Emoji'");text(pin.label,lx+36,ly+7,size,'#fff5e9',600,'Mono');text(pin.detail,lx+36,ly+25,tall?9:8,'#b8cbd1',500,'Mono');ctx.restore();
 }
 ctx.restore();
}

