const {chromium}=require('playwright-core'),fs=require('fs'),{spawn}=require('child_process'),{once}=require('events'),path=require('path');
(async()=>{
 const browser=await chromium.launch({args:['--allow-file-access-from-files']});
 try{const page=await browser.newPage({viewport:{width:720,height:1280}});
 for(const k of process.argv.slice(2)){
 const file=path.join(__dirname,'part-'+k),data=JSON.parse(fs.readFileSync(file+'.json'));
 await page.addInitScript({content:'window.__world='+fs.readFileSync(path.join(__dirname,'../three-roundups/assets/world.json'))+';window.__timeline='+JSON.stringify(data)});
 await page.goto('file://'+__dirname+'/scene.html');await page.evaluate(()=>window.ready);
 async function frame(t){return Buffer.from(await page.evaluate(t=>{draw(t);return canvas.toDataURL('image/jpeg',.90).split(',')[1]},t),'base64')}
 fs.writeFileSync(file+'.jpg',await frame(data.chunks[1].start+1));
 const ff=spawn('ffmpeg',['-v','error','-y','-f','image2pipe','-framerate','24','-i','-','-i',file+'.m4a','-c:v','libx264','-threads','3','-preset','veryfast','-crf','22','-pix_fmt','yuv420p','-c:a','copy','-movflags','+faststart',file+'.mp4'],{stdio:['pipe','inherit','inherit']});
 const done=once(ff,'close');
 for(let i=0;i<Math.ceil(data.duration*24);i++){if(!ff.stdin.write(await frame(i/24)))await once(ff.stdin,'drain');if(i%720===0)console.log(k,i/24)}
 ff.stdin.end();if((await done)[0])throw Error('Encode failed');console.log('Done',k);
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
