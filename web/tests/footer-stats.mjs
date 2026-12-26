// A preview without intake statistics must keep the newsroom footer visible.
// Usage: node web/tests/footer-stats.mjs <static-newspaper-url>
import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';

const url = process.argv[2];
if (!url) throw new Error('Pass a static newspaper URL');
const browser = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? {executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH} : {});
try {
  for (const missing of [false, true]) {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
    const page = await context.newPage();
    let recorded;
    await page.route('**/api/hit', route => route.fulfill({status:204}));
    // Production embeds the first issue in HTML; static previews fetch JSON.
    // Exercise both routes so the missing-stat scenario actually changes data.
    await page.route(url, async route => {
      const response=await route.fetch();
      const html=await response.text();
      const updated=html.replace(/(<script[^>]*id=["']boot-data["'][^>]*>)([\s\S]*?)(<\/script>)/, (all,open,json,close)=>{
        const boot=JSON.parse(json);
        for(const [key,issue] of Object.entries(boot)) {
          if(!key.endsWith('/issue.json')) continue;
          recorded=structuredClone(issue);
          if(missing) issue.stats=null;
        }
        return open+JSON.stringify(boot).replaceAll('<','\\u003c')+close;
      });
      await route.fulfill({response,body:updated});
    });
    await page.route('**/issues/*/issue.json', async route => {
      const response = await route.fetch();
      const issue = await response.json();
      recorded = structuredClone(issue);
      if (missing) issue.stats = null;
      await route.fulfill({ response, json: issue });
    });
    await page.goto(url, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => !document.body.classList.contains('booting'));
    await page.locator('#abp-tabs [data-page-go="7"]').click();
    await page.locator('#engine .eng-g').waitFor({ state: 'visible' });
    const labels = await page.locator('#engine dt').allTextContents();
    assert.deepEqual(labels, [!missing && recorded.stats?.scope==='source_pool' ? 'Stored news items' : 'Items read', 'Duplicates removed', 'Filtered out', 'On brief', 'Published', 'Videos']);
    const values = await page.locator('#engine dd').allTextContents();
    const n=v=>Number(v).toLocaleString('en-US');
    const stats=recorded.stats;
    const output=[n(recorded.stories.length), n(recorded.videos.length)];
    assert.deepEqual(values, missing ? ['—', '—', '—', '—', ...output] : [n(stats.read), n(stats.duplicates), n(stats.off_brief+stats.expired), n(stats.on_brief), ...output]);
    assert.ok((await page.locator('#engine').innerText()).includes(missing ? 'not recorded' : 'source-pool counts are cumulative'));
    const footerText=await page.locator('#engine').innerText();
    assert.ok(!footerText.includes('NaN'));
    assert.ok(!footerText.includes('source feeds checked in intake'));
    if (!missing && recorded.stats.scrape) {
      assert.ok(footerText.includes(n(recorded.stats.scrape.feeds_attempted)+' feeds attempted'));
      assert.ok(footerText.includes(n(recorded.stats.scrape.items_seen)+' items seen'));
    }
    assert.equal(await page.locator('.foot [data-go="spec"]').isVisible(), true);
    assert.equal(await page.locator('.foot [data-go="advertise"]').count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0);
    await context.close();
  }
  console.log('PASS: recorded intake totals, missing-stat footer fallback, real output counts, footer links and phone layout');
} finally {
  await browser.close();
}
