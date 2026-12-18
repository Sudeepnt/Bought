// Real Chromium touch input: swipes must work on videos and overlaid buttons.
// Usage: node web/tests/watch-swipe.mjs <prepared-newspaper-url>
import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';
const url = process.argv[2];
if (!url) throw new Error('Pass a newspaper URL with three videos');
const browser = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });
try {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, reducedMotion: 'reduce' });
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(e.message));
  if(process.env.BOUGHT_SHOTS_PREVIEW)await page.route('**/js/shots.js?*',route=>route.fulfill({path:'public/js/shots.js',contentType:'text/javascript'}));
  await page.goto(url, { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => !document.body.classList.contains('booting'));
  const cdp = await context.newCDPSession(page);
  const active = () => page.locator('.watch-card[data-position="0"]').getAttribute('data-watch-card').then(Number);
  const muted = () => page.locator('.watch-card[data-position="0"] video').evaluate(v => v.muted);
  const sourceCount = () => page.locator('#shots video[data-mode="full"]').count();
  async function show() {
    await page.locator('#shots .watch-stage').scrollIntoViewIfNeeded();
    await page.waitForFunction(() => document.querySelector('#shots video[src]'));
    await page.waitForTimeout(500);
  }
  async function swipe(start, dx, dy = 0) {
    const point = (x, y) => ({ x, y, id: 1, radiusX: 2, radiusY: 2, force: 1 });
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [point(start.x, start.y)] });
    for (let i = 1; i <= 8; i++) {
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [point(start.x + dx*i/8, start.y + dy*i/8)] });
      await page.waitForTimeout(20);
    }
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await page.waitForTimeout(550);
  }
  async function center(selector) {
    const r = await page.locator(selector).boundingBox();
    assert.ok(r);
    return { x: r.x + r.width/2, y: r.y + r.height/2 };
  }
  async function sidePoint(position) {
    return page.evaluate(position => {
      const stage = document.querySelector('.watch-stage').getBoundingClientRect();
      const y = stage.y + stage.height*.45;
      for (let x = 8; x < innerWidth-8; x += 2) {
        const el = document.elementFromPoint(x, y)?.closest('.watch-cover');
        if (el?.closest('.watch-card').dataset.position === String(position)) return { x, y };
      }
      return null;
    }, position);
  }
  await show();
  assert.equal(await active(), 0);
  let p = await center('.watch-card[data-position="0"] [data-watch-sound]');
  await swipe(p, -100);
  assert.equal(await active(), 1, 'Left swipe over speaker selects exactly one successor');
  assert.equal(await muted(), true, 'Swiping the speaker must not unmute');
  assert.equal(await sourceCount(), 0);
  p = await center('.watch-card[data-position="0"] video'); p.y -= 60;
  await swipe(p, 100);
  assert.equal(await active(), 0, 'Right swipe over video selects predecessor');
  p = await sidePoint(1); assert.ok(p, 'Right side preview is reachable');
  await swipe(p, -100);
  assert.equal(await active(), 1, 'Swipe may start on a side-preview button');
  p = await sidePoint(-1); assert.ok(p, 'Left side preview is reachable');
  await swipe(p, 100);
  assert.equal(await active(), 0);
  assert.equal(await sourceCount(), 0);
  const y = await page.evaluate(() => scrollY);
  p = await center('.watch-card[data-position="0"] video');
  await swipe(p, 5, -100);
  assert.ok(await page.evaluate(() => scrollY) > y+20, 'Vertical touch still scrolls the newspaper');
  assert.equal(await active(), 0, 'Vertical scroll must not select a video');
  await show();
  await page.locator('.watch-card[data-position="0"] [data-watch-sound]').tap();
  assert.equal(await muted(), false, 'An ordinary speaker tap still enables sound');
  const video = page.locator('.watch-card[data-position="0"] video');
  await page.waitForFunction(() => !document.querySelector('.watch-card[data-position="0"] video').paused);
  await video.tap({ position: { x: 20, y: 70 } });
  assert.equal(await video.evaluate(v => v.paused), true, 'An ordinary video tap still pauses');
  await video.tap({ position: { x: 20, y: 70 } });
  await page.waitForFunction(() => !document.querySelector('.watch-card[data-position="0"] video').paused);
  // Repeated render was the source of accumulated listeners on the old host.
  await page.evaluate(() => { for(let i=0;i<2;i++) Shots.render(); });
  await show();
  const before = await active();
  p = await center('.watch-card[data-position="0"] video'); p.y -= 60;
  await swipe(p, -100);
  assert.equal(await active(), (before+1)%3, 'Re-rendering must not duplicate transitions');
  assert.equal(await sourceCount(), 2);
  // Desktop-style drag gets pointer capture even if released beyond the stage.
  await page.mouse.move(p.x, p.y);
  await page.mouse.down(); await page.mouse.move(-15, p.y, { steps: 8 }); await page.mouse.up();
  await page.waitForTimeout(550);
  assert.equal(await active(), (before+2)%3);
  await page.locator('#abp-tabs [data-page-go="7"]').click();
  await page.locator('#issue-thread .thr').waitFor({ state: 'visible' });
  assert.equal(await page.locator('#issue-thread .thr-n').innerText(), '0 comments');
  assert.match(await page.locator('#issue-thread .thr-note').innerText(), /No comments yet.*saved in this browser/);
  assert.equal(await page.locator('#issue-thread textarea').isVisible(), true);
  assert.equal(await page.locator('#engine').isVisible(), true);
  assert.match(await page.locator('.page.back .pe-note').innerText(), /0 of 50 read/);
  assert.equal(await page.locator('.page.back .subrow').isVisible(), true);
  assert.equal(await page.locator('.page.back .foot').isVisible(), true);
  assert.equal(await page.locator('#done').isVisible(), false);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth-innerWidth), 0);
  assert.deepEqual(errors, []);
  console.log('PASS: real touch swipes, side/speaker targets, vertical scroll, taps, rerenders, captured drag, preview warming, retained buffers and restored back page');
} finally { await browser.close(); }
