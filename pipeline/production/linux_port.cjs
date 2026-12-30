// Loaded before the approved film renderer (node --require) so the same files run on a Linux server without a graphics card.
// The Mac version names a Mac Chromium and Apple's Metal. Here Chromium is the server's own and drawing is done in software.
// Nothing about the picture is changed: page, scenes, sizes, timing and capture stay the renderer's.
const fs = require('fs'), path = require('path'), Module = require('module'), cp = require('child_process');
const SOFTWARE = ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'];
const GRAPHICS = /^--(use-gl|use-angle|use-cmd-decoder|enable-gpu|disable-gpu$|gpu-|enable-features=.*(metal|vulkan))/i;

function options(given = {}) {
  const o = { ...given, headless: true, args: [...(given.args || []).filter((a) => !GRAPHICS.test(a)), ...SOFTWARE] };
  delete o.channel;
  if (process.env.BOUGHT_CHROMIUM) o.executablePath = process.env.BOUGHT_CHROMIUM;
  else if (o.executablePath && !fs.existsSync(o.executablePath)) delete o.executablePath;
  return o;
}

function patch(type) {
  if (!type || type.__bought) return;
  for (const name of ['launch', 'launchPersistentContext']) {
    const original = type[name];
    if (typeof original !== 'function') continue;
    type[name] = name === 'launch' ? function (o) { return original.call(this, options(o)); } : function (dir, o) { return original.call(this, dir, options(o)); };
  }
  Object.defineProperty(type, '__bought', { value: true });
}

// The server has playwright-core; the Mac had playwright, sometimes by its full path. Both drive the same browser the same way.
const resolve = Module._resolveFilename;
Module._resolveFilename = function (request, ...rest) {
  try { return resolve.call(this, request, ...rest); } catch (error) {
    if (!/(^|[\\/])playwright(-core)?$/.test(request)) throw error;
    return resolve.call(this, 'playwright-core', ...rest);
  }
};

const load = Module._load;
Module._load = function (request, ...rest) {
  const got = load.call(this, request, ...rest);
  if (/(playwright|puppeteer)(-core)?([\\/]index(\.js)?)?$/.test(request)) patch(got && (got.chromium || (typeof got.launch === 'function' ? got : null)));
  return got;
};

// Homebrew's ffmpeg by full path, and Apple's video chip as the encoder.
const tool = (f) => (typeof f === 'string' && path.isAbsolute(f) && !fs.existsSync(f) && /^\/(opt\/homebrew|usr\/local|Applications)\//.test(f) ? path.basename(f) : f);
const encoder = (a) => (Array.isArray(a) ? a.flatMap((x) => (x === 'h264_videotoolbox' ? ['libx264', '-preset', 'veryfast', '-crf', '16'] : [x])) : a);
for (const name of ['spawn', 'spawnSync', 'execFile', 'execFileSync']) {
  const original = cp[name];
  cp[name] = function (file, args, ...rest) { return original.call(this, tool(file), encoder(args), ...rest); };
}
