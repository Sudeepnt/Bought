import * as T from 'three';
import {RoundedBoxGeometry} from './vendor/geometries/RoundedBoxGeometry.js';
export function createModels(scene,D){
 const roots={},updates={},labels={};let g;
 const material=(c,metal=.35,rough=.3)=>new T.MeshStandardMaterial({color:c,metalness:metal,roughness:rough});
 const P={white:material('#eeeae0',.08,.26),steel:material('#879ba8',.88,.24),black:material('#111c24',.4,.25),blue:material('#3ca6eb',.4,.21),orange:material('#ef8c4c',.3,.27),green:material('#74ba9f',.2,.35),wood:material('#aa7350',.05,.48),cloth:material('#c3b7a1',0,.8),glass:new T.MeshPhysicalMaterial({color:'#b7eaff',metalness:0,roughness:.04,transmission:.7,thickness:.08,transparent:true,opacity:.4}),light:new T.MeshStandardMaterial({color:'#82d5ff',emissive:'#1683be',emissiveIntensity:1.0,roughness:.3}),gold:material('#d1ae6b',.8,.26)};
 function root(k){g=new T.Group();g.name=k;roots[k]=g;scene.add(g);updates[k]=[];labels[k]=[];return g}
 function mesh(geo,m,x=0,y=0,z=0,p=g){const o=new T.Mesh(geo,m);o.position.set(x,y,z);o.castShadow=true;o.receiveShadow=true;p.add(o);return o}
 const rb=(w,h,d,m,x=0,y=0,z=0,r=.08,p=g)=>mesh(new RoundedBoxGeometry(w,h,d,4,r),m,x,y,z,p);
 const cy=(r,h,m,x=0,y=0,z=0,p=g,n=64)=>mesh(new T.CylinderGeometry(r,r,h,n),m,x,y,z,p);
 const ball=(r,m,x=0,y=0,z=0,p=g)=>mesh(new T.SphereGeometry(r,24,16),m,x,y,z,p);
 const tor=(r,t,m,x=0,y=0,z=0,p=g)=>mesh(new T.TorusGeometry(r,t,12,64),m,x,y,z,p);
 function tube(points,r,m,p=g){return mesh(new T.TubeGeometry(new T.CatmullRomCurve3(points.map(a=>new T.Vector3(...a))),64,r,8,false),m,0,0,0,p)}
 function label(k,text,p){labels[k].push({text,at:new T.Vector3(...p)})}
 const smooth=u=>u*u*(3-2*u);
 function screenTexture(type,on=true){
  const c=document.createElement('canvas');c.width=720;c.height=1400;const x=c.getContext('2d');x.fillStyle='#101e30';x.fillRect(0,0,720,1400);x.fillStyle='#edf3f7';x.font='600 30px Arial';x.fillText('9:41',45,55);x.textAlign='right';x.fillText('•••  ▰',675,55);x.textAlign='left';
  if(type==='home'){
   x.font='600 62px Arial';x.fillText('Home',48,190);x.font='32px Arial';x.fillStyle='#b7c9d4';x.fillText('Camera view · schematic',48,245);x.fillStyle='#29453e';x.fillRect(48,315,624,430);x.fillStyle='#d3c5ac';if(on)x.fillRect(115,570,480,100);x.fillStyle='#ae8d69';if(on){x.fillRect(120,660,50,35);x.fillRect(540,660,50,35);}x.fillStyle='#eff4eb';x.font='38px Arial';x.fillText(on?'Living room':'Lens facing down',78,390);x.fillStyle=on?'#61b895':'#87929c';x.fillRect(48,810,624,125);x.fillStyle='#092619';x.font='600 39px Arial';x.fillText(on?'Tilt down':'Look into room',92,888);x.fillStyle='#bac9cc';x.font='28px Arial';x.fillText('Illustrative Home control',48,1100);
  }else if(type==='apps'||type==='full'){
   x.font='600 54px Arial';x.fillText(type==='full'?'Device-wide VPN':'Connections',48,190);x.font='30px Arial';x.fillStyle='#a7bdcf';x.fillText(type==='full'?'Separate service · comparison':'Schematic app routes',48,245);let names=['Firefox','Mail','Maps','Music'];names.forEach((n,i)=>{let y=370+i*175;x.fillStyle=(i===0||type==='full')?'#277cc0':'#334855';x.fillRect(50,y,620,125);x.fillStyle='#f2f6f7';x.font='600 40px Arial';x.fillText(n,85,y+78);x.font='27px Arial';x.textAlign='right';x.fillText(i===0||type==='full'?'VPN route':'Own route',630,y+78);x.textAlign='left'})
  }else{
   x.font='600 60px Arial';x.fillText('Firefox',48,190);x.fillStyle='#adbed0';x.font='31px Arial';x.fillText('Private connection',48,255);x.fillStyle='#23364b';x.fillRect(45,355,630,185);x.fillStyle='#f2f7fc';x.font='600 48px Arial';x.fillText('Built-in VPN',80,430);x.font='30px Arial';x.fillStyle='#a6d7f5';x.fillText(on?'On · Firefox browsing':'Off',80,490);x.fillStyle=on?'#49b787':'#647381';x.beginPath();x.roundRect(465,590,190,88,44);x.fill();x.fillStyle='#f6f8f7';x.beginPath();x.arc(on?610:510,634,33,0,Math.PI*2);x.fill();x.font='600 98px Arial';x.fillText('5 GB',65,850);x.fillStyle='#c0cddb';x.font='36px Arial';x.fillText('per month',65,915);x.font='28px Arial';x.fillText('No account required',65,1040);x.fillText('Illustrative interface',65,1200);
  }
  const tex=new T.CanvasTexture(c);tex.colorSpace=T.SRGBColorSpace;tex.anisotropy=4;return tex;
 }
 function phone(type='browser',on=true,parent=g){
  const p=new T.Group();parent.add(p);rb(2.65,5.45,.32,P.steel,0,0,0,.28,p);rb(2.54,5.32,.34,P.black,0,0,.02,.26,p);const map=screenTexture(type,on),mat=new T.MeshPhysicalMaterial({map,metalness:0,roughness:.14,clearcoat:1,clearcoatRoughness:.08});
  const sc=mesh(new RoundedBoxGeometry(2.40,5.12,.025,4,.23),[P.black,P.black,P.black,P.black,mat,P.black],0,0,.215,p);
  rb(.8,.17,.03,P.black,0,2.25,.24,.08,p);for(let i=0;i<10;i++)ball(.014,P.steel,(i-4.5)*.045,2.45,.23,p);
  rb(.08,.7,.11,P.steel,-1.35,.7,0,.035,p);rb(.08,.7,.11,P.steel,1.35,.6,0,.035,p);rb(.08,.3,.11,P.steel,-1.35,1.5,0,.035,p);
  rb(.48,.07,.10,P.black,0,-2.72,.01,.025,p);for(let i=0;i<5;i++)ball(.024,P.black,.55+i*.1,-2.72,0,p);
  for(let [x,y]of [[-.65,1.7],[.65,1.7],[-.65,.5]]){const barrel=cy(.29,.08,P.black,x,y,-.20,p);barrel.rotation.x=Math.PI/2;tor(.24,.026,P.steel,x,y,-.255,p);const lens=cy(.19,.025,P.glass,x,y,-.27,p);lens.rotation.x=Math.PI/2}
  return {group:p,screen:sc,map};
 }
 function icon(name,color,x,y,z,p=g){let q=new T.Group();p.add(q);q.position.set(x,y,z);rb(.9,.9,.18,color,0,0,0,.18,q);if(name==='mail'){rb(.63,.42,.025,P.white,0,0,.12,.03,q);tube([[-.30,.17,.145],[0,-.01,.145],[.30,.17,.145]],.014,P.blue,q)}else if(name==='map'){for(let i=0;i<3;i++){const f=rb(.20,.6,.025,i%2?P.green:P.white,(i-1)*.19,0,.12,.01,q);f.rotation.y=(i-1)*.2}ball(.08,P.orange,.05,.06,.18,q)}else{tor(.25,.05,P.white,0,0,.14,q);ball(.13,P.orange,.12,.1,.18,q)}return q}
 function route(points,color=P.blue){const c=new T.CatmullRomCurve3(points.map(p=>new T.Vector3(...p)));mesh(new T.TubeGeometry(c,64,.035,10,false),color);const packet=ball(.075,color);return u=>packet.position.copy(c.getPoint((u*1.5)%1))}
 function phoneScene(k,type,on=true){root(k);const p=phone(type,on);p.group.rotation.y=-.15;return p}
 let p=phoneScene('phone-switch','browser',false);const heroPhone=p,offMap=p.map,vpnOnMap=screenTexture('browser',true),onMap=screenTexture('apps',true);updates['phone-switch'].push((u,t)=>{heroPhone.screen.material[4].map=u<.22?offMap:u<.60?vpnOnMap:onMap;heroPhone.screen.material[4].needsUpdate=true;heroPhone.group.rotation.y=-.18+.22*u});label('phone-switch','One switch. Different apps.',[0,3.15,0]);
 p=phoneScene('phone-explode','apps');const back=p.group,glass=p.screen;const icons=[icon('firefox',P.blue,-.6,.8,.7),icon('mail',P.green,.6,.8,.7),icon('map',P.orange,.6,-.5,.7)];updates['phone-explode'].push((u)=>{glass.position.z=.2+smooth(u)*.85;glass.material[4].transparent=true;glass.material[4].opacity=.17;icons.forEach(o=>o.position.z=.7+smooth(u)*.2)});label('phone-explode','Apps keep separate connections',[0,3.0,0]);
 p=phoneScene('browser-close','browser');const closePhone=p;updates['browser-close'].push(u=>closePhone.group.rotation.y=.12-.2*u);
 root('proxy-path');let ph=phone('browser');ph.group.scale.setScalar(.58);ph.group.position.set(-3.7,0,0);const laptop=new T.Group();g.add(laptop);laptop.position.set(3.7,-.2,0);rb(2.2,.12,1.5,P.steel,0,-1.2,.5,.08,laptop);const panel=rb(2.2,1.6,.12,P.steel,0,-.35,-.18,.09,laptop);const screen=rb(2.0,1.35,.025,new T.MeshStandardMaterial({color:'#d4e5ec',roughness:.3}),0,-.35,-.1,.06,laptop);for(let i=0;i<4;i++)rb(1.3,.07,.025,P.blue,0,.1-i*.25,-.075,.025,laptop);
 const lock=new T.Group();g.add(lock);rb(1.1,1.2,.55,P.steel,0,-.2,0,.14,lock);let shackle=tor(.43,.09,P.gold,0,.50,0,lock);ball(.065,P.black,0,-.1,.3,lock);const flowA=route([[-3.3,-.4,.4],[-1.8,-.5,1.4],[0,-.2,.5],[1.8,-.4,1.3],[3.5,-.5,.1]]);updates['proxy-path'].push(u=>flowA(u));label('proxy-path','Firefox',[-3.7,2,0]);label('proxy-path','Proxy',[0,1.5,0]);label('proxy-path','Website',[3.7,1,0]);
 p=phoneScene('allowance','browser');const allowPhone=p;const ring=new T.Group();g.add(ring);ring.position.set(2.2,.2,.4);for(let i=0;i<32;i++){let a=i/32*6.283;let seg=rb(.10,.25,.14,P.blue,Math.sin(a)*1.0,Math.cos(a)*1.0,0,.04,ring);seg.rotation.z=-a}label('allowance','Monthly allowance · not a live usage meter',[.3,3.2,0]);updates['allowance'].push(u=>allowPhone.group.rotation.y=-.1+.15*u);
 p=phoneScene('other-apps','apps');p.group.position.x=-2;const mail=icon('mail',P.green,1,.8,.2),maps=icon('map',P.orange,1,-.6,.2);const fa=route([[1.5,.8,.2],[2.5,1,.5],[3.7,.7,0]],P.green),fb=route([[1.5,-.6,.2],[2.7,-.4,.7],[3.7,-.5,0]],P.orange);updates['other-apps'].push(u=>{fa(u);fb(u*.8)});label('other-apps','Other apps use their own routes',[1.1,2,0]);
 p=phoneScene('browser-resolve','apps');p.group.position.x=-1.6;icon('firefox',P.blue,.9,.7,.3);icon('mail',P.green,.9,-.65,.3);const fr=route([[1.4,.7,.3],[2.2,1.3,.4],[3.4,.7,.2]],P.blue);const mr=route([[1.4,-.65,.3],[2.4,-1,.5],[3.4,-.65,.2]],P.steel);updates['browser-resolve'].push(u=>{fr(u);mr(u)});label('browser-resolve','Firefox route',[2.4,2,0]);label('browser-resolve','Separate app route',[2.4,-.1,0]);
 p=phoneScene('device-wide','full');const enclosure=rb(3.1,5.85,.6,new T.MeshPhysicalMaterial({color:'#3c9ad7',roughness:.08,metalness:0,transmission:.55,transparent:true,opacity:.2}),0,0,.25,.4);for(let i=0;i<5;i++){let x=(i-2)*.45;let fl=route([[x,-2.9,.7],[x,-3.5,.8],[x,-4,.5]],P.blue);updates['device-wide'].push(fl)}label('device-wide','Device-wide VPN · comparison',[0,3.45,0]);
 // LG reference silhouette: cylindrical camera, offset stem and round pedestal.
 function securityCamera(parent=g,scale=1){
  const all=new T.Group();parent.add(all);all.scale.setScalar(scale);cy(1.15,.24,P.white,0,-.9,0,all);tor(1.05,.045,P.steel,0,-1.02,0,all).rotation.x=Math.PI/2;cy(.17,2.65,P.white,-.43,.38,-.39,all);cy(.19,.12,P.steel,-.43,1.7,-.39,all);
  const pivot=new T.Group();all.add(pivot);pivot.position.y=.95;
  const profile=[new T.Vector2(0,-.70),new T.Vector2(.67,-.70),new T.Vector2(.77,-.61),new T.Vector2(.80,-.42),new T.Vector2(.80,.42),new T.Vector2(.77,.61),new T.Vector2(.67,.70),new T.Vector2(0,.70)];const shell=mesh(new T.LatheGeometry(profile,96),P.white,0,0,0,pivot);shell.rotation.x=Math.PI/2;
  const face=cy(.73,.045,P.black,0,0,.708,pivot);face.rotation.x=Math.PI/2;for(let [rad,z]of [[.54,.74],[.40,.76],[.27,.80]])tor(rad,.025,P.black,0,0,z,pivot);
  const lens=cy(.235,.04,new T.MeshPhysicalMaterial({color:'#183847',metalness:.2,roughness:.03,clearcoat:1,transmission:.35,thickness:.1}),0,0,.81,pivot);lens.rotation.x=Math.PI/2;ball(.055,P.blue,.065,.06,.84,pivot);for(let i=0;i<6;i++){let a=i/6*6.28;ball(.017,P.steel,Math.sin(a)*.62,Math.cos(a)*.62,.75,pivot)}ball(.018,P.green,0,-.6,.75,pivot);
  for(let i=0;i<16;i++){const a=i/16*6.28;ball(.015,P.black,Math.sin(a)*.25,Math.cos(a)*.25,-.704,pivot)}
  const cable=tube([[-.43,-.75,-.4],[-.7,-.85,-.7],[-1.4,-1.0,-.9],[-1.7,-1.04,-1.3]],.035,P.white,all);
  return {group:all,pivot};
 }
 function cameraScene(k){root(k);return securityCamera()}
 let cam=cameraScene('camera-hero');const heroCamera=cam;updates['camera-hero'].push(u=>heroCamera.pivot.rotation.x=smooth(Math.min(1,u*1.4))*1.45);label('camera-hero','Lens tilts down',[0,2.45,0]);
 function room(){const room=new T.Group();g.add(room);rb(8,.2,6,P.wood,0,-1.45,0,.06,room);for(let i=0;i<16;i++)rb(.014,.005,5.9,P.black,(i-7.5)*.48,-1.345,0,.005,room);rb(5.65,4,.12,P.white,-1.175,.55,-3,.03,room);rb(.55,4,.12,P.white,3.725,.55,-3,.03,room);rb(1.8,.8,.12,P.white,2.55,2.15,-3,.03,room);rb(.12,4,6,P.white,-4,.55,0,.03,room);
  const sofa=new T.Group();room.add(sofa);sofa.position.set(.4,-.9,.8);rb(3.4,.65,1.25,P.cloth,0,0,0,.2,sofa);rb(3.4,1.2,.35,P.cloth,0,.6,-.5,.18,sofa);for(let x of [-1.55,1.55])rb(.35,.9,1.4,P.cloth,x,.25,0,.14,sofa);for(let x of [-1,1])for(let z of [-.38,.38])cy(.07,.3,P.wood,x,-.4,z,sofa);rb(1.4,.18,1,P.wood,.6,-.75,2.4,.1,room);for(let x of [.1,1.1])for(let z of [2.1,2.7])cy(.04,.7,P.black,x,-1.1,z,room);
  rb(1.6,.12,.8,P.wood,-2.5,-.4,-1.8,.05,room);for(let x of [-3.1,-1.9])for(let z of [-2.05,-1.55])cy(.04,.9,P.black,x,-.86,z,room);
  const doorPivot=new T.Group();room.add(doorPivot);doorPivot.position.set(1.7,-1.35,-2.9);rb(1.65,3.1,.12,P.wood,.825,1.55,0,.05,doorPivot);for(let yy of [.8,2.2])rb(1.25,.9,.06,P.white,.825,yy,.09,.02,doorPivot);let knob=cy(.07,.17,P.gold,1.4,1.45,.2,doorPivot);knob.rotation.x=Math.PI/2;
  const cc=securityCamera(room,.46);cc.group.position.set(-2.5,.12,-1.8);
  const lamp=new T.Group();room.add(lamp);lamp.position.set(-2.7,-1.1,1.3);cy(.32,.08,P.black,0,0,0,lamp);cy(.035,2.5,P.gold,0,1.25,0,lamp);mesh(new T.ConeGeometry(.48,.55,48,1,true),P.white,0,2.5,0,lamp);
  return {group:room,door:doorPivot,camera:cc};}
 root('room-arrival');let rr=room();const arrivalRoom=rr;updates['room-arrival'].push(u=>{arrivalRoom.door.rotation.y=-smooth(Math.min(1,u*1.6))*1.25;arrivalRoom.camera.pivot.rotation.x=smooth(Math.max(0,Math.min(1,(u-.25)*1.8)))*1.45});label('room-arrival','Household return → lens down',[0,3,0]);
 cam=cameraScene('camera-tilt');const head=cam.pivot;updates['camera-tilt'].push(u=>head.rotation.x=smooth(u)*1.45);label('camera-tilt','Physical movement',[0,2.5,0]);
 root('home-control');let hp=phone('home',true);hp.group.position.set(-1.9,0,0);hp.group.scale.setScalar(.8);cam=securityCamera(g,.8);cam.group.position.set(1.3,-.5,0);const ctrl=cam,homeOn=hp.map,homeDown=screenTexture('home',false);updates['home-control'].push(u=>{ctrl.pivot.rotation.x=smooth(u)*1.45;hp.screen.material[4].map=u>.6?homeDown:homeOn;hp.screen.material[4].needsUpdate=true});label('home-control','Schematic Home control',[-1.9,2.5,0]);
 cam=cameraScene('camera-detail');cam.pivot.rotation.x=.2;updates['camera-detail'].push(u=>cam.group.rotation.y=-.15+.3*u);label('camera-detail','Announced October · report 8 December',[0,2.6,0]);
 root('home-resolve');rr=room();rr.door.rotation.y=-1.0;rr.camera.pivot.rotation.x=1.45;label('home-resolve','Lens faces down',[0,3,0]);
 for(const o of Object.values(roots))o.visible=false;
 return {roots,labels,set(k,u,t){for(const [name,o]of Object.entries(roots))o.visible=name===k;updates[k]?.forEach(fn=>fn(u,t));return roots[k]}};
}
