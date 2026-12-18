// Verify rendered card movement during real touch input, not only final selection.
// Usage: node web/tests/watch-motion.mjs <prepared-newspaper-url>
import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';
const url=process.argv[2];
if(!url)throw new Error('Pass a newspaper URL with three videos');
const browser=await chromium.launch({args:['--autoplay-policy=no-user-gesture-required']});
try {
 for(const width of [390,1280]){
  const context=await browser.newContext({viewport:{width,height:844},hasTouch:true,isMobile:width<600,reducedMotion:'no-preference'});
  const page=await context.newPage(),errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  if(process.env.BOUGHT_SHOTS_PREVIEW)await page.route('**/js/shots.js?*',route=>route.fulfill({path:'public/js/shots.js',contentType:'text/javascript'}));
  await page.goto(url,{waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>!document.body.classList.contains('booting'));
  await page.locator('#shots .watch-stage').scrollIntoViewIfNeeded();
  await page.waitForFunction(()=>document.querySelector('#shots video[src]'));
  await page.waitForTimeout(800);
  const cdp=await context.newCDPSession(page);
  const active=()=>page.locator('.watch-card[data-position="0"]').getAttribute('data-watch-card').then(Number);
  const x=()=>page.locator('[data-watch-card="0"]').evaluate(el=>{const r=el.getBoundingClientRect();return r.x+r.width/2;});
  let start;
  const point=(dx=0,dy=0)=>({x:start.x+dx,y:start.y+dy,id:1,radiusX:2,radiusY:2,force:1});
  async function begin(){
   const r=await page.locator('.watch-card[data-position="0"] video').boundingBox();
   start={x:r.x+r.width/2,y:r.y+r.height*.3};
   await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[point()]});
  }
  async function move(dx,dy=0,delay=40){
   await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[point(dx,dy)]});
   if(delay)await page.waitForTimeout(delay);
  }
  const end=()=>cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  const resting=await x();
  await begin();await move(-18,0,140);
  const first=await x();await move(-35,0,140);const second=await x();
  assert.ok(first<resting-5&&second<first-5,'Cards must follow the finger before release');
  assert.equal(await active(),0,'Dragging must not change the active media before release');
  assert.equal(await page.locator('#shots video[data-mode="full"]').count(),0,'Dragging cannot load side MP4s');
  assert.equal(await page.locator('.watch-stage.is-dragging').count(),1);
  await end();await page.waitForTimeout(50);
  const returning=await x();
  assert.ok(returning>second+2&&returning<resting-1,'Short drag must glide back through intermediate positions');
  await page.waitForTimeout(400);
  assert.ok(Math.abs(await x()-resting)<1);
  assert.equal(await active(),0,'Slow short drags must not select or pause');
  assert.equal(await page.locator('.watch-card[data-position="0"] [data-watch-sound]').getAttribute('aria-pressed'),'false');
  assert.equal(await page.locator('.watch-stage.is-dragging').count(),0);
  await begin();
  for(let i=1;i<=5;i++)await move(-100*i/5,0,25);
  await end();await page.waitForTimeout(40);
  assert.equal(await page.locator('.watch-stage.is-dragging').count(),1,'Release must animate, not jump');
  await page.waitForTimeout(450);
  assert.equal(await active(),1);
  assert.equal(await page.locator('#shots video[data-mode="full"]').count(),0);
  assert.equal(await page.locator('.watch-stage.is-dragging').count(),0);
  // A quick flick shorter than the old 45px threshold should still advance.
  await begin();await move(-20,0,1);await move(-40,0,1);await end();
  await page.waitForTimeout(500);assert.equal(await active(),2,'Short quick flick advances one card');
  // Cancellation always returns the same card and clears drag styles.
  await begin();await move(30,0,100);
  await cdp.send('Input.dispatchTouchEvent',{type:'touchCancel',touchPoints:[]});
  await page.waitForTimeout(450);
  assert.equal(await active(),2);assert.equal(await page.locator('.watch-stage.is-dragging').count(),0);
  assert.equal(await page.locator('.watch-card[style*="transform"]').count(),0,'No stale inline motion after cancellation');
  // Loop back from the last video without dragging the rear card across the front.
  await begin();for(let i=1;i<=5;i++)await move(-100*i/5,0,25);await end();
  await page.waitForTimeout(500);assert.equal(await active(),0);
  assert.equal(await page.locator('#shots video[data-mode="full"]').count(),0);
  assert.deepEqual(errors,[]);
  console.log(`PASS: finger-follow movement, animated return/advance, flick, cancellation and wrap at ${width}px`);
  await context.close();
 }
}finally{await browser.close();}
