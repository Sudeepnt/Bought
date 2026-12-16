// Check every article, including text-only stories, at desktop and phone sizes.
// Usage: node web/tests/article-explanations.mjs <newspaper-url>
import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';
const url = process.argv[2];
if (!url) throw new Error('Pass a newspaper URL');
const browser = await chromium.launch();
try {
  for (const width of [390, 1280]) {
    const page = await browser.newPage({ viewport: { width, height: 900 }, reducedMotion: 'reduce' });
    await page.goto(url, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => !document.body.classList.contains('booting'));
    const count = await page.evaluate(() => S.length);
    assert.ok(count >= 50, `Expected at least 50, got ${count}`);
    const stats = await page.locator('#engine').innerText();
    for (let id = 0; id < count; id++) {
      // Reader is the application's real public article-opening entry point.
      await page.evaluate(id => Reader.open(id), id);
      const result = await page.locator('#rdbody').evaluate(body => {
        const blocks = body.querySelector('.rd-explanations');
        const before = blocks.previousElementSibling;
        return {
          headings: [...blocks.querySelectorAll('h3')].map(h => h.textContent),
          paragraphs: [...blocks.querySelectorAll('p')].map(p => p.textContent),
          belowImage: before.classList.contains('vid'),
          textOnly: !body.querySelector('.vid') && before.classList.contains('meta'),
          duplicateWhy: body.querySelectorAll('#rd-why,.why').length,
          overflow: body.scrollWidth - body.clientWidth
        };
      });
      assert.deepEqual(result.headings, ['What happened', 'Why it matters']);
      assert.ok(result.paragraphs.every(p => p.length > 40 && !/not recorded|not provided/.test(p)));
      assert.ok(result.belowImage || result.textOnly);
      assert.equal(result.duplicateWhy, 1);
      assert.ok(result.overflow <= 1);
      await page.locator('#rdx').click();
    }
    assert.equal(await page.locator('#engine').innerText(), stats, 'Opening articles cannot change newsroom statistics');
    await page.reload();
    await page.waitForFunction(() => !document.body.classList.contains('booting'));
    assert.equal(await page.locator('#done').isVisible(), true, 'Read marks survive reload');
    assert.equal(await page.locator('#engine').innerText(), stats);
    console.log(`PASS: ${count} articles have both explanations directly below their image/byline at ${width}px; statistics and read marks preserved`);
    await page.close();
  }
} finally {
  await browser.close();
}
