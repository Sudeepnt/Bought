// A preview without intake statistics must keep the newsroom footer visible.
// Usage: node web/tests/footer-stats.mjs <static-newspaper-url>
import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';

const url = process.argv[2];
if (!url) throw new Error('Pass a static newspaper URL');
const browser = await chromium.launch();
try {
  for (const missing of [false, true]) {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
    const page = await context.newPage();
    await page.route('**/issues/2026-12-16/issue.json', async route => {
      const response = await route.fetch();
      const issue = await response.json();
      if (missing) issue.stats = null;
      await route.fulfill({ response, json: issue });
    });
    await page.goto(url, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => !document.body.classList.contains('booting'));
    await page.locator('#abp-tabs [data-page-go="7"]').click();
    await page.locator('#engine .eng-g').waitFor({ state: 'visible' });
    const labels = await page.locator('#engine dt').allTextContents();
    assert.deepEqual(labels, ['Items read', 'Duplicates removed', 'Filtered out', 'On brief', 'Published', 'Videos']);
    const values = await page.locator('#engine dd').allTextContents();
    assert.deepEqual(values, missing ? ['—', '—', '—', '—', '50', '3'] : ['16,574', '135', '14,128', '2,311', '50', '3']);
    assert.ok((await page.locator('#engine').innerText()).includes(missing ? 'not recorded' : 'source-pool counts include older items'));
    assert.ok(!(await page.locator('#engine').innerText()).includes('NaN'));
    assert.equal(await page.locator('.foot [data-go="spec"]').isVisible(), true);
    assert.equal(await page.locator('.foot [data-go="advertise"]').count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0);
    await context.close();
  }
  console.log('PASS: recorded intake totals, missing-stat footer fallback, real output counts, footer links and phone layout');
} finally {
  await browser.close();
}
