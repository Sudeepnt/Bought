// Native Back must return to the feed once, then leave normally. Test real
// navigation history, including direct links, reload, repeated taps and Forward.
import assert from 'node:assert/strict';
import {chromium} from 'playwright-core';

const base=new URL(process.argv[2]||'https://bought.media/');
const browser=await chromium.launch();
const boot=async page=>{
 await page.waitForFunction(()=>!document.body.classList.contains('booting'));
};
try{
 for(const width of [390,1280]){
  for(const hash of ['', '#listen', '#radio']){
   const page=await browser.newPage({viewport:{width,height:844}});
   const previous=new URL('/listen-history-previous',base).href;
   await page.route(previous,r=>r.fulfill({contentType:'text/html',body:'<!doctype html><title>Previous page</title><p>Previous page</p>'}));
   if(process.env.BOUGHT_UI_PREVIEW){
    await page.route(u=>u.origin===base.origin&&u.pathname===base.pathname,r=>r.fulfill({path:'public/index.html',contentType:'text/html'}));
    for(const file of ['core','main','advertise'])await page.route(`**/js/${file}.js?*`,r=>r.fulfill({path:`public/js/${file}.js`,contentType:'text/javascript'}));
   }
   await page.goto(previous);
   const target=new URL(base);target.hash=hash;
   await page.goto(target.href,{waitUntil:'domcontentloaded'});await boot(page);
   if(!hash){
    const before=await page.evaluate(()=>history.length);
    await page.locator('[data-go="radio"]:visible').first().click();
    assert.equal(await page.locator('#v-radio').isVisible(),true);
    await page.locator('[data-go="radio"]:visible').first().click();
    assert.equal(await page.evaluate(()=>history.length),before+1,'Repeated Listen taps cannot add history entries');
   }
   assert.equal(await page.locator('#v-radio').isVisible(),true);
   const entries=await page.evaluate(()=>history.length);
   await page.reload({waitUntil:'domcontentloaded'});await boot(page);
   assert.equal(await page.evaluate(()=>history.length),entries,'Reload cannot duplicate the feed entry');
   await page.goBack();
   await page.waitForFunction(()=>document.body.dataset.view==='paper');
   assert.equal(await page.locator('#v-paper').isVisible(),true);
   assert.equal(await page.locator('#v-radio').isHidden(),true);
   await page.goForward();
   await page.waitForFunction(()=>document.body.dataset.view==='radio');
   await page.goBack();
   await page.waitForFunction(()=>document.body.dataset.view==='paper');
   await page.goBack();
   await page.waitForURL(previous);
   assert.equal(await page.title(),'Previous page');
   console.log(`PASS ${width}px ${hash||'feed → Listen'}: Back → feed → previous page, Forward and reload`);
   await page.close();
  }
 }
}finally{await browser.close();}
