window.createRecordScenes=function(T,scene,P){
 const roots={},mat=(c,m=.25,r=.45)=>new T.MeshStandardMaterial({color:c,metalness:m,roughness:r}),navy=mat('#183244',.6),silver=mat('#bcccd0',.7),gold=mat('#d69b47',.6),white=mat('#e7eee9',.15),red=mat('#cf5038'),led=new T.MeshBasicMaterial({color:'#6bf1e4'});
 const group=k=>{const g=new T.Group();roots[k]=g;scene.add(g);return g};
 function box(g,w,h,d,m,x=0,y=0,z=0){const q=new T.Mesh(new T.BoxGeometry(w,h,d),m);q.position.set(x,y,z);g.add(q);return q}
 function cylinder(g,r,h,m,x=0,y=0,z=0){const q=new T.Mesh(new T.CylinderGeometry(r,r,h,64),m);q.position.set(x,y,z);g.add(q);return q}
 function tube(g,points,m,r=.06){const curve=new T.CatmullRomCurve3(points.map(v=>new T.Vector3(...v)));const q=new T.Mesh(new T.TubeGeometry(curve,40,r,8,false),m);g.add(q);return q}
 // Reusable theme 1: polished silicon wafer, diced tiles and a die pick-up.
 const wafer=group('wafer');cylinder(wafer,7.5,.5,navy,0,0,0);cylinder(wafer,7.1,.14,silver,0,.32,0);const colors=['#697ca9','#9a91b3','#5c9ea7','#b59b91'],tiles=[];let picked;
 for(let x=-6;x<=6;x+=1.2)for(let z=-6;z<=6;z+=1.2){if(Math.hypot(x,z)>6.5)continue;const q=box(wafer,1.08,.12,1.08,mat(colors[tiles.length%4],.7,.23),x,.48,z);box(q,.8,.03,.04,gold,0,.08,-.25);box(q,.04,.03,.7,gold,.2,.08,0);tiles.push(q);if(Math.abs(x)<.05&&Math.abs(z)<.05)picked=q}
 const arm=new T.Group();wafer.add(arm);cylinder(arm,.15,3,silver,0,2.8,0);cylinder(arm,.42,.16,navy,0,1.3,0);box(arm,5,.3,.3,silver,2.4,4.2,0);cylinder(arm,.6,.7,gold,4.8,4.2,0);
 for(let i=0;i<8;i++)box(wafer,.15,.07,.6,gold,7.1*Math.sin(i*Math.PI/4),.32,7.1*Math.cos(i*Math.PI/4));
 // Reusable theme 2: conceptual export-control checkpoint; never a claimed route.
 const checkpoint=group('checkpoint');box(checkpoint,17,.3,10,navy,0,-.4,0);for(let z of [-4,4])for(let x=-7;x<8;x+=2)box(checkpoint,1,.04,.12,gold,x,-.2,z);
 const crates=[];for(let i=0;i<3;i++){const g=new T.Group();checkpoint.add(g);g.position.set(-4.8+i*3.7,.9,0);box(g,2.8,2.2,2.8,i===2?navy:white);box(g,2.95,.12,2.95,silver,0,1.15,0);box(g,.3,2.3,2.9,gold,-.8,0,0);box(g,1.25,.7,.035,navy,.3,.1,1.43);for(let n=0;n<8;n++)box(g,.045,.48,.045,white,-.2+n*.12,.1,1.47);crates.push(g)}
 const barrier=new T.Group();checkpoint.add(barrier);barrier.position.set(6.5,1.6,0);box(barrier,.6,3.8,.6,silver,0,.3,0);const beam=box(barrier,.28,.3,8,red,0,1.6,0);for(let z=-3.5;z<4;z+=1)box(beam,.025,.32,.48,white,.15,0,z);const scanning=box(checkpoint,12,.045,3.6,new T.MeshBasicMaterial({color:'#68ecea',transparent:true,opacity:.2}),0,2,0);
 // Reusable theme 3: physical buyer-chain architecture, not network wallpaper.
 const network=group('network');box(network,25,.2,12,navy,0,-.4,0);const grid=new T.GridHelper(26,26,0x6d9da8,0x284c5d);grid.position.y=-.26;network.add(grid);const stages=[];
 for(let i=0;i<3;i++){const g=new T.Group();network.add(g);g.position.x=(i-1)*8;stages.push(g);cylinder(g,3,.3,silver,0,0,0);cylinder(g,2.85,.05,navy,0,.18,0)}
 // Upstream chip supplier: die block and silicon package.
 box(stages[0],3,.4,3,gold,0,.6,0);box(stages[0],1.8,.35,1.8,mat('#6c95ae',.7),0,1,0);for(let i=0;i<8;i++){box(stages[0],.15,.1,.5,silver,-1.2+i*.35,.55,1.65);box(stages[0],.15,.1,.5,silver,-1.2+i*.35,.55,-1.65)}
 // Computer maker: miniature factory, sawtooth roof, assembly bays.
 box(stages[1],4,1.8,3.2,white,0,1.15,0);for(let i=0;i<4;i++){const roof=box(stages[1],1.2,.15,3.4,silver,-1.5+i,2.2,0);roof.rotation.z=.28;box(stages[1],.7,.55,.05,led,-1.5+i,1.25,1.65)}cylinder(stages[1],.28,3,white,1.5,2.2,-1);
 // Final buyer stage: external data-centre model, separate from old rack shots.
 box(stages[2],4.1,3.6,3.2,white,0,2,0);for(let j=0;j<5;j++)for(let i=0;i<4;i++)box(stages[2],.65,.35,.08,led,-1.4+i*.95,.65+j*.65,1.66);for(let i=0;i<4;i++)cylinder(stages[2],.36,.3,silver,-1.4+i*.9,3.95,0);
 const paths=[];for(let i=0;i<2;i++){tube(network,[[-5+i*8,.28,0],[-4+i*8,.35,0],[-3+i*8,.28,0]],led,.09);const q=new T.Mesh(new T.SphereGeometry(.16,16,12),gold);network.add(q);paths.push(q)}
 // Reusable theme 4: provenance cards: a visible first sale, then an open question.
 const trace=group('trace');const cards=[];for(let i=0;i<3;i++){const g=new T.Group();trace.add(g);g.position.set((i-1)*6.3,1,i===1?-1:0);box(g,4.8,.3,6,silver);box(g,4.45,.06,5.65,navy,0,.2,0);for(let n=0;n<10;n++)box(g,.12,.055,1.3,n%3===0?gold:white,-1.7+n*.36,.25,-1.2);for(let j=0;j<3;j++)box(g,3.5-j*.6,.04,.13,white,0,.25,.7+j*.5);cards.push(g)}
 const incomplete=[];for(let i=0;i<2;i++)for(let j=0;j<7;j++){const dash=box(trace,.18,.1,.12,led,-3.8+i*6.3+j*.27,.8,0);incomplete.push(dash)}
 const palettes={wafer:{bg:'#f2eee5',ink:'#183743',accent:'#a44b2b'},checkpoint:{bg:'#0a2231',ink:'#edf4ed',accent:'#ffc56e'},network:{bg:'#102f45',ink:'#edf4ed',accent:'#6be7e1'},trace:{bg:'#281c2b',ink:'#f5e9e5',accent:'#ffa879'}};
 return {palettes,hide(){Object.values(roots).forEach(g=>g.visible=false)},labels(k){if(k==='network')return stages.map((object,i)=>({text:['Nvidia','Computer makers','Data centres'][i],object,point:new T.Vector3(0,[1.6,3.6,4.7][i],0)}));if(k==='wafer')return [{text:'Silicon die',object:picked,point:new T.Vector3(0,.5,0)}];if(k==='checkpoint')return [{text:'Export controls',object:barrier,point:new T.Vector3(0,4,0)}];return cards.map((object,i)=>({text:['First sale','Next buyer','Tracking?'][i],object,point:new T.Vector3(0,.6,0)}))},draw(k,shot,u,t,camera){Object.entries(roots).forEach(([name,g])=>g.visible=name===k);const e=1-(1-u)**3;
 if(k==='wafer'){wafer.rotation.y=-.3+t*.075;picked.position.y=.48+(shot==='lift'?2.6*e:0);arm.visible=shot==='lift';arm.position.y=shot==='lift'?picked.position.y-.4:0;const macro=shot==='macro'||shot==='detail';camera.position.set(macro?8:18,macro?18:23,P?(macro?29:35):(macro?23:26));camera.position.multiplyScalar(1-.065*e);camera.lookAt(0,1.1,0)}
 if(k==='checkpoint'){checkpoint.rotation.y=-.35+.13*u;beam.rotation.x=shot==='ledger'?.85*(1-e):0;crates.forEach((g,i)=>g.position.x=-4.8+i*3.7+(shot==='ledger'?.55*e:0));scanning.position.y=.5+2.5*(.5+.5*Math.sin(t*5));camera.position.set(22,P?24:18,P?39:29);camera.position.multiplyScalar(1-.06*e);camera.lookAt(0,1,0)}
 if(k==='network'){network.rotation.y=shot==='overview'?-.18+.13*u:shot==='switch'?.3:-.08;const target=shot==='factory'?0:shot==='datacentre'||shot==='switch'?8:0;camera.position.set(target+(shot==='overview'?23:15),shot==='overview'?25:18,P?(shot==='overview'?64:34):(shot==='overview'?39:26));camera.position.multiplyScalar(1-.06*e);camera.lookAt(target,1.3,0);stages.forEach((g,i)=>g.position.y=(i===1&&shot==='factory'||i===2&&shot==='datacentre')?.2*e:0);paths.forEach((q,i)=>q.position.set(-5+i*8+(t*1.5%2),.45,0))}
 if(k==='trace'){trace.rotation.y=-.25+.2*u;cards.forEach((g,i)=>{g.rotation.z=Math.sin(t*1.4+i)*.02;g.position.y=1+Math.sin(t*1.1+i)*.13});incomplete.forEach((dash,i)=>dash.visible=shot==='linked'||i<7);camera.position.set(15,P?32:24,P?48:30);camera.position.multiplyScalar(1-.08*e);camera.lookAt(0,1,0)}
 }};
};
