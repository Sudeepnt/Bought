// The invitation to subscribe: once per browser, closed three ways, never again after subscribing.
// Usage: node web/tests/subscribe-invite.mjs <static-newspaper-url>
// The subscribe call is answered here; nothing is sent anywhere.
import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';

const url = process.argv[2];
if (!url) throw new Error('Pass a static newspaper URL');
const browser = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? {executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH} : {});
const WEEK = 7 * 864e5;
async function open(saved = {}, options = {}) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 860 }, ...options });
  const sent = [];
  await context.route('**/api/hit', route => route.fulfill({status:204}));
  await context.route('**/api/subscribe', route => { sent.push(JSON.parse(route.request().postData())); return route.fulfill({status:200, contentType:'application/json', body:JSON.stringify({ok:true, message:'You\'re subscribed.'})}); });
  await context.addInitScript(values => { for (const key in values) localStorage.setItem(key, JSON.stringify(values[key])); }, saved);
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(url, { waitUntil: 'load' });
  return { context, page, sent, errors };
}
const shown = page => page.locator('.invite').count();
const saved = (page, key) => page.evaluate(k => JSON.parse(localStorage.getItem(k)), key);
try {
  // It waits, then appears as a dialog that does not take the keyboard.
  let t = await open();
  await t.page.waitForTimeout(1500);
  assert.equal(await shown(t.page), 0, 'not in the first seconds');
  await t.page.waitForSelector('.invite.on', { timeout: 6000 });
  assert.equal(await t.page.getAttribute('.invite', 'role'), 'dialog');
  assert.notEqual(await t.page.evaluate(() => document.activeElement.tagName), 'INPUT', 'a phone keyboard must not open by itself');
  assert.equal(await t.page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0);
  await t.page.mouse.click(20, 20);
  assert.equal(await shown(t.page), 0, 'a click beside it closes it');
  assert.equal(typeof await saved(t.page, 'bought.invite'), 'number');
  await t.page.reload({ waitUntil: 'load' });
  await t.page.waitForTimeout(4500);
  assert.equal(await shown(t.page), 0, 'closed: not again on the next visit');
  assert.deepEqual(t.errors, []);
  await t.context.close();

  for (const [how, close] of [['Esc', page => page.keyboard.press('Escape')], ['the cross', page => page.click('.invite-x')]]) {
    t = await open();
    await t.page.waitForSelector('.invite.on');
    await close(t.page);
    assert.equal(await shown(t.page), 0, `${how} closes it`);
    await t.context.close();
  }

  // A week later it may ask once more; a subscribed browser is never asked.
  t = await open({ 'bought.invite': Date.now() - WEEK - 60000 });
  await t.page.waitForSelector('.invite.on');
  await t.page.click('.invite-card h2');
  assert.equal(await shown(t.page), 1, 'a click on the card keeps it open');
  await t.page.fill('#invite-email', 'nope');
  await t.page.click('.invite .btn');
  assert.equal(t.sent.length, 0, 'a bad address is not sent');
  await t.page.fill('#invite-email', 'reader@example.com');
  await t.page.click('.invite .btn');
  await t.page.waitForFunction(() => localStorage.getItem('bought.subscribed') === 'true');
  assert.deepEqual(Object.keys(t.sent[0]).sort(), ['country', 'email', 'timezone']);
  await t.page.waitForSelector('.invite', { state: 'detached', timeout: 5000 });
  await t.page.reload({ waitUntil: 'load' });
  await t.page.waitForTimeout(4500);
  assert.equal(await shown(t.page), 0, 'subscribed: never again');
  await t.context.close();

  t = await open({ 'bought.invite': Date.now() - 6 * 864e5 });
  await t.page.waitForTimeout(4500);
  assert.equal(await shown(t.page), 0, 'closed six days ago: still quiet');
  await t.context.close();

  // The box at the end of the paper counts too.
  t = await open();
  await t.page.fill('#email', 'inline@example.com');
  await t.page.click('#subform .btn');
  await t.page.waitForFunction(() => localStorage.getItem('bought.subscribed') === 'true');
  await t.page.waitForTimeout(3500);
  assert.equal(await shown(t.page), 0, 'subscribed in the box below: no invitation');
  await t.context.close();

  // Phone: a sheet at the bottom, inside the screen.
  t = await open({}, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await t.page.waitForSelector('.invite.on');
  await t.page.waitForTimeout(300);
  const box = await t.page.evaluate(() => { const r = document.querySelector('.invite-card').getBoundingClientRect(); return [r.left, Math.round(innerWidth - r.right), Math.round(innerHeight - r.bottom)]; });
  assert.deepEqual(box, [0, 0, 0]);
  assert.equal(await t.page.evaluate(() => parseFloat(getComputedStyle(document.querySelector('#invite-email')).fontSize) >= 16), true, 'no zoom on an iPhone');
  await t.context.close();
  console.log('subscribe invitation: ok');
} finally {
  await browser.close();
}
