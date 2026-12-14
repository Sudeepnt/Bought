/* Fresh geometry for the six review edits. No imports from the previous theme library. */
function buildScenes(T,scene,D){
 const roots={},anim={},labels={};let g;
 const mat=(c,metal=.25)=>new T.MeshStandardMaterial({color:c,metalness:metal,roughness:.38});
 const P={copper:mat('#cc714b',.7),silver:mat('#bdc7cb',.75),dark:mat('#283539',.6),white:mat('#eeeee6'),accent:mat(D.accent),glass:new T.MeshStandardMaterial({color:D.accent,transparent:true,opacity:.18,metalness:.3,roughness:.1}),red:mat('#e04c43'),blue:mat('#6792ee'),gold:mat('#efc775',.6)};
 function root(k){g=new T.Group();scene.add(g);roots[k]=g;anim[k]=[];labels[k]=[];return g}
 function mesh(geo,m,x=0,y=0,z=0,parent=g){const o=new T.Mesh(geo,m);o.position.set(x,y,z);parent.add(o);return o}
 const box=(w,h,d,m,x=0,y=0,z=0,p=g)=>mesh(new T.BoxGeometry(w,h,d),m,x,y,z,p);
 const ball=(r,m,x=0,y=0,z=0,p=g)=>mesh(new T.SphereGeometry(r,24,16),m,x,y,z,p);
 const cyl=(r,h,m,x=0,y=0,z=0,p=g)=>mesh(new T.CylinderGeometry(r,r,h,40),m,x,y,z,p);
 const tor=(r,t,m,x=0,y=0,z=0,p=g)=>mesh(new T.TorusGeometry(r,t,12,64),m,x,y,z,p);
 function link(a,b,r,m,p=g){const v=new T.Vector3(...b).sub(new T.Vector3(...a)),o=cyl(r,v.length(),m,0,0,0,p);o.position.copy(new T.Vector3(...a).add(new T.Vector3(...b)).multiplyScalar(.5));o.quaternion.setFromUnitVectors(new T.Vector3(0,1,0),v.normalize());return o}
 function tube(points,r,m,p=g){return mesh(new T.TubeGeometry(new T.CatmullRomCurve3(points.map(x=>new T.Vector3(...x))),60,r,8,false),m,0,0,0,p)}
 function tag(k,text,p){labels[k].push({text,p:new T.Vector3(...p)})}
 function fn(k,f){const target=roots[k];anim[k].push((u,t)=>{const prev=g;g=target;try{f(u,t)}finally{g=prev}})}
 function pillars(k,count){for(let i=0;i<count;i++){const x=(i-(count-1)/2)*1.6;box(.12,3,.12,P.dark,x,0,0);box(.12,3,.12,P.dark,x,0,1.8);box(.12,.12,1.92,P.dark,x,1.45,.9)}}
 root('coil-gap');
 const rot=new T.Group();g.add(rot);rot.position.z=1.5;
 for(let j=0;j<7;j++){tor(1.3+j*.035,.035,P.copper,0,0,-1);tor(1.3+j*.035,.035,P.gold,0,0,.0,rot)}
 cyl(.4,3,P.silver).rotation.x=Math.PI/2;
 for(let i=0;i<10;i++){const a=i/10*Math.PI*2;const pts=[[-.25+1.5*Math.cos(a),1.5*Math.sin(a),-1],[1.8*Math.cos(a),1.8*Math.sin(a),.3],[1.5*Math.cos(a),1.5*Math.sin(a),1.5]];tube(pts,.012,P.blue)}
 tag('coil-gap','Stationary coil',[-2.1,1.8,-1]);tag('coil-gap','Spinning rotor',[1.7,1.8,1.5]);fn('coil-gap',(u,t)=>{rot.rotation.z=t*1.4;g.rotation.y=-.3+.2*u});
 root('contact-wear');
 for(let i=-1;i<=1;i++){const o=cyl(1.15,.25,P.copper,0,i*.45,0);o.rotation.z=Math.PI/2}
 cyl(.28,4.8,P.silver).rotation.z=Math.PI/2;
 const brushes=[];for(let i=-1;i<=1;i++)brushes.push(box(.8,.5,.7,P.dark,i*.45,1.35,.0));
 tag('contact-wear','Sliding contacts removed',[1.8,2,0]);fn('contact-wear',(u,t)=>{brushes.forEach((b,i)=>b.position.y=1.4+u*1.4);g.rotation.z=.1});
 root('cutaway-assembly');
 cyl(.3,6,P.silver).rotation.z=Math.PI/2;
 const sectors=[];for(let i=0;i<12;i++){let a=i/12*Math.PI*2;const o=box(3,.25,.55,i%2?P.copper:P.dark,0,Math.cos(a)*1.2,Math.sin(a)*1.2);o.rotation.x=-a;sectors.push(o)}
 for(let x of [-2,2]){const o=tor(1.7,.16,P.silver,x,0,0);o.rotation.y=Math.PI/2}
 tag('cutaway-assembly','Windings',[0,1.9,0]);fn('cutaway-assembly',(u,t)=>{g.rotation.x=.15+u*.5;sectors.forEach((o,i)=>{let a=i/12*Math.PI*2;o.position.y=Math.cos(a)*(1.2+.3*Math.sin(u*Math.PI));o.position.z=Math.sin(a)*(1.2+.3*Math.sin(u*Math.PI))})});
 root('rotor-bench');
 box(7,.35,3,P.white,0,-1.4,0);box(1.8,1.6,1.8,P.dark,-1.8,-.4,0);box(1.3,1.4,1.6,P.silver,1.5,-.5,0);link([-2,0,0],[2,0,0],.16,P.copper);const disc=cyl(.7,.15,P.gold,.1,0,0);disc.rotation.z=Math.PI/2;
 for(let x of [-2.7,2.7])for(let z of [-1,1])box(.18,.8,.18,P.dark,x,-1.9,z);
 tag('rotor-bench','Reliability test bench',[0,2,0]);fn('rotor-bench',(u,t)=>{disc.rotation.x=t*3;g.rotation.y=.3-u*.25});
 root('motor-end');
 const ribbon=[];for(let i=0;i<64;i++){let a=i/63*Math.PI*7;ribbon.push([Math.cos(a)*(1+ i/90),Math.sin(a)*(1+i/90),i/14-2.2])}tube(ribbon,.08,P.copper);link([0,0,-3.5],[0,0,3.5],.12,P.silver);fn('motor-end',(u,t)=>{g.rotation.z=t*.4;g.rotation.y=.6});
 root('construction-section');
 box(6,.4,4,P.dark,0,-1.6,0);cyl(1.65,.35,P.white,0,-1.25,0);cyl(1.4,2.3,P.silver,0,0,0);const cap=ball(1.4,P.white,0,1.15,0);cap.scale.y=.5;
 for(let i=0;i<12;i++){let a=i/12*Math.PI*2;link([Math.cos(a)*1.6,-1.2,Math.sin(a)*1.6],[Math.cos(a)*1.6,1.2,Math.sin(a)*1.6],.025,P.dark)}
 box(.15,4.6,.15,P.accent,-2.7,.7,-.7);box(4,.15,.15,P.accent,-1,3,-.7);link([.7,3,-.7],[.7,1,-.7],.02,P.dark);tag('construction-section','Reactor containment',[0,2,1.7]);fn('construction-section',(u,t)=>{cap.position.y=1.5-.35*u;g.rotation.y=-.15+.3*u});
 root('approval-gates');
 const gates=[];for(let i=0;i<4;i++){let x=(i-1.5)*2.0;box(.15,2.5,.15,P.accent,x,0,0);box(.15,2.5,.15,P.accent,x+1.1,0,0);box(1.25,.15,.15,P.accent,x+.55,1.25,0);let b=box(1.1,2,.08,P.silver,x+.55,0,0);gates.push(b);tag('approval-gates',['Finance','Sites','Workforce','Approvals'][i],[x+.5,1.7,0])}fn('approval-gates',(u,t)=>{gates.forEach((b,i)=>b.rotation.y=Math.max(0,Math.min(1,u*4-i))*.9);g.rotation.y=.05});
 root('calendar-depth');
 for(let i=0;i<8;i++){let page=box(2.2,2.7,.07,i%2?P.white:P.silver,(i-3.5)*.65,0,-i*.35);page.rotation.y=-.25+i*.06;for(let j=0;j<4;j++)box(1.4,.07,.02,P.accent,(i-3.5)*.65,j*.35-.4,-i*.35+.045)}
 fn('calendar-depth',(u,t)=>{g.rotation.y=-.4+.6*u});
 root('grid-switch');
 box(5,.4,3,P.white,0,-1.3,0);for(let x of [-1.5,1.5])cyl(.45,.8,P.silver,x,-.7,0);let lever=box(3,.15,.3,P.copper,0,-.1,0);tag('grid-switch','Commissioned power',[0,2,0]);fn('grid-switch',(u,t)=>{lever.rotation.z=(1-u)*.5;lever.position.y=-.1+Math.sin((1-u)*.5)*1.5});
 root('france-end');
 for(let i=0;i<8;i++){let x=(i%4-1.5)*1.4,z=(Math.floor(i/4)-.5)*1.8;box(.85,.18,.85,P.accent,x,-.6,z);link([x,-.5,z],[x,.5,z],.035,P.silver);tor(.34,.045,P.dark,x,.5,z).rotation.x=Math.PI/2}
 fn('france-end',(u,t)=>{g.rotation.y=-.3+u*.45});
 root('capital-split');
 for(let i=0;i<6;i++){const o=box(.8,1.7,1.4,i<5?P.accent:P.silver,(i-2.5)*1.15,-.7,0);fn('capital-split',(u,t)=>o.scale.y=.6+.4*Math.min(1,u*3-i*.12))}
 tag('capital-split','$300m equity',[-1,1.7,0]);tag('capital-split','$60m debt',[3.5,1.7,0]);
 root('sensor-frustum');
 const lens=cyl(.7,1.2,P.dark,-2.8,0,0);lens.rotation.z=Math.PI/2;tor(.5,.1,P.accent,-2.1,0,0).rotation.y=Math.PI/2;
 for(let y of [-1.8,1.8])for(let z of [-2,2])link([-2,0,0],[3,y,z],.02,P.accent);
 for(let x=0;x<5;x++)for(let z=0;z<5;z++)ball(.045,P.accent,1+x*.45,Math.sin(x+z)*.4,(z-2)*.75);
 tag('sensor-frustum','Sensor data',[2,2.1,0]);fn('sensor-frustum',(u,t)=>g.rotation.y=.1+.15*Math.sin(t));
 root('production-jig');
 box(7,.4,3,P.silver,0,-1.7,0);for(let i=0;i<6;i++){let x=(i-2.5)*1.1;let o=cyl(.17,2.7,P.dark,x,-1.35,0);o.rotation.x=Math.PI/2}
 let fixture=box(3,.3,1.8,P.accent,0,-.6,0);for(let x of [-2,2]){box(.2,3,.2,P.dark,x,0,-1.3);link([x,1.4,-1.3],[x/2,1.6,0],.12,P.silver)}tag('production-jig','Proposed manufacturing',[0,2.5,0]);fn('production-jig',(u,t)=>fixture.position.x=(u-.5)*1.4);
 root('terrain-slice');
 const terrain=new T.PlaneGeometry(7,5,26,20);terrain.rotateX(-Math.PI/2);for(let i=0;i<terrain.attributes.position.count;i++){let x=terrain.attributes.position.getX(i),z=terrain.attributes.position.getZ(i);terrain.attributes.position.setY(i,Math.sin(x*1.4)*Math.cos(z)*.45)}terrain.computeVertexNormals();mesh(terrain,P.dark,0,-.8,0);
 for(let i=0;i<8;i++){let x=(i-3.5)*.8;ball(.1,P.accent,x,.1+Math.sin(x*1.4)*.45,Math.sin(x)*.7)}fn('terrain-slice',(u,t)=>g.rotation.y=-.25+.4*u);
 root('rain-test');
 const drops=[];for(let i=0;i<50;i++){let x=((i*7)%17)/2-4,z=((i*11)%19)/3-3,o=link([x,0,z],[x+.05,.4,z],.012,P.blue);drops.push(o)}box(6,.2,4,P.dark,0,-1.4,0);tag('rain-test','Performance needs testing',[0,2.5,0]);fn('rain-test',(u,t)=>drops.forEach((o,i)=>o.position.y=2-((t*3+i*.37)%3.5)));
 root('overland-end');
 box(5,.2,2,P.dark,0,-1.4,0);link([0,-1.3,0],[0,1.8,0],.06,P.silver);const arm=box(5,.12,.12,P.accent,0,1.6,0);for(let x of [-2,2]){link([x,1.6,0],[x,.2,0],.025,P.silver);cyl(.75,.12,P.silver,x,.2,0)}tag('overland-end','Funding is one measure',[0,2.6,0]);fn('overland-end',(u,t)=>arm.rotation.z=Math.sin(t)*.05);
 root('record-spool');
 for(let x of [-1.4,1.4]){let reel=cyl(.9,.22,P.white,x,0,0);reel.rotation.x=Math.PI/2;for(let i=0;i<5;i++){let a=i/5*6.28;ball(.13,P.red,x+Math.cos(a)*.55,Math.sin(a)*.55,.15)}}tube([[-1.4,-.8,0],[0,-1.1,0],[1.4,-.8,0]],.04,P.dark);tag('record-spool','Capture',[0,2,0]);fn('record-spool',(u,t)=>g.rotation.z=.06*Math.sin(t));
 root('cloud-pages');
 for(let i=0;i<5;i++){let page=box(2.5,1.7,.05,P.white,(i-2)*.2,(i-2)*.35,-i*.1);for(let j=0;j<3;j++)box(1.9,.07,.03,P.dark,(i-2)*.2,(i-2)*.35+(j-1)*.3,-i*.1+.05)}
 for(let i=0;i<4;i++)ball(.45,P.accent,(i-1.5)*.45,2,0);tag('cloud-pages','Cloud processing',[0,3,0]);fn('cloud-pages',(u,t)=>g.rotation.y=-.3+.6*u);
 root('permission-switch');
 box(3,1.6,.6,P.dark,0,0,0);const slider=cyl(.6,.3,P.red,-.7,0,.5);slider.rotation.x=Math.PI/2;tag('permission-switch','Consent comes first',[0,2,0]);fn('permission-switch',(u,t)=>slider.position.x=-.7+1.4*Math.min(u*.7,1));
 root('folded-shell');
 const shell=box(2.5,4.2,.4,P.dark,0,0,-.5);const cell=box(1.9,2.8,.22,P.accent,0,-.1,.1);const cover=box(2.5,4.2,.12,P.white,0,0,.7);tag('folded-shell','Battery cell',[0,2.5,0]);fn('folded-shell',(u,t)=>{shell.position.z=-.7-.3*u;cover.position.z=.5+.4*u;g.rotation.y=.5+.2*u});
 root('charge-valve');
 const phone=box(1.4,2.6,.2,P.dark,-1.4,.3,0),battery=box(1.3,1.8,.6,P.accent,1.4,-.1,0);link([-1.4,-1.2,0],[1.4,-1.2,0],.05,P.silver);const pulse=ball(.15,P.gold,0,-1.2,0);tag('charge-valve','Phone first',[-1.4,2.2,0]);tag('charge-valve','Case next',[1.4,1.5,0]);fn('charge-valve',(u,t)=>pulse.position.x=-1.4+((u*1.8)%1)*2.8);
 root('pocket-gauge');
 box(3.6,3.5,.12,P.white,0,-.4,0);for(let i=0;i<3;i++)box(.05,3.5,.2,P.accent,(i-1)*1.6,-.4,.12);const block=box(2.2,3.3,.7,P.dark,0,.2,.6);tag('pocket-gauge','Added material',[0,2.7,0]);fn('pocket-gauge',(u,t)=>{block.position.y=.4-u*.55;g.rotation.y=.2+.15*u});
 root('laser-trap');
 box(4,.3,3,P.dark,0,-1.3,0);for(let i=0;i<5;i++)for(let j=0;j<4;j++){let x=(i-2)*.65,z=(j-1.5)*.65;ball(.07,P.gold,x,0,z);link([x,2,z],[x,0,z],.008,P.accent)}
 tag('laser-trap','Neutral atoms',[0,2.7,0]);fn('laser-trap',(u,t)=>g.rotation.y=-.35+.5*u);
 root('vacuum-line');
 const chamber=cyl(1,2,P.silver,0,0,0);chamber.rotation.z=Math.PI/2;for(let x of [-1.2,1.2]){let f=cyl(1.15,.15,P.dark,x,0,0);f.rotation.z=Math.PI/2;for(let i=0;i<10;i++){let a=i/10*6.28;ball(.07,P.gold,x,Math.sin(a)*1,Math.cos(a)*1)}}
 for(let z of [-1.4,1.4])link([0,0,0],[0,0,z],.35,P.silver);tag('vacuum-line','From research to systems',[0,2.4,0]);fn('vacuum-line',(u,t)=>g.rotation.y=.3+.4*u);
 root('logical-check');
 for(let i=0;i<9;i++){let a=i/9*6.28;let b=ball(.14,P.gold,Math.cos(a)*1.8,Math.sin(a)*1.8,0);link([Math.cos(a)*1.8,Math.sin(a)*1.8,0],[0,0,.8],.015,P.accent)}ball(.4,P.accent,0,0,.8);tag('logical-check','Dependable computation',[0,3,0]);fn('logical-check',(u,t)=>g.rotation.y=-.3+.5*u);
 for(const [k,v] of Object.entries(roots)){v.visible=false;v.scale.setScalar(D.h>D.w?1.8:1.12)}
 return {draw(k,u,t){for(const [name,v]of Object.entries(roots))v.visible=name===k;if(!roots[k])return [];anim[k].forEach(f=>f(u,t));return labels[k].map(x=>({text:x.text,p:roots[k].localToWorld(x.p.clone())}))}};
}
