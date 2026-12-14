import * as T from 'three';
import {GLTFLoader} from './vendor/GLTFLoader.js';
import {RoomEnvironment} from './vendor/environments/RoomEnvironment.js';
import {createModels} from './models.js';
const $=s=>document.querySelector(s);let D,A,renderer,scene,camera,models,car,bounds={},active=-1,stats={};
window.ready=(async()=>{
 const id=new URLSearchParams(location.search).get('id');D=await(await fetch(id+'/manifest.json')).json();A=await(await fetch('asset-provenance.json')).json();document.body.classList.toggle('portrait',D.h>D.w);document.body.style.setProperty('--accent',D.accent);$('#desk').textContent=D.duration===30?'Engineering':'Quantum';$('#length').textContent=D.duration+' SEC';
 renderer=new T.WebGLRenderer({canvas:$('#world'),antialias:true,preserveDrawingBuffer:true,powerPreference:'high-performance'});renderer.setSize(D.w,D.h);renderer.setPixelRatio(1);renderer.outputColorSpace=T.SRGBColorSpace;renderer.toneMapping=T.ACESFilmicToneMapping;renderer.toneMappingExposure=1.15;renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFSoftShadowMap;
 scene=new T.Scene();scene.background=new T.Color('#080e14');scene.fog=new T.FogExp2('#080e14',.012);const pmrem=new T.PMREMGenerator(renderer);scene.environment=pmrem.fromScene(new RoomEnvironment(),.04).texture;scene.environmentIntensity=.8;
 scene.add(new T.HemisphereLight('#d9eafa','#30404b',1));const key=new T.DirectionalLight('#fff2da',4);key.position.set(7,10,6);key.castShadow=true;key.shadow.mapSize.set(2048,2048);key.shadow.camera.left=-10;key.shadow.camera.right=10;key.shadow.camera.top=10;key.shadow.camera.bottom=-10;key.shadow.normalBias=.025;key.shadow.bias=-.0002;scene.add(key);
 const rim=new T.DirectionalLight(D.duration===30?'#a0d6ff':'#52e1e4',3);rim.position.set(-7,4,-6);scene.add(rim);const fill=new T.DirectionalLight('#ffffff',1.4);fill.position.set(-4,2,7);scene.add(fill);
 const floor=new T.Mesh(new T.PlaneGeometry(150,150),new T.MeshStandardMaterial({color:'#111d26',metalness:.35,roughness:.4}));floor.rotation.x=-Math.PI/2;floor.position.y=-3;floor.receiveShadow=true;scene.add(floor);
 models=createModels(scene,D);
 if(D.duration===30){const gltf=await new GLTFLoader().loadAsync('assets/CarConcept.glb');car=new T.Group();car.name='car';car.add(gltf.scene);scene.add(car);let b=new T.Box3().setFromObject(car),sz=b.getSize(new T.Vector3()),c=b.getCenter(new T.Vector3());gltf.scene.position.sub(c);car.scale.setScalar(7/Math.max(sz.x,sz.y,sz.z));car.traverse(o=>{if(o.isMesh){o.castShadow=true;o.receiveShadow=true;if(o.material){o.material.envMapIntensity=1.2;if(o.material.name?.startsWith('Paint')&&o.material.normalScale)o.material.normalScale.multiplyScalar(.18)}}if(o.name==='License Plate'||o.name==='InteriorSteeringEmblem')o.visible=false});models.roots.car=car;car.visible=false;}
 for(const [k,g]of Object.entries(models.roots)){g.visible=true;g.updateMatrixWorld(true);const b=new T.Box3().setFromObject(g);bounds[k]={center:b.getCenter(new T.Vector3()),size:b.getSize(new T.Vector3()),minY:b.min.y};let mesh=0,tri=0;g.traverse(o=>{if(o.isMesh){mesh++;tri+=(o.geometry.index?o.geometry.index.count:o.geometry.attributes.position.count)/3}});stats[k]={meshes:mesh,triangles:tri};g.visible=false}
 camera=new T.PerspectiveCamera(35,D.w/D.h,.05,200);await document.fonts.ready;await Promise.all(D.shots.filter(s=>s.kind==='photo').map(async s=>{const a=A.find(a=>a.id===s.asset),im=new Image();im.src=a.file;await im.decode()}));window.modelStats=stats;window.rendererInfo={revision:T.REVISION,car:stats.car};return true;
})();
window.draw=async t=>{
 await window.ready;const i=D.shots.findIndex(s=>t>=s.start&&t<s.end),s=D.shots[Math.max(i,0)],u=Math.max(0,Math.min(1,(t-s.start)/(s.end-s.start))),photo=s.kind==='photo';
 $('h1').textContent=s.headline;$('#sub').textContent=s.sub;$('#photo').style.display=photo?'block':'none';$('#world').style.display=photo?'none':'block';$('#labels').innerHTML='';
 if(photo){const a=A.find(a=>a.id===s.asset);if(active!==i){$('#photo img').src=a.file;await $('#photo img').decode()};const contain=a.fit==='contain';$('#photo img').style.objectFit=contain?'contain':'cover';$('#photo img').style.objectPosition='50% 47%';$('#photo img').style.transform='scale('+(contain?1.0+.045*u:1.03+.12*u)+')';$('#credit').textContent=a.credit+' · '+a.caption;}
 else{
  models.set(s.kind,u,t);if(car)car.visible=s.kind==='car';const g=models.roots[s.kind];if(!g)throw Error('No model for '+s.kind);const b=bounds[s.kind],center=b.center.clone();
  const poses={car:[[7,3.0,8],[4.8,1.7,9]],motor:[[7,3.8,7],[-5,2.8,8]],coupler:[[5,2.8,7],[7,2.1,5]],windings:[[6,2.5,8],[3,4,8]],testbench:[[7,4.5,9],[5,3.6,8]],drivetrain:[[5,4,8],[-4,3,8]],opticalbench:[[6,8,10],[5.5,7.2,10]],trap:[[6,4.5,8],[5,4,7]],controlrack:[[5,3,9],[4,2.8,9]]};
  const ps=poses[s.kind],cut=(s.end-s.start)>3.5&&u>.52?1:0,p0=ps[cut],direction=new T.Vector3(...p0).normalize().applyAxisAngle(new T.Vector3(0,1,0),-.09+.18*u);const fov=T.MathUtils.degToRad(camera.fov),maxH=b.size.y/2,maxW=b.size.x/2;let distance=Math.max(maxH/Math.tan(fov/2),maxW/(Math.tan(fov/2)*camera.aspect),b.size.z*.6)*1.3;
  if(s.kind==='car')distance*=1.65;if(s.kind==='motor')distance*=1.1;if(D.h>D.w)distance*=1.08;camera.position.copy(center).addScaledVector(direction,distance*(1-.055*u));camera.lookAt(center.clone().add(new T.Vector3(0,D.h>D.w?.25:-.2,0)));camera.updateProjectionMatrix();
  // The floor follows the actual object's lowest surface for contact shadows.
  const floor=scene.children.find(o=>o.isMesh&&o.geometry.type==='PlaneGeometry');floor.position.y=b.minY-.04;
  renderer.render(scene,camera);scene.updateMatrixWorld(true);camera.updateMatrixWorld(true);
  for(const a of models.labels[s.kind]||[]){const v=g.localToWorld(a.at.clone()).project(camera);const x=(v.x+1)*D.w/2,y=(1-v.y)*D.h/2;let e=document.createElement('div');e.className='tag';e.textContent=a.text;e.style.left=Math.max(170,Math.min(D.w-180,x))+'px';e.style.top=Math.max(D.h>D.w?550:325,Math.min(D.h*.72,y-25))+'px';$('#labels').append(e)}
  $('#credit').textContent=s.kind==='car'?'Concept-car illustration · Eric Chadwick / DGG · CC BY 4.0':'Bought explanatory 3D · '+new URL(D.source_url).hostname.replace('www.','');
 }
 let idx=D.words.findIndex(w=>t>=w.start&&t<w.end);if(idx<0&&t<D.narration_end)idx=D.words.findIndex(w=>w.start>t);if(idx>=0){let a=0,b=0;while(b<=idx){a=b;b=Math.min(a+(D.h>D.w?4:6),D.words.length);for(let j=a;j<b;j++)if(/[.!?]$/.test(D.words[j].word)){b=j+1;break}}$('#captions').innerHTML='<span>'+D.words.slice(a,b).map((w,j)=>a+j===idx?'<mark>'+w.word+'</mark>':w.word).join(' ')+'</span>'}else $('#captions').innerHTML='';
 $('#line i').style.width=t/D.duration*100+'%';active=i;window.audit={time:t,kind:s.kind,asset:s.asset,headline:s.headline,caption:$('#captions').textContent,models:stats[s.kind],labels:[...document.querySelectorAll('.tag')].map(e=>({text:e.textContent,rect:e.getBoundingClientRect().toJSON()}))};
};
