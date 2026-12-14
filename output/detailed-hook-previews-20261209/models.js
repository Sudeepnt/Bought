import * as T from 'three';
export function createModels(scene,D){
 const roots={},updates={},labels={};let current;
 const material=(c,m=.6,r=.3)=>new T.MeshStandardMaterial({color:c,metalness:m,roughness:r});
 const p={steel:material('#aebbc0',.9,.23),al:material('#788890',.88,.29),black:material('#111a20',.5,.3),copper:material('#be6a33',.8,.26),gold:material('#d8b963',.8,.2),ceramic:material('#e9e7db',.05,.29),pcb:material('#17434a',.3,.35),blue:material('#3168d8',.5,.2),glass:new T.MeshPhysicalMaterial({color:'#b4e4ef',metalness:0,roughness:.04,transmission:.88,thickness:.3,transparent:true,opacity:.3}),light:new T.MeshStandardMaterial({color:D.duration===30?'#efac6b':'#7ee9df',emissive:D.duration===30?'#b16e25':'#14b9b2',emissiveIntensity:2,metalness:.3,roughness:.3})};
 function root(name){current=new T.Group();current.name=name;scene.add(current);roots[name]=current;updates[name]=[];labels[name]=[];return current}
 function m(geo,mat,x=0,y=0,z=0,par=current){let o=new T.Mesh(geo,mat);o.position.set(x,y,z);o.castShadow=true;o.receiveShadow=true;par.add(o);return o}
 const box=(w,h,d,mat,x=0,y=0,z=0,par=current)=>m(new T.BoxGeometry(w,h,d),mat,x,y,z,par);
 const cyl=(r,h,mat,x=0,y=0,z=0,par=current,seg=48)=>m(new T.CylinderGeometry(r,r,h,seg),mat,x,y,z,par);
 const cx=(r,h,mat,x=0,y=0,z=0,par=current)=>{let o=cyl(r,h,mat,x,y,z,par);o.rotation.z=Math.PI/2;return o};
 const sphere=(r,mat,x=0,y=0,z=0,par=current)=>m(new T.SphereGeometry(r,24,16),mat,x,y,z,par);
 const tor=(rad,t,mat,x=0,y=0,z=0,par=current)=>m(new T.TorusGeometry(rad,t,12,80),mat,x,y,z,par);
 function line(a,b,rad,mat,par=current){let v=new T.Vector3(...b).sub(new T.Vector3(...a)),o=cyl(rad,v.length(),mat,0,0,0,par,12);o.position.copy(new T.Vector3(...a).add(new T.Vector3(...b)).multiplyScalar(.5));o.quaternion.setFromUnitVectors(new T.Vector3(0,1,0),v.normalize());return o}
 function tube(points,rad,mat,par=current){return m(new T.TubeGeometry(new T.CatmullRomCurve3(points.map(v=>new T.Vector3(...v))),80,rad,8,false),mat,0,0,0,par)}
 function boltsX(x,rad,count,par=current){for(let i=0;i<count;i++){let a=i/count*6.283;let o=m(new T.CylinderGeometry(.065,.065,.08,6),p.steel,x,Math.cos(a)*rad,Math.sin(a)*rad,par);o.rotation.z=Math.PI/2}}
 function ringX(rad,t,x,mat,par=current){let o=tor(rad,t,mat,x,0,0,par);o.rotation.y=Math.PI/2;return o}
 function label(name,text,at){labels[name].push({text,at:new T.Vector3(...at)})}
 function update(name,fn){updates[name].push(fn)}
 function winding(par,scale=1){
  let rotor=new T.Group();par.add(rotor);cx(.24,6.3,p.steel,0,0,0,rotor);
  for(let i=0;i<45;i++)cx(.83,.025,i%3?p.al:p.steel,(i-22)*.07,0,0,rotor);
  for(let i=0;i<8;i++){let a=i/8*Math.PI*2,coil=new T.Group();rotor.add(coil);coil.rotation.x=a;
   for(let j=0;j<10;j++){let y=.90+j*.017;let pts=[[-1.6,y,-.21],[-1.76,y,-.12],[-1.76,y,.12],[-1.6,y,.21],[1.6,y,.21],[1.76,y,.12],[1.76,y,-.12],[1.6,y,-.21],[-1.6,y,-.21]];tube(pts,.019,p.copper,coil)}
  }
  for(let x of [-2.1,2.1]){cx(.7,.25,p.black,x,0,0,rotor);ringX(.67,.07,x,p.steel,rotor);boltsX(x,.49,8,rotor)}
  rotor.scale.setScalar(scale);return rotor;
 }
 root('motor');const rotor=winding(current);
 // Open machined shell, cooling ribs, mounting feet and visible end bearings.
 let shell=new T.Group();current.add(shell);
 for(let i=0;i<24;i++){let a=-.5+i/23*Math.PI*1.3,rad=1.5;let o=box(4.4,.06,.28,p.al,0,Math.cos(a)*rad,Math.sin(a)*rad,shell);o.rotation.x=-a}
 for(let x of [-2.3,2.3]){let o=m(new T.TorusGeometry(1.48,.14,12,72,Math.PI*1.45),p.steel,x,0,0,shell);o.rotation.y=Math.PI/2;boltsX(x,1.35,12,shell)}
 for(let x of [-1.6,1.6]){box(.7,.35,2.7,p.al,x,-1.55,0);for(let z of [-1.1,1.1])cyl(.09,.38,p.black,x,-1.5,z)}
 box(1.3,.5,1.1,p.black,1,1.5,-.65);for(let i=0;i<3;i++)tube([[1+i*.12,1.7,-.65],[2+i*.15,2.0,-.9],[2.3,1,-1.3]],.045,p.copper);
 update('motor',(u,t)=>{rotor.rotation.x=.15+t*.35;shell.position.z=-.2*Math.sin(u*Math.PI)});label('motor','Energized windings',[0,1.7,1.3]);
 root('coupler');const spin=new T.Group();current.add(spin);
 for(let x of [-.75,.75]){const par=x>0?spin:current;cx(1.5,.12,p.al,x,0,0,par);cx(.45,.18,p.black,x,0,0,par);boltsX(x,1.3,12,par);for(let j=0;j<18;j++)ringX(.6+j*.031,.014,x+(x>0?-.09:.09),p.copper,par)}
 cx(.18,4,p.steel);for(let i=0;i<8;i++){let a=i/8*6.28;let r=.85+i%2*.12;tube([[-.6,r*Math.sin(a),r*Math.cos(a)],[0,1.12*Math.sin(a),1.12*Math.cos(a)],[.6,r*Math.sin(a),r*Math.cos(a)]],.008,p.light)}
 update('coupler',(u,t)=>spin.rotation.x=t*.8);label('coupler','No sliding electrical contact',[0,1.9,0]);
 root('windings');const wr=winding(current,1.15);update('windings',(u,t)=>wr.rotation.x=.3+t*.2);label('windings','Electromagnet rotor',[0,1.9,0]);
 root('testbench');
 box(8,.3,4,p.al,0,-1.6,0);for(let z of [-1.5,1.5])for(let x of [-3.2,3.2])box(.3,1.4,.3,p.black,x,-2.3,z);
 const mot=winding(current,.58);mot.position.x=-1.8;cx(.8,1.3,p.al,2,0,0);for(let x=1.3;x<2.8;x+=.12)ringX(.86,.035,x,p.al);
 cx(.13,2,p.steel,.3,0,0);for(let x of [-1.9,2]){box(.7,.8,1.7,p.black,x,-.8,0);for(let z of [-.65,.65])cyl(.07,.13,p.steel,x,-1.15,z)}
 for(let i=0;i<3;i++)tube([[-1.8+i*.15,.3,-.6],[-2.3+i*.2,1.3,-1],[-3.7,1.1,-1.4],[-3.5,-.7,-1.6]],.036,[p.copper,p.blue,p.black][i]);
 box(1.3,1.0,.18,p.black,3.3,1.5,-1.2);box(1.1,.8,.03,p.pcb,3.3,1.5,-1.1);for(let i=0;i<6;i++)box(.04,.04,.04,p.light,2.9+i*.15,1.45+Math.sin(i)*.22,-1.06);
 update('testbench',(u,t)=>mot.rotation.x=t*.35);label('testbench','Endurance and control',[1,2.2,0]);
 root('drivetrain');
 const wheels=[];for(let z of [-2.2,2.2]){const wheel=new T.Group();current.add(wheel);wheel.position.z=z;const tire=tor(1.12,.32,p.black,0,0,0,wheel);for(let i=0;i<10;i++){let a=i/10*6.28;let spoke=box(.12,1,.12,p.steel,Math.sin(a)*.55,Math.cos(a)*.55,.08,wheel);spoke.rotation.z=-a}tor(.89,.08,p.al,0,0,.15,wheel);for(let i=0;i<42;i++){let a=i/42*6.28;let tread=box(.17,.12,.6,p.black,Math.sin(a)*1.4,Math.cos(a)*1.4,0,wheel);tread.rotation.z=-a}wheels.push(wheel)}
 line([0,0,-2.2],[0,0,2.2],.12,p.steel);const gear=cyl(.65,1.1,p.al);gear.rotation.x=Math.PI/2;for(let i=0;i<16;i++){let a=i/16*6.28;let tooth=box(.12,.22,.6,p.steel,Math.cos(a)*.68,Math.sin(a)*.68,0);tooth.rotation.z=a}cx(.37,2.0,p.al,1.3,0,0);cx(.12,2,p.steel,2.2,0,0);for(let i=0;i<16;i++)ringX(.39,.02,.4+i*.09,p.al);update('drivetrain',(u,t)=>wheels.forEach(w=>w.rotation.z=t*.4));label('drivetrain','Representative powertrain',[0,2,0]);
 // Precision optical hardware: perforated breadboard, kinematic mounts, lenses,
 // vacuum chamber, fasteners, cable routing and separate control electronics.
 function breadboard(w,d){box(w,.22,d,p.al,0,-1.1,0);for(let x=-w/2+.3;x<w/2;x+=.38)for(let z=-d/2+.3;z<d/2;z+=.38){let h=cyl(.034,.015,p.black,x,-.981,z,undefined,8)}}
 function optic(x,z,y=0,angle=0){cyl(.11,.9,p.steel,x,-.5,z);cyl(.24,.12,p.black,x,-.89,z);let frame=new T.Group();current.add(frame);frame.position.set(x,y,z);frame.rotation.y=angle;box(.74,.74,.18,p.black,0,0,0,frame);let l=cyl(.28,.08,p.gold,0,0,.11,frame);l.rotation.x=Math.PI/2;let gl=cyl(.22,.085,p.glass,0,0,.16,frame);gl.rotation.x=Math.PI/2;for(let a of [-1,1])for(let b of [-1,1]){let screw=cyl(.035,.1,p.steel,a*.28,b*.28,.12,frame);screw.rotation.x=Math.PI/2}for(let a of [-1,1]){let screw=cyl(.08,.18,p.steel,a*.42,0,0,frame);screw.rotation.z=Math.PI/2}}
 function vacuum(x=0,z=0){const ch=new T.Group();current.add(ch);ch.position.set(x,0,z);let body=m(new T.CylinderGeometry(.63,.63,1.4,64,1,true),p.steel,0,0,0,ch);body.name='vacuum-body';body.rotation.x=Math.PI/2;for(let zz of [-.78,.78]){let flange=tor(.675,.16,p.al,0,0,zz,ch);flange.scale.z=.4;let window=cyl(.52,.14,p.glass,0,0,zz*1.02,ch);window.rotation.x=Math.PI/2;for(let i=0;i<12;i++){let a=i/12*6.28;let screw=cyl(.047,.18,p.steel,Math.cos(a)*.70,Math.sin(a)*.70,zz,ch);screw.rotation.x=Math.PI/2}}
 for(let sign of [-1,1]){line([sign*.63,0,0],[sign*1.1,0,0],.25,p.steel,ch);let flange=cyl(.44,.13,p.al,sign*1.1,0,0,ch);flange.rotation.z=Math.PI/2;let wi=cyl(.27,.15,p.glass,sign*1.12,0,0,ch);wi.rotation.z=Math.PI/2}cyl(.18,.6,p.al,0,-.9,0,ch);return ch}
 root('opticalbench');breadboard(5.5,8);
 const coords=[[-1.6,-2.5],[-.4,-2.3],[1.2,-1.5],[-1.4,0],[1.5,.3],[-1.3,2.3],[.3,2.7]];coords.forEach(([x,z],i)=>optic(x,z,0,i*.23));vacuum(.5,.8);
 tube([[-1.6,.05,-2.5],[-.4,.05,-2.3],[1.2,.05,-1.5],[.5,.05,.8]],.012,p.light);tube([[-1.3,.07,2.3],[-1.4,.07,0],[.5,.07,.8]],.008,p.light);
 for(let i=0;i<4;i++)tube([[-2.4,-.8,-2+i*.3],[-2.8,-.5,-1+i*.5],[-2.7,-.7,2.5+i*.1],[1.8,-.8,3.2-i*.2]],.018,[p.copper,p.blue,p.black,p.gold][i]);
 label('opticalbench','Light controls the atoms',[.2,1.5,.5]);
 root('trap');breadboard(4.7,4.7);const ch=vacuum(0,0);ch.scale.setScalar(1.55);ch.traverse(o=>{if(o.name==='vacuum-body')o.material=p.glass});
 for(let x of [-1.8,1.8])optic(x,0,0,Math.PI/2);for(let z of [-1.8,1.8])optic(0,z,0,0);
 line([-2,0,0],[2,0,0],.01,p.light);line([0,0,-2],[0,0,2],.01,p.light);
 const atoms=[];for(let i=0;i<5;i++)for(let j=0;j<5;j++){let o=sphere(.057,p.light,(i-2)*.21,.05,(j-2)*.21);atoms.push(o)}update('trap',(u,t)=>atoms.forEach((o,i)=>o.scale.setScalar(.8+.2*Math.sin(t*2+i))));label('trap','Neutral atoms · conceptual',[0,1.9,0]);
 root('controlrack');
 box(3.9,.18,1.9,p.al,0,-1.5,0);box(3.9,.18,1.9,p.al,0,1.6,0);for(let x of [-1.9,1.9])box(.12,3.1,1.9,p.al,x,.1,0);
 for(let i=0;i<8;i++){let x=(i-3.5)*.44;box(.38,2.8,1.35,p.pcb,x,.1,-.15);box(.39,2.9,.10,p.al,x,.1,.65);for(let j=0;j<5;j++){let plug=cyl(.075,.16,p.gold,x,.95-j*.39,.77);plug.rotation.x=Math.PI/2;let led=sphere(.022,j%2?p.light:p.gold,x+.11,1.25-j*.34,.72)}for(let j=0;j<12;j++)box(.08,.08,.14,p.black,x,1.2-j*.2,-.89)}
 for(let i=0;i<4;i++){let x=(i-1.5)*.7;const fan=cyl(.3,.12,p.black,x,-1.3,.85);fan.rotation.x=Math.PI/2;for(let j=0;j<6;j++){let a=j/6*6.28;let blade=box(.08,.25,.04,p.al,x+Math.sin(a)*.16,-1.3+Math.cos(a)*.16,.94);blade.rotation.z=-a}}
 for(let i=0;i<5;i++)tube([[-1.5+i*.7,.7,.85],[-1.7+i*.8,-.5,1.6],[-1.8+i*.7,-1.5,1.5],[-2.3,-1.5,-.5+i*.3]],.025,[p.blue,p.gold,p.copper,p.black,p.blue][i]);
 label('controlrack','Precision control · illustration',[0,2,0]);
 for(const [k,g] of Object.entries(roots))g.visible=false;
 return {roots,labels,set(k,u,t){for(const [name,g]of Object.entries(roots))g.visible=name===k;updates[k]?.forEach(fn=>fn(u,t));return roots[k]}};
}
