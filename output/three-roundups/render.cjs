const {chromium}=require('playwright-core'),fs=require('fs'),{spawn}=require('child_process'),{once}=require('events');
(async()=>{
 const b=await chromium.launch({args:['--allow-file-access-from-files','--force-color-profile=srgb']});
 try{
 const p=await b.newPage({viewport:{width:1280,height:720}});
 for(let k of process.argv.slice(2)){
 const f='part-'+k,data=JSON.parse(fs.readFileSync(f+'.json'));
 await p.addInitScript('window.__world='+fs.readFileSync('assets/world.json')+'; window.__timeline='+JSON.stringify(data)+';');
 await p.goto('file://'+__dirname+'/scene.html');await p.evaluate(()=>window.ready);
 await p.evaluate(d=>{data=d;let last=[0,20,220];for(let s of data.chunks){s.prevFocus=last;last=s.focus}},data);
 const shot=async t=>Buffer.from(await p.evaluate(t=>{window.draw(t);return canvas.toDataURL('image/jpeg',.90).split(',')[1]},t),'base64');
 fs.writeFileSync(f+'.jpg',await shot(4));
 const ff=spawn('ffmpeg',['-v','error','-y','-framerate','24','-f','image2pipe','-i','-','-i',f+'.m4a','-c:v','libx264','-threads','3','-preset','veryfast','-crf','22','-pix_fmt','yuv420p','-c:a','copy','-metadata','comment=Local preview of Bought, 10 Dec 2026. Archive Listen audio. Map Natural Earth and NASA/GSFC Reto Stoeckli, Robert Simmon, Land ocean ice 2048, https://commons.wikimedia.org/wiki/File:Land_ocean_ice_2048.jpg CC BY-SA 3.0 cropped and darkened.','-movflags','+faststart',f+'.mp4'],{stdio:['pipe','inherit','inherit']});
 const done=once(ff,'close');
 for(let i=0;i<Math.round(data.duration*24);i++){if(!ff.stdin.write(await shot(i/24)))await once(ff.stdin,'drain');if(i%480===0)console.log(k,i/24)}
 ff.stdin.end();if((await done)[0])throw Error('Encoding failed');
 console.log('finished',f)
 }
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exit(1)})
