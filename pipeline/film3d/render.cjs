// node render.cjs job.json OUT.mp4            every frame
// node render.cjs job.json DIR --stills       two frames per scene, for checking
const fs = require('fs'), { spawn } = require('child_process');
const { chromium } = require(require('path').join(__dirname, '../../node_modules/playwright-core'));
(async () => {
  const job = JSON.parse(fs.readFileSync(process.argv[2])), out = process.argv[3], stills = process.argv[4] === '--stills';
  const b = await chromium.launch({ args: ['--font-render-hinting=none', '--force-color-profile=srgb', '--allow-file-access-from-files', ...(job.args || [])] });
  const p = await b.newPage({ viewport: { width: (job.size || [1080, 1920])[0], height: (job.size || [1080, 1920])[1] } }), errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  await p.goto('file://' + job.page);
  await p.evaluate(() => window.ready);
  const cdp = await p.context().newCDPSession(p);
  const shot = async (t) => { await p.evaluate((x) => window.draw(x), t); return Buffer.from((await cdp.send('Page.captureScreenshot', { format: 'jpeg', quality: 93 })).data, 'base64'); };
  if (process.argv[4] === '--range') {                   // silent clip of part of the film
    const [from, to] = [+process.argv[5], +process.argv[6]];
    const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', '30', '-i', '-', '-c:v', 'libx264', '-crf', '19', '-pix_fmt', 'yuv420p', out], { stdio: ['pipe', 'inherit', 'inherit'] });
    const done = new Promise((res) => ff.on('close', res));
    for (let i = 0; i < Math.round((to - from) * 30); i++) { const buf = await shot(from + i / 30); if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r)); }
    ff.stdin.end(); await done;
  } else if (process.argv[4] === '--changes') {                 // a moment inside every scene change, and one near the end of each scene
    let n = 0; for (const s of job.timing) { if (s.start > 0) { fs.writeFileSync(`${out}/c${String(n++).padStart(2, '0')}.jpg`, await shot(s.start + 0.34)); } fs.writeFileSync(`${out}/s${String(n).padStart(2, '0')}.jpg`, await shot(s.start + (s.end - s.start) * 0.85)); }
  } else if (stills) {
    let n = 0;
    const fr = (process.argv[5] || '0.3,0.85').split(',').map(Number);
    for (const s of job.timing) for (const f of fr) fs.writeFileSync(`${out}/${String(n++).padStart(2, '0')}.jpg`, await shot(s.start + (s.end - s.start) * f));
  } else {
    const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(job.fps), '-i', '-', '-i', job.audio, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', out], { stdio: ['pipe', 'inherit', 'inherit'] });
    const done = new Promise((res, rej) => ff.on('close', (c) => (c ? rej(new Error('ffmpeg ' + c)) : res())));
    for (let i = 0; i < Math.ceil(job.duration * job.fps); i++) { const buf = await shot(i / job.fps); if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r)); }
    ff.stdin.end(); await done;
  }
  if (errors.length) { console.error(errors.slice(0, 5)); process.exitCode = 1; }
  await b.close();
})();
