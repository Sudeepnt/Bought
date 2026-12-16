// Legacy exports remain playable files. Their stories open as text in the paper.
'use strict';
const path = require('path');
const { chromium } = require(require.resolve('playwright-core', { paths: [path.resolve(__dirname, '../../../..')] }));

(async () => {
  const [url, story] = process.argv.slice(2);
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e)));
    await page.goto(url, { waitUntil: 'load' });
    const index = await (await page.request.get(new URL('issues/index.json', url).href)).json();
    const issue = await (await page.request.get(new URL(`issues/${index.latest}/issue.json`, url).href)).json();
    const article = issue.stories.find(s => s.uid === story);
    await page.waitForFunction(() => !document.body.classList.contains("booting"));
    if (errors.length) throw new Error(errors.join("\n"));
    await page.locator(`[data-open="${article.id}"]`).first().click();
    await page.waitForSelector('#reader:not([hidden])');
    if (await page.locator('#reader .hl').textContent() !== article.t ||
        await page.locator('#reader video, #v-paper video, #v-paper .clip').count()) {
      throw new Error('The archive story should open as text without an individual player');
    }
    const out = await page.evaluate(async (src) => {
      const v = document.createElement('video');
      v.src = src;
      v.muted = true;
      v.preload = 'auto';
      await v.play().catch(() => {});
      const t0 = performance.now();
      while (v.currentTime < 0.5 && performance.now() - t0 < 8000) await new Promise((r) => setTimeout(r, 100));
      return { src: v.getAttribute('src'), played: v.currentTime, duration: v.duration, width: v.videoWidth, height: v.videoHeight };
    }, article.video);
    out.errors = errors;
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e && e.stack || e); process.exit(1); });
