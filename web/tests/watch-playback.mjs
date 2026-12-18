// Exercise real media playback and requests against a prepared newspaper.
// Usage: node web/tests/watch-playback.mjs http://127.0.0.1:8772/newspaper-20261216/
import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';

const url = process.argv[2];
if (!url) throw new Error('Pass a newspaper URL with three playable videos');
let page;
const browser = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });
try {
  page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  const requests = new Set(), errors = [];
  page.on('request', request => { if (/\.mp4(?:\?|$)/.test(request.url())) requests.add(request.url()); });
  page.on('pageerror', error => errors.push(error.message));
  if(process.env.BOUGHT_SHOTS_PREVIEW)await page.route('**/js/shots.js?*',route=>route.fulfill({path:'public/js/shots.js',contentType:'text/javascript'}));
  await page.goto(url, { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => !document.body.classList.contains('booting'));
  assert.equal([...requests].filter(u=>!u.includes('-preview-')).length, 0, 'Full movies must not load before play');
  assert.equal(await page.locator('nav [data-go="watch"]').count(), 0, 'Videos have no separate navigation tab');
  assert.ok(await page.locator('nav [data-go="radio"]').count() > 0, 'Listen navigation stays available');
  await page.locator('#shots .watch-stage').scrollIntoViewIfNeeded();
  await page.waitForFunction(() => {
    const v = document.querySelector('[data-watch-card][data-position="0"] video');
    return v?.readyState >= 3 && !v.paused && v.currentTime > .2;
  });
  const active = '[data-watch-card][data-position="0"]';
  assert.equal([...requests].filter(u=>u.includes('-preview-')).length, 3, 'Warm all three small previews');
  assert.equal([...requests].filter(u=>!u.includes('-preview-')).length, 0);
  assert.equal(await page.locator('#shots video[data-mode="full"]').count(), 0);
  assert.ok(await page.locator(`${active} video`).evaluate(v=>v.duration) <= 4.1);
  assert.equal(await page.locator('.watch-progress,.watch-film').count(), 0);
  assert.equal(await page.locator(`${active} [data-watch-sound]`).innerText(), '');
  await page.locator(`${active} video`).evaluate(v => { v.currentTime = v.duration - .25; });
  await page.waitForFunction(() => {
    const v = document.querySelector('[data-watch-video="0"]');
    return v.loop && v.currentTime < 3 && !v.paused;
  }, null, { timeout: 60000 });
  assert.equal([...requests].filter(u=>!u.includes('-preview-')).length, 0, 'Preview loops cannot fetch any full movies');
  await page.locator(`${active} video`).evaluate(v => { v.currentTime = 2; });
  await page.locator(`${active} [data-watch-sound]`).click();
  await page.waitForFunction(() => {
    const v = document.querySelector('[data-watch-video="0"]');
    return v.dataset.mode === 'full' && v.duration > 80 && !v.muted && !v.loop && v.currentTime < 3 && !v.paused;
  });
  await page.locator(`${active} video`).evaluate(v => { v.currentTime = 8; });
  // Click away from the speaker and paused-play overlay.
  await page.locator(`${active} video`).click({ position: { x: 20, y: 80 } });
  const pausedAt = await page.locator(`${active} video`).evaluate(v => {
    return { paused: v.paused, time: v.currentTime };
  });
  assert.equal(pausedAt.paused, true);
  await page.locator(`${active} video`).click({ position: { x: 20, y: 80 } });
  await page.waitForFunction(() => !document.querySelector('[data-watch-video="0"]').paused);
  assert.ok(await page.locator(`${active} video`).evaluate(v => v.currentTime) >= pausedAt.time);
  await page.locator('[data-watch-step="1"]').click();
  await page.waitForFunction(() => document.querySelector('[data-watch-video="1"]')?.readyState >= 3);
  assert.equal([...requests].filter(u=>!u.includes('-preview-')).length, 2);
  assert.equal(await page.locator('#shots video[data-mode="full"]').count(), 2, 'Retain the previous playback buffer on switch');
  await page.locator(`${active} video`).evaluate(v => { v.currentTime = v.duration - .25; });
  await page.waitForFunction(() => document.querySelector('[data-watch-card="2"]').dataset.position === '0', null, { timeout: 60000 });
  assert.equal(await page.locator('#shots video[data-mode="full"]').count(), 3, 'Audible completion promotes its successor and retains earlier buffers');
  await page.locator('[data-shot-text]').click();
  assert.equal(await page.locator('#shots video[src]').evaluateAll(vs => vs.every(v => v.paused)), true);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0);
  assert.deepEqual(errors, []);
  console.log('PASS: tiny previews only before play, compressed playback, preview loop, sound restart, pause/resume, retained buffers, audible advance and mobile fit');
} catch (error) {
  console.error(await page?.locator('#shots video').evaluateAll(vs => vs.map(v => ({
    source: v.getAttribute('src'), time: v.currentTime, duration: v.duration,
    paused: v.paused, loop: v.loop, ready: v.readyState, network: v.networkState,
    error: v.error?.message, buffered: [...Array(v.buffered.length)].map((_, i) => [v.buffered.start(i), v.buffered.end(i)])
  }))));
  throw error;
} finally {
  await browser.close();
}
