// Exercise the isolated compression review. Set BOUGHT_COMPARE_PREVIEW=1 before deployment.
import assert from 'node:assert/strict';
import {chromium} from 'playwright-core';
const url=process.argv[2]||'https://bought.media/labs/video-compression-20261218/';
const dir='public/labs/video-compression-20261218/';
const browser=await chromium.launch();
try{
 for(const width of [390,1280]){
  const context=await browser.newContext({viewport:{width,height:900},reducedMotion:'reduce'});
  const page=await context.newPage(),requests=[],errors=[];
  page.on('request',r=>{if(/\.mp4(?:\?|$)/.test(r.url()))requests.push(r.url());});
  page.on('pageerror',e=>errors.push(e.message));
  if(process.env.BOUGHT_COMPARE_PREVIEW){
   await page.route(url,r=>r.fulfill({path:dir+'index.html',contentType:'text/html'}));
   for(const [name,type] of [['comparison.js','text/javascript'],['comparison.css','text/css']])
    await page.route('**/'+name+'?*',r=>r.fulfill({path:dir+name,contentType:type}));
  }
  await page.goto(url,{waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>document.querySelector('#original-size').textContent!=='—');
  assert.equal(requests.length,0,'Neither video downloads just by opening the page');
  assert.equal(await page.locator('#original-size').innerText(),'61.8 MB');
  assert.equal(await page.locator('#optimized-size').innerText(),'16.1 MB');
  await page.locator('[data-quality="2k"]').click();
  assert.equal(await page.locator('#optimized-size').innerText(),'22.2 MB');
  await page.locator('[data-quality="720p"]').click();
  assert.equal(await page.locator('#optimized-size').innerText(),'8.8 MB');
  assert.equal(requests.length,0,'Changing quality must not start any video downloads');
  if(width===390){
   // Give the compressed video a real 2 Mbps connection, below the original's bitrate.
   await page.locator('[data-quality="1080p"]').click();
   const cdp=await context.newCDPSession(page);
   await cdp.send('Network.enable');
   await cdp.send('Network.emulateNetworkConditions',{offline:false,latency:60,downloadThroughput:250000,uploadThroughput:64000});
   await page.locator('.play[data-play="compressed"]').click();
   await page.waitForFunction(()=>document.querySelector('#compressed').currentTime>12,null,{timeout:45000});
   const result=await page.locator('#compressed').evaluate(v=>({time:v.currentTime,paused:v.paused,ready:v.readyState,duration:v.duration}));
   assert.ok(result.time>12&&!result.paused);
   assert.ok(Math.abs(result.duration-102.053)<.15);
   assert.equal(await page.locator('[data-stalls="compressed"]').innerText(),'0','Compressed playback should sustain 12s at 2 Mbps');
   assert.match(await page.locator('[data-first="compressed"]').innerText(),/\d+\.\d+ s/);
   assert.ok(requests.every(u=>!u.includes('/shot-3.mp4')),'Playing the compressed copy cannot download the original');
   console.log('Measured compressed start at 2 Mbps:',await page.locator('[data-first="compressed"]').innerText());
   await cdp.send('Network.emulateNetworkConditions',{offline:false,latency:0,downloadThroughput:-1,uploadThroughput:-1});
  }
  await page.locator('#same-frame').click();
  await page.waitForFunction(()=>!document.querySelector('#same-frame').disabled,null,{timeout:45000});
  const frames=await page.locator('video').evaluateAll(vs=>vs.map(v=>({time:v.currentTime,paused:v.paused,ready:v.readyState})));
  assert.ok(frames.every(v=>Math.abs(v.time-12)<.1&&v.paused&&v.ready>=2),'Both versions must display the same requested frame: '+JSON.stringify({frames,states:await page.locator('.state').allTextContents()}));
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  assert.deepEqual(errors,[]);
  console.log(`PASS ${width}px: accurate sizes, on-demand loading, quality selection and matched frames`);
  await context.close();
 }
}finally{await browser.close();}
