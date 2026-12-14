/* Ten original, data-driven 2D editorial treatments. No map/globe renderer. */
const canvas=document.getElementById('c'),ctx=canvas.getContext('2d');ctx.scale(1.5,1.5);
const W=720,H=1280,theme=new URLSearchParams(location.search).get('theme')||'contact-sheet';
const THEMES=[
 ['contact-sheet','The Contact Sheet','#101213','#f1f0e8','#ff653d'],
 ['annotated-newspaper','The Annotated Newspaper','#f3ecda','#262821','#b6422b'],
 ['moving-news-strip','The Moving News Strip','#eeeae2','#172828','#f55b35'],
 ['split-screen','The Split Screen','#112d45','#f5f0e7','#f5b738'],
 ['evidence-folder','The Evidence Folder','#343f3b','#fbf4e3','#d56a42'],
 ['timeline-rail','The Timeline Rail','#e8eeeb','#153d3a','#d44d2f'],
 ['colour-stage','The Colour Stage','#174be2','#fff2d2','#ff794b'],
 ['news-ledger','The News Ledger','#f2f2e8','#123e35','#d7412c'],
 ['cause-effect-board','The Cause-and-Effect Board','#0e302f','#f5edda','#e9bd65'],
 ['broadcast-frame','The Broadcast Frame','#efe5cf','#212426','#b5412d']
];
const spec=THEMES.find(z=>z[0]===theme);if(!spec)throw Error('Unknown theme '+theme);
const [,themeName,bg,ink,accent]=spec,themeIndex=THEMES.indexOf(spec),dark=[0,3,4,6,8].includes(themeIndex),muted=dark?'#bac6c5':'#606c65';
let data,stories,images={},footage=[],frameTime=0;
const clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x)),ease=x=>{x=clamp(x);return 1-Math.pow(1-x,3)},mix=(a,b,u)=>a+(b-a)*u;
function rect(x,y,w,h,c,r=0){ctx.fillStyle=c;ctx.beginPath();ctx.roundRect(x,y,w,h,r);ctx.fill()}
function stroke(x,y,w,h,c,width=1,r=0){ctx.strokeStyle=c;ctx.lineWidth=width;ctx.beginPath();ctx.roundRect(x,y,w,h,r);ctx.stroke()}
function rule(x,y,x2,y2,c=muted,width=1){ctx.strokeStyle=c;ctx.lineWidth=width;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x2,y2);ctx.stroke()}
function font(size=24,weight=500,family='Sans'){ctx.font=`${weight} ${size}px ${family}`;ctx.textBaseline='top'}
function text(str,x,y,size=24,c=ink,weight=500,family='Sans'){font(size,weight,family);ctx.fillStyle=c;ctx.fillText(str,x,y)}
function wrap(str,w,size=24,weight=500,family='Sans'){font(size,weight,family);const ls=[];let l='';for(const z of String(str).split(' ')){let next=l?l+' '+z:z;if(ctx.measureText(next).width>w&&l){ls.push(l);l=z}else l=next}if(l)ls.push(l);return ls}
function block(str,x,y,w,size=36,c=ink,weight=500,family='Sans',leading=1.12){let ls=wrap(str,w,size,weight,family);ls.forEach((l,i)=>text(l,x,y+i*size*leading,size,c,weight,family));return ls.length*size*leading}
function fit(str,x,y,w,h,size=46,c=ink,weight=600,family='Sans'){while(wrap(str,w,size,weight,family).length*size*1.12>h&&size>16)size--;return block(str,x,y,w,size,c,weight,family)}
function label(str,x,y,c=muted,size=13){text(str,x,y,size,c,600,'Mono')}
function pill(str,x,y,c=accent,fill=dark?'#ffffff10':'#ffffff88'){font(12,600,'Mono');let w=ctx.measureText(str).width+22;rect(x,y,w,27,fill,14);text(str,x+11,y+7,12,c,600,'Mono');return w}
function circle(x,y,r,c){ctx.fillStyle=c;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill()}
function photo(im,x,y,w,h,u=0,r=0){if(!im)return;ctx.save();ctx.beginPath();ctx.roundRect(x,y,w,h,r);ctx.clip();const scale=Math.max(w/im.width,h/im.height)*(1.025+clamp(u)*.045),iw=im.width*scale,ih=im.height*scale;ctx.drawImage(im,x+(w-iw)*.5+(iw-w)*.08*Math.sin(u*2),y+(h-ih)*.44,iw,ih);ctx.restore()}
function currentMedia(s,t){let u=(t-s.start)/(s.end-s.start);if(s.slug==='furiosa'&&u>.57)return images['furiosa-racks'];if(s.slug==='nvidia'&&t-s.start>=5&&t-s.start<11)return footage[Math.min(143,Math.floor((t-s.start-5)*24))];return images[s.slug]}
function media(s,t,x,y,w,h,r=0){photo(currentMedia(s,t),x,y,w,h,(t-s.start)/(s.end-s.start),r);const official=s.slug==='nvidia'&&t-s.start>=5&&t-s.start<11;const credit=s.slug==='openai'?'REUTERS · FILE ILLUSTRATION, 3 DEC':official?'NVIDIA · OFFICIAL DEMO, 22–28s':s.slug==='ev'?'ELECTREK · ILLUSTRATIVE SOURCE PHOTO':s.slug==='furiosa'?'SRF · SOURCE PHOTOGRAPH':'AP / ITV · SOURCE PHOTOGRAPH';font(10,500,'Mono');const tw=Math.min(w-16,ctx.measureText(credit).width+16);rect(x+8,y+h-27,tw,20,'#101b1ee8',2);text(credit,x+15,y+h-22,10,'#f3f1e9',500,'Mono')}
function source(s,x,y,w,c=muted){fit(s.publisher+' · '+s.date,x,y,w,36,12,c,500,'Mono')}
function beat(s,t){return clamp(Math.floor((t-s.start)/(s.end-s.start)*3),0,2)}
function caption(s,t){let words=s.words||[];let i=words.findIndex(z=>t>=z.start&&t<z.end);if(i<0){i=words.findLastIndex(z=>t>=z.start);if(i<0||t>words[i].end+.32)return}const groups=[];let g=[];for(let j=0;j<words.length;j++){g.push(j);if(g.length===6||/[.!?]$/.test(words[j].word)){groups.push(g);g=[]}}if(g.length)groups.push(g);g=groups.find(g=>g.includes(i));if(!g)return;let phrase=g.map(j=>words[j].word).join(' '),size=29,ls=wrap(phrase,576,size,600),height=ls.length*size*1.18+26;rect(48,1092,624,height,'#0b171af2',12);let yy=1105,wordIndex=0;for(const l of ls){font(size,600);let xx=(720-ctx.measureText(l).width)/2;for(const z of l.split(' ')){const active=g[wordIndex++]===i;text(z,xx,yy,size,active?'#ffbc85':'#fffdf2',600);xx+=ctx.measureText(z+' ').width}yy+=size*1.18}}
function chrome(s,t){
 if(themeIndex!==9){text('Bought.',42,36,35,ink,600,'Editorial');label(String(themeIndex+1).padStart(2,'0')+' / '+themeName.replace('The ','').toUpperCase(),42,82,muted,11)}
 label('ARCHIVE REPORTS · 9–12 DEC 2026',42,1194,muted,13);label('LOCAL THEME PREVIEW · NOT TODAY’S NEWS',42,1217,muted,10);
 for(let i=0;i<5;i++){let x=42+i*129;rect(x,1246,120,4,dark?'#ffffff30':'#18352a25',2);const c=stories[i];rect(x,1246,120*clamp((t-c.start)/(c.end-c.start)),4,accent,2)}
}
function intro(t){
 // Each theme retains its own material, framing and spatial structure in the hook.
 if(themeIndex===0){for(let i=0;i<5;i++)photo(images[stories[i].slug],42+(i%2)*326,155+Math.floor(i/2)*270,310,250,t/8,4);rect(0,120,720,950,'#101213c9')}
 if(themeIndex===1){for(let y=180;y<1000;y+=18)rule(42,y,678,y,'#2c372313');rule(42,152,678,152,ink,4);text('THE LAST',42,182,90,ink,600,'Editorial');label('FIVE REPORTS / ONE BRIEF',44,290,accent)}
 if(themeIndex===2){rect(30,128,8,915,accent);for(let i=0;i<3;i++){rect(54,160+i*290,630,270,'#fffaf1',8);photo(images[stories[i].slug],460,170+i*290,210,250,t/8,5)}rect(44,325,640,490,'#eeeae2f5',8)}
 if(themeIndex===3){rect(0,140,720,470,'#f5b738');photo(images.trade,0,140,720,470,t/7);rect(0,140,720,470,'#112d4588');rect(0,610,720,420,'#0b2238')}
 if(themeIndex===4){rect(26,170,668,830,'#ccb18a',12);rect(49,202,622,770,'#fbf4e3',3);rect(49,340,622,480,'#343f3bee');label('REVIEW FILE / 001',70,238,'#3a5144')}
 if(themeIndex===5){rule(79,165,79,1040,accent,4);for(let i=0;i<5;i++){circle(79,215+i*184,9,accent);label('0'+(i+1),105,205+i*184,muted)}rect(150,280,526,570,bg,6)}
 if(themeIndex===6){text('24',-30,250,420,'#ffffff14',800);circle(645,1000,210,'#ff794b');rect(30,170,82,9,ink)}
 if(themeIndex===7){for(let y=160;y<1050;y+=76)rule(34,y,686,y,'#123e3528');label('BOUGHT / DAILY RECORD',42,185,accent);rect(30,310,660,490,'#f2f2e8ee')}
 if(themeIndex===8){for(let i=0;i<3;i++){stroke(48+i*218,190,190,160,'#e9bd6555',1,8);if(i<2)rule(238+i*218,270,266+i*218,270,accent,2)}rect(30,365,660,530,'#0e302ff4')}
 if(themeIndex===9){rect(0,0,720,1280,'#efe5cf');rect(28,28,664,1134,'#212426',2);photo(images.trade,50,160,620,830,t/8);rect(50,160,620,830,'#212426c9');text('Bought.',50,55,44,'#f7eddc',600,'Editorial');rect(50,123,620,7,accent)}
 const fore=themeIndex===9?'#fff2db':ink;
 label('FORMAT DEMONSTRATION',56,376,themeIndex===9?'#f2cba0':accent,13);
 fit("Here's what happened in the last 24 hours in tech and geopolitics.",56,423,600,370,57,fore,600,themeIndex===1?'Editorial':'Sans');
 label('FIVE STORIES · SAME VOICE · TEN THEMES',56,866,themeIndex===9?'#dfd1bd':muted,12);
 const colors=themeIndex===9?'#ead9c3':muted;block('Archive reports, 9–12 December.\nA visual comparison, not a fresh edition.',56,914,592,19,colors,500,'Sans',1.4);
}
function contact(s,t,i,u){
 const gap=10,cw=119;for(let j=0;j<5;j++){photo(images[stories[j].slug],42+j*129,140,cw,105,j/5,3);if(j===i)stroke(42+j*129,140,cw,105,accent,3,3);label('0'+(j+1),48+j*129,221,'#fff',11)}
 pill(s.category,42,275);fit(s.short,42,320,628,140,61,ink,600,'Editorial');
 const entry=ease((t-s.start)/.65);ctx.save();ctx.translate(0,(1-entry)*45);media(s,t,42,485,636,423,5);ctx.restore();
 text(s.fact,44,938,s.fact.length>14?36:51,accent,600);fit(s.steps[beat(s,t)],44,1003,632,36,22,ink);source(s,44,1045,630)
}
function newspaper(s,t,i,u){
 rule(42,132,678,132,ink,4);label('BOUGHT / TECHNOLOGY & WORLD AFFAIRS',42,146,accent,12);label('0'+(i+1),626,146,ink,13);
 fit(s.short,42,190,636,154,68,ink,600,'Editorial');rule(42,355,678,355,ink,1);
 source(s,42,371,636);media(s,t,42,420,636,390,0);
 const at=ease((t-s.start-1)/.55);rect(42,852,Math.max(1,636*at),58,'#e8b64260',2);text(s.fact,52,861,s.fact.length>14?32:42,ink,600,'Editorial');
 block(s.label,42,934,636,20,muted);fit(s.steps[beat(s,t)],42,994,636,62,27,ink,500,'Editorial');
 ctx.save();ctx.strokeStyle=accent;ctx.lineWidth=3;ctx.beginPath();ctx.moveTo(44,924);ctx.bezierCurveTo(170,916,420,932,598,923);ctx.stroke();ctx.restore()
}
function stripCard(s,t,i,x,y,w,h,active){
 rect(x,y,w,h,active?'#fffcf3':'#dddcd3',7);rect(x,y,7,h,active?accent:'#a4aba4',4);label('0'+(i+1)+' / '+s.category,x+22,y+18,active?accent:muted,11);
 if(active){fit(s.short,x+22,y+57,w-44,113,51,ink,650);media(s,t,x+20,y+186,w-40,352,5);fit(s.steps[beat(s,t)],x+22,y+564,w-44,63,27,ink);source(s,x+22,y+h-42,w-44)}
 else{fit(s.short,x+22,y+51,w-208,h-64,27,ink);photo(images[s.slug],x+w-166,y+14,150,h-28,0,4)}
}
function strip(s,t,i,u){
 rect(25,133,7,939,accent,3);const enter=ease((t-s.start)/.6);let sy=(1-enter)*180;
 ctx.save();ctx.beginPath();ctx.rect(37,130,657,940);ctx.clip();
 if(i>0)stripCard(stories[i-1],t,i-1,48,138-148+sy,630,122,false);
 stripCard(s,t,i,48,165+sy,630,690,true);
 const next=stories[i+1];if(next)stripCard(next,t,i+1,48,879+sy,630,156,false);else{label('END OF THE FIVE-STORY BRIEF',68,934+sy,muted,12)}
 ctx.restore()
}
function split(s,t,i,u){
 pill('0'+(i+1)+' / '+s.category,42,137,'#f5b738','#ffffff0d');fit(s.short,42,186,636,130,55,ink,650);
 const divide=642+Math.sin(u*Math.PI)*30;media(s,t,0,345,720,divide-345);rect(0,divide,720,430,'#f4efdf');rect(0,divide-5,720,9,accent);
 label('WHAT IT CHANGES',42,divide+30,'#6d6549',12);fit(s.fact,42,divide+69,636,80,56,'#102b41',700);block(s.label,42,divide+164,636,22,'#465667');
 fit(s.steps[beat(s,t)],42,divide+245,636,65,29,'#102b41');source(s,42,1037,636,'#465667')
}
function folder(s,t,i,u){
 rect(32,159,270,55,'#d3b787',10);label('FILE 0'+(i+1)+' / VERIFIED SOURCES',48,178,'#34443a',11);rect(32,203,656,850,'#c8ae86',12);
 ctx.save();ctx.translate(360,625);ctx.rotate((-.012+.007*Math.sin(u*2)));rect(-306,-393,612,787,'#fbf4e3',2);
 label('BOUGHT EDITORIAL FILE',-280,-368,'#786e59',11);fit(s.short,-280,-329,556,104,47,'#20372e',650,'Editorial');
 ctx.translate(-360,-625);media(s,t,80,425,562,348,2);ctx.translate(360,625);
 label('SOURCE HEADLINE · BOUGHT CARD',-280,175,'#8c492e',10);fit(s.headline,-280,206,556,88,24,'#20372e',500,'Editorial');
 source(s,-280,312,556,'#756e5c');ctx.restore();
 ctx.save();ctx.translate(528,994);ctx.rotate(-.09);stroke(-120,-31,240,58,accent,2,3);fit(s.steps[beat(s,t)],-109,-18,219,40,18,accent,650);ctx.restore()
}
function timeline(s,t,i,u){
 label('A FIVE-STORY READING LINE',42,139,accent,12);rule(88,204,88,1043,'#93aaa0',3);
 for(let j=0;j<5;j++){const yy=224+j*181;circle(88,yy,j===i?13:7,j<=i?accent:'#aabcb2');if(j===i){circle(88,yy,5,bg);stroke(68,yy-20,40,40,accent+'55',1,20)}label('0'+(j+1),43,yy-7,j===i?accent:muted,11)}
 const y=200,slide=(1-ease((t-s.start)/.55))*25;ctx.save();ctx.translate(slide,0);pill(s.category,128,y);fit(s.short,128,y+48,546,139,56,ink,650,'Editorial');
 media(s,t,128,y+218,546,390,5);source(s,128,y+626,546);rule(128,y+682,674,y+682,accent,2);label('THE NEXT REPORTED STEP',128,y+704,muted,11);fit(s.steps[beat(s,t)],128,y+746,546,90,34,ink);ctx.restore()
}
function stage(s,t,i,u){
 text(String(i+1).padStart(2,'0'),425,133,218,'#ffffff16',800);rect(42,146,76,8,ink);label(s.category,42,181,'#ffe9bb',12);
 fit(s.short,42,222,620,180,75,ink,750);circle(702,712,220,'#ff794b');
 ctx.save();ctx.translate(360,688);ctx.rotate(-.025+u*.012);ctx.translate(-360,-688);media(s,t,42,451,636,446,3);ctx.restore();
 rect(42,916,Math.min(636,600),69,'#fff2d2',2);fit(s.fact,56,928,570,47,43,'#1644c2',750);fit(s.steps[beat(s,t)],42,1013,636,40,23,ink);source(s,42,1055,636,'#e1e7ff')
}
function ledger(s,t,i,u){
 for(let y=170;y<1078;y+=64)rule(38,y,682,y,'#123e351c');rule(98,132,98,1070,'#d7412c55');
 label('THE DAY, ENTERED IN ORDER',42,136,accent,12);label('ENTRY 0'+(i+1),120,194,accent);fit(s.short,120,232,550,134,55,ink,600,'Editorial');
 text('0'+(i+1),44,245,35,accent,500,'Mono');media(s,t,120,399,548,335,1);
 label('KEY RECORD',120,766,muted,11);fit(s.fact,120,800,548,65,51,ink,650);fit(s.label,120,884,548,66,21,muted);
 rule(120,967,670,967,ink,2);fit(s.steps[beat(s,t)],120,989,548,55,25,ink);source(s,120,1055,548)
}
function board(s,t,i,u){
 pill('0'+(i+1)+' / '+s.category,42,138,accent);fit(s.short,42,185,636,135,56,ink,650);
 const step=beat(s,t);rule(67,350,67,1029,'#e9bd6588',2);
 circle(67,378,11,accent);label('WHAT HAPPENED',94,363,accent,12);media(s,t,94,401,581,330,6);
 const labels=['THE CHANGE','WHO / WHAT IT AFFECTS','THE REPORTED LIMIT'];
 const texts={trade:['Trade talks concluded','Canada–India bilateral trade','95% is Carney’s estimate'],furiosa:['A lower-power chip pitch','Companies running AI all day','Benchmarks and scale vary'],openai:['A Shanghai supply-chain unit','Consumer-electronics parts','No gadget launch established'],ev:['Electric edges ahead','China’s car registrations','PHEVs counted separately'],nvidia:['Reflex 2 in THE FINALS','Camera-turn responsiveness','Does not remove click delay']}[s.slug];
 for(let j=0;j<3;j++){let yy=759+j*98;circle(67,yy+17,j===step?9:5,j===step?accent:'#6e8b7e');rect(94,yy,581,82,j===step?'#e9bd65':'#193d38',7);label(labels[j],110,yy+12,j===step?'#4c4a2c':'#b2c8bc',10);fit(texts[j],110,yy+34,545,38,23,j===step?'#15352e':ink,600)}
 source(s,94,1067,580)
}
function broadcast(s,t,i,u){
 rect(28,28,664,1136,'#212426',2);text('Bought.',50,52,41,'#f7eddc',600,'Editorial');label('10 / BROADCAST FRAME',50,102,'#c8b89f',10);rect(50,130,620,7,accent);
 label('0'+(i+1)+' / '+s.category,50,155,'#e7c6a0',12);fit(s.short,50,193,566,137,56,'#fff1d8',650,'Editorial');
 rect(635,193,35,769,accent,2);ctx.save();ctx.translate(660,220);ctx.rotate(Math.PI/2);label('BOUGHT. / THE LAST 24 HOURS / ARCHIVE FORMAT PREVIEW',0,0,'#fff2de',11);ctx.restore();
 media(s,t,50,366,566,443,1);rect(50,827,566,166,'#f3e6c9',1);label('IN FOCUS',67,843,'#806d55',11);fit(s.fact,67,873,532,63,44,'#212426',650);fit(s.steps[beat(s,t)],67,948,532,33,20,'#5b5b4d');source(s,50,1018,566,'#cbbda5');
 label('SOURCE-LED / FIVE STORIES / ONE BRIEF',50,1081,'#cbbda5',10)
}
const draws=[contact,newspaper,strip,split,folder,timeline,stage,ledger,board,broadcast];
window.draw=t=>{
 frameTime=t;rect(0,0,W,H,bg);
 const c=data.chunks.findLast(c=>c.start<=t)||data.chunks[0];
 if(c.slug==='intro'){intro(t);chrome(c,t);return}
 const i=stories.findIndex(s=>s.slug===c.slug),u=clamp((t-c.start)/(c.end-c.start));draws[themeIndex](c,t,i,u);chrome(c,t);caption(c,t);
 // Deliberate narrow editorial wipe at story boundaries; never interrupts audio.
 let entry=(t-c.start)/.30;if(entry<1){const width=(1-ease(entry))*720;rect(720-width,126,width,948,accent)}
};
window.ready=(async()=>{
 for(const name of ['Sans','Editorial','Mono'])await document.fonts.load('600 24px '+name);
 data=window.__timeline;stories=data.chunks.filter(c=>c.slug!=='intro');
 async function load(key,file){const im=new Image();im.src=file;try{await im.decode()}catch(e){throw Error("Cannot decode "+file+": "+e.message)}images[key]=im;return im}
 await Promise.all(['trade','furiosa','furiosa-racks','openai','ev','nvidia'].map(k=>load(k,'assets/'+k+'.jpg')));
 for(let i=0;i<144;i++)footage.push(await load('v'+i,'assets/footage/v'+String(i).padStart(3,'0')+'.jpg')); 
 window.draw(0);window.previewInfo={theme,themeName,width:1080,height:1920,duration:data.duration};
})();
