/* Renders Bought's own house ads (public/ads/house-*.mp4 + posters): node ops/house_ads/render.cjs [name ...] */
const {chromium}=require("playwright-core"), {spawnSync,spawn}=require("child_process"), path=require("path"), fs=require("fs");
const OUT=path.resolve(__dirname,"../../public/ads"); fs.mkdirSync(OUT,{recursive:true});
const SIZES={clip:[720,1280]}, FPS=24, ALL=["top","front","feeda","half","feede","clip"];
(async()=>{
 const names=process.argv.slice(2).length?process.argv.slice(2):ALL;
 const b=await chromium.launch();
 for(const n of names){
  const [w,h]=SIZES[n]||[1280,720];
  const p=await b.newPage({viewport:{width:w,height:h}});
  await p.goto("file://"+path.join(__dirname,"scene.html")+`?ad=${n}&w=${w}&h=${h}`); await p.evaluate(()=>document.fonts.ready);
  const dur=await p.evaluate(()=>DUR), frames=Math.round(dur*FPS), file=path.join(OUT,`house-${n}.mp4`);
  const ff=spawn("ffmpeg",["-y","-loglevel","error","-f","image2pipe","-framerate",String(FPS),"-c:v","mjpeg","-i","-","-an","-c:v","libx264","-preset","slow","-crf","24","-pix_fmt","yuv420p","-movflags","+faststart",file],{stdio:["pipe","inherit","inherit"]});
  for(let i=0;i<frames;i++){
   await p.evaluate(t=>render(t),i/FPS);
   const buf=await p.screenshot({type:"jpeg",quality:92});
   if(!ff.stdin.write(buf))await new Promise(r=>ff.stdin.once("drain",r));
   if(i===Math.round(FPS*0.4)){ /* poster: a calm early frame */
     await p.evaluate(()=>render(0.02)); fs.writeFileSync(path.join(OUT,`house-${n}.jpg`),await p.screenshot({type:"jpeg",quality:85}));
   }
  }
  ff.stdin.end(); await new Promise(r=>ff.on("close",r)); await p.close();
  console.log(n,dur+"s",(fs.statSync(file).size/1024|0)+" KB");
 }
 await b.close();
})();
