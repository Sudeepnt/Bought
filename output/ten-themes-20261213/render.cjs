const fs=require('fs'),path=require('path'),{spawn}=require('child_process'),{once}=require('events'),{chromium}=require('playwright-core');
const ROOT=__dirname,stills=process.argv.includes('--stills'),requested=process.argv.slice(2).filter(s=>!s.startsWith('--'));
const themes=['contact-sheet','annotated-newspaper','moving-news-strip','split-screen','evidence-folder','timeline-rail','colour-stage','news-ledger','cause-effect-board','broadcast-frame'];
const selected=requested.length?requested:themes;
if(selected.some(s=>!themes.includes(s)))throw Error('Unknown theme');
(async()=>{const data=JSON.parse(fs.readFileSync(path.join(ROOT,'timeline.json')));const b=await chromium.launch({headless:true,args:['--allow-file-access-from-files','--force-color-profile=srgb','--hide-scrollbars']});try{
 const queue=[...selected];async function worker(){
  const p=await b.newPage({viewport:{width:720,height:1280}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
  await p.addInitScript('window.__timeline='+JSON.stringify(data));
  while(queue.length){const theme=queue.shift(),outfile=path.join(ROOT,theme+'.mp4');
   await p.goto('file://'+path.join(ROOT,'scene.html')+'?theme='+theme);await p.evaluate(()=>window.ready);
   async function shot(t){return Buffer.from(await p.evaluate(t=>{window.draw(t);return document.getElementById('c').toDataURL('image/jpeg',.91).split(',')[1]},t),'base64')}
   fs.writeFileSync(path.join(ROOT,'checks',theme+'-intro.jpg'),await shot(1.0));
   for(let i=1;i<data.chunks.length;i++){const c=data.chunks[i];fs.writeFileSync(path.join(ROOT,'checks',theme+'-story-'+i+'.jpg'),await shot(c.start+(c.end-c.start)*.40))}
   if(errs.length)throw Error(errs.join('; '));if(stills)continue;
   const tmp=path.join(ROOT,theme+'.partial.mp4');const ff=spawn('ffmpeg',['-v','error','-y','-framerate','24','-f','image2pipe','-i','-','-i',path.join(ROOT,'soundtrack.m4a'),'-map','0:v','-map','1:a','-c:v','libx264','-threads','3','-preset','veryfast','-crf','20','-pix_fmt','yuv420p','-vf','scale=iw:ih:in_range=pc:out_range=tv:out_color_matrix=bt709','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-c:a','copy','-t',String(data.duration),'-metadata','comment=Private Bought theme comparison. ARCHIVE REPORTS 9-12 DEC 2026. Original selected Chatterbox Nano reference-conditioned narration; upstream watermark retained. Credited source-owned imagery and official NVIDIA demo; see SOURCES.md. No map or globe.','-movflags','+faststart',tmp],{stdio:['pipe','inherit','inherit']});
   const done=once(ff,'close');ff.stdin.on('error',()=>{});const frames=Math.ceil(data.duration*24);
   for(let i=0;i<frames;i++){const bytes=await shot(i/24);if(!ff.stdin.write(bytes))await once(ff.stdin,'drain');if(i%720===0)console.log(theme,Math.round(i/frames*100)+'%',new Date().toISOString())}
   ff.stdin.end();const code=(await done)[0];if(code)throw Error('Encoder failed '+code);if(errs.length)throw Error(errs.join('; '));fs.renameSync(tmp,outfile);console.log('DONE',theme,fs.statSync(outfile).size)
  }await p.close();
 }
 await Promise.all([worker(),worker()]);
}finally{await b.close()}})().catch(e=>{console.error(e);process.exit(1)});
