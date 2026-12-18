import assert from 'node:assert/strict';
import {chromium} from 'playwright-core';
const url=process.argv[2]||'https://bought.media/';
const browser=await chromium.launch();
try{
 for(const width of [390,1280]){
  const page=await browser.newPage({viewport:{width,height:844}});
  if(process.env.BOUGHT_ACCOUNT_PREVIEW){
   await page.route(url,r=>r.fulfill({path:'public/index.html',contentType:'text/html'}));
   await page.route('**/js/advertise.js?*',r=>r.fulfill({path:'public/js/advertise.js',contentType:'text/javascript'}));
   await page.route('**/styles.css?*',r=>r.fulfill({path:'public/styles.css',contentType:'text/css'}));
  }
  await page.goto(url,{waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>!document.body.classList.contains('booting'));
  for(const signedIn of [false,true]){
   if(signedIn)await page.evaluate(()=>{Live.on=true;Live.user={id:'local-ui-test'};AU.acct={name:'Saved account'};Me.paint();});
   assert.equal(await page.locator('#ab-me img').count(),0);
   assert.equal(await page.locator('#ab-me svg').count(),1);
   assert.equal(await page.locator('#ab-me').getAttribute('aria-label'),'Account coming soon');
   await page.locator('#ab-me').click();
   const text=await page.locator('#sheet').innerText();
   assert.match(text,/Coming soon/);
   assert.doesNotMatch(text,/advertis|wallet|bids|sign in|Saved account/i);
   await page.locator('#sheet [data-x]').click();
  }
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  console.log(`PASS ${width}px: generic account icon and coming-soon sheet, including saved sign-in state`);
  await page.close();
 }
}finally{await browser.close();}
