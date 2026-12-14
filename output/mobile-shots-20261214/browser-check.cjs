const fs=require('fs'),path=require('path'),assert=require('assert/strict'),{chromium}=require('playwright-core');
(async()=>{
 const P=__dirname,browser=await chromium.launch();
 try{for(const width of [390,360,430,1440]){
 const page=await browser.newPage({viewport:{width,height:844},reducedMotion:'reduce'}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.goto('http://127.0.0.1:8014/');await page.waitForFunction(()=>typeof BOOTED!=='undefined'&&BOOTED);
 assert.equal(await page.locator('.shot-watch').count(),3);
 assert.equal(await page.locator('#v-paper video,[data-clip]').count(),0);
 assert.equal(await page.evaluate(()=>S.length),50);
 assert.equal(await page.evaluate(()=>Shots.covered().size),30);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 assert.ok(await page.locator('#shots').isVisible());
 if(width===390){
 await page.screenshot({path:path.join(P,'checks/mobile-newspaper.png')});
 for(let index=0;index<3;index++){
 await page.locator('[data-shot="'+index+'"]').click();
 await page.waitForFunction(()=>{const v=document.querySelector('.shot-player');return v?.readyState>=2&&v.videoWidth===1080});
 const state=await page.locator('.shot-player').evaluate(async v=>{v.muted=true;await v.play();return {width:v.videoWidth,height:v.videoHeight,duration:v.duration}});
 assert.equal(state.height,1920);
 await page.waitForTimeout(700);
 assert.ok(await page.locator('.shot-player').evaluate(v=>v.currentTime>.3));
 assert.equal(await page.locator('.shot-chapters li').count(),10);
 await page.locator('[data-shot-seek]').nth(8).click();
 await page.waitForTimeout(300);
 const timing=await page.locator('.shot-player').evaluate(v=>v.currentTime);assert.ok(timing>10);
 if(index===0)await page.screenshot({path:path.join(P,'checks/mobile-player.png')});
 await page.locator('[data-shot-read]').first().click();
 assert.ok(await page.locator('#reader').isVisible());assert.equal(await page.locator('#reader video').count(),0);
 await page.keyboard.press('Escape');
 }
 await page.locator('[data-go="advertise"]:visible').first().click();await page.getByRole('heading',{name:'Coming soon.'}).waitFor();
 }
 assert.deepEqual(errors,[]);console.log('Passed',width);await page.close();
 }}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
