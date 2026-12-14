const $=s=>document.querySelector(s),T=THREE;
let D,A,W,renderer,scene,camera,models,active=-1,loaded={};
window.ready=(async()=>{
 const id=new URLSearchParams(location.search).get('id');D=await(await fetch(id+'/manifest.json')).json();A=[...await(await fetch('asset-provenance.json')).json(),...await(await fetch('asset-provenance-extra.json')).json()];W=await(await fetch('assets/world.json')).json();
 document.body.dataset.story=D.id;document.body.classList.toggle('portrait',D.h>D.w);for(const k of ['bg','ink','accent'])document.body.style.setProperty('--'+k,D[k]);$('.desk').textContent=D.theme.split(' / ')[1];$('.format').textContent=D.duration+' SEC';
 renderer=new T.WebGLRenderer({canvas:$('#world'),antialias:true,alpha:true,preserveDrawingBuffer:true});renderer.setSize(D.w,D.h);renderer.setPixelRatio(1);renderer.outputEncoding=T.sRGBEncoding;renderer.toneMapping=T.ACESFilmicToneMapping;renderer.toneMappingExposure=1.2;
 scene=new T.Scene();scene.add(new T.HemisphereLight('#ffffff','#4c5261',1.8));const l=new T.DirectionalLight('#fff5df',2.4);l.position.set(4,7,8);scene.add(l);const r=new T.DirectionalLight('#bbd5ff',1.6);r.position.set(-5,2,-4);scene.add(r);
 const span=D.h>D.w?4.2:4.8,aspect=D.w/D.h;camera=new T.OrthographicCamera(-span*aspect,span*aspect,span,-span,.1,150);
 if(D.h>D.w){camera.left=-4.2;camera.right=4.2;camera.top=4.2/aspect;camera.bottom=-4.2/aspect;camera.updateProjectionMatrix()}
 camera.position.set(5,3.4,9);camera.lookAt(0,0,0);models=buildScenes(T,scene,D);await document.fonts.ready;
 for(const s of D.shots.filter(x=>x.kind==='photo')){const asset=A.find(a=>a.id===s.asset);if(!asset?.file)throw Error('Missing image '+s.asset);const im=new Image();im.src=asset.file;await im.decode();loaded[s.asset]=im;}
 return true;
})();
function mapFrame(t){
 const france=W.features.find(f=>f.properties.ADM0_A3==='FRA');
 const path=(coords,project)=>coords.map(poly=>poly.map(r=>r.map((p,i)=>(i?'L':'M')+project(p).join(',')).join('')+'Z').join('')).join('');
 const proj=p=>[D.w*.34+(p[0]+13)*10,D.h*.68-(p[1]-39)*10];
 const worldproj=p=>[75+(p[0]+180)*2.2,680-(p[1]+80)*2.2];
 let html='<svg viewBox="0 0 '+D.w+' '+D.h+'"><defs><filter id="glow"><feGaussianBlur stdDeviation="4"/></filter></defs>';
 for(const f of W.features){let coords=f.geometry.type==='Polygon'?[f.geometry.coordinates]:f.geometry.coordinates;const fr=f===france;html+='<path d="'+path(coords,worldproj)+'" fill="'+(fr?D.accent:'#c5ccd2')+'" stroke="'+D.bg+'" stroke-width=".45"/>'}
 const coords=(france.geometry.type==='Polygon'?[france.geometry.coordinates]:france.geometry.coordinates).filter(poly=>poly[0].some(p=>p[0]>-5&&p[0]<10&&p[1]>41&&p[1]<52));
 const zoom=p=>[1250+(p[0]-2.5)*33,640-(p[1]-47)*33];let d=path(coords,zoom);html+='<path d="'+d+'" fill="none" stroke="'+D.accent+'" stroke-width="'+(8+3*Math.sin(t*5))+'" filter="url(#glow)" opacity=".7"/><path d="'+d+'" fill="'+D.accent+'" stroke="white" stroke-width="3"/><text x="1260" y="360" fill="'+D.ink+'" font-family="Geist" font-size="38">France</text></svg>';$('#map').innerHTML=html;
}
window.draw=async function(t){
 await window.ready;const i=D.shots.findIndex(s=>t>=s.start&&t<s.end),s=D.shots[Math.max(0,i)],u=Math.max(0,Math.min(1,(t-s.start)/(s.end-s.start)));
 const beatCount=Math.ceil((s.end-s.start)/2.6),phase=Math.min(beatCount-1,Math.floor(u*beatCount)),beatU=(u*beatCount)%1;const photo=s.kind==='photo',map=s.kind==='map';document.body.classList.toggle('photo-mode',photo);$('#photo').style.display=photo?'block':'none';$('#world').style.display=photo||map?'none':'block';$('#map').style.display=map?'block':'none';$('#headline').textContent=s.headline;$('#sub').textContent=s.sub;$('#corner').textContent=String(Math.max(0,i)+1).padStart(2,'0')+' / '+D.shots.length;
 // One image per continuous source shot, with a moving focal point; no clip loops.
 if(photo){const a=A.find(a=>a.id===s.asset);if(active!==i){$('#photo img').src=a.file;await $('#photo img').decode();}const fit=a.fit||'cover';$('#photo').classList.toggle('cover',fit==='cover');$('#photo img').style.objectFit=fit;$('#photo img').style.transform='scale('+(fit==='cover'?(D.h>D.w?1.10+.04*phase+.05*beatU:1.03+.065*phase+.035*beatU):1.00+.035*phase+.02*beatU)+') translateX('+((u-.5)*-.6)+'%)';$('#credit').textContent=a.credit+' · '+a.caption;$('#labels').innerHTML=''}
 else if(map){mapFrame(t);$('#labels').innerHTML='';$('#credit').textContent='Country boundaries: Natural Earth · eight reactors proposed, not operating'}
 else {const pos=[[5,3.4,9],[-4,3.2,10],[1.5,5,10]][phase%3];camera.position.set(...pos);camera.zoom=1+.025*beatU;camera.lookAt(0,0,0);camera.updateProjectionMatrix();const labels=models.draw(s.kind,u,t);scene.updateMatrixWorld(true);renderer.render(scene,camera);$('#labels').innerHTML='';camera.updateMatrixWorld(true);for(const x of labels){const v=x.p.clone().project(camera),el=document.createElement('div');el.className='label';el.textContent=x.text;el.style.left=Math.max(130,Math.min(D.w-130,(v.x+1)*D.w/2))+'px';el.style.top=Math.max(D.h>D.w?580:350,Math.min(D.h*.72,(1-v.y)*D.h/2+(D.h>D.w?95:45)))+'px';$('#labels').append(el)}$('#credit').textContent='Bought illustration · '+new URL(D.source_url).hostname.replace('www.','');}
 const words=D.words;let idx=words.findIndex(w=>t>=w.start&&t<w.end);if(idx<0&&t<D.narration_end)idx=words.findIndex(w=>w.start>t);
 if(idx>=0){let a=0,b=0;while(b<=idx){a=b;b=Math.min(a+(D.h>D.w?4:6),words.length);for(let j=a;j<b;j++)if(/[.!?]$/.test(words[j].word)){b=j+1;break}}
 $('#caption').innerHTML='<span>'+words.slice(a,b).map((w,j)=>j+a===idx?'<mark>'+w.word+'</mark>':w.word).join(' ')+'</span>';}else $('#caption').innerHTML='';
 $('#tick i').style.width=t/D.duration*100+'%';active=i;
 window.audit={time:t,shot:i,cameraBeat:phase,kind:s.kind,asset:s.asset,headline:s.headline,caption:$('#caption').textContent,labels:[...document.querySelectorAll('.label')].map(e=>({text:e.textContent,rect:e.getBoundingClientRect().toJSON()})),photo:photo?$('#photo').getBoundingClientRect().toJSON():null};
};
