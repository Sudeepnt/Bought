// The theme kit: a video's look as a recipe of small, tested components instead of one of 20 fixed themes.
//
//   { name, palette: {bg, ink, mute, line, accent, accent2}, background, frame, type, caption, card, transition,
//     motion, line_style, fill, layout: {"9x16": .., "16x9": ..} }
//
// compile(recipe) returns a theme object in the same shape as themes/*.json (id, name, tokens, css, fonts, layout), plus
// what the renderer needs (transition, speed, SVG defs). Every component only writes CSS for the frame's existing parts
// (.bgl, .top, .card, .cap, .dg), so every component works with every template in both ratios.
// Palette rules (contrast) and novelty rules are checked in Python (pipeline/editorial/check.py), before anything renders.
'use strict';
const crypto = require('crypto');

const hexRe = /^#[0-9a-f]{6}$/;
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
const lum = (h) => { const [r, g, b] = rgb(h).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const mix = (a, b, p) => `color-mix(in srgb,${a} ${p}%,${b})`;
const alpha = (c, p) => `color-mix(in srgb,${c} ${p}%,transparent)`;

/* ---------- components ---------- */
// Each returns { bg?: CSS background, css?: [rules], defs?: SVG, ... }. "&" is the theme's selector (.t-<id>), "&.w" its 16:9 frame,
// "&.v" a rule that must beat the frame's own order rules.
const BACKGROUND = {
  solid: (p) => p.bg,
  'radial-glow': (p) => `radial-gradient(110% 75% at 50% 32%,${mix(p.accent, p.bg, 16)},${p.bg} 72%)`,
  'linear-gradient': (p) => `linear-gradient(168deg,${mix(p.accent2, p.bg, 16)},${p.bg} 62%)`,
  'paper-grain': (p, dark) => `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'><filter id='g'><feTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 ${dark ? 1 : 0} 0 0 0 0 ${dark ? 1 : 0} 0 0 0 0 ${dark ? 1 : 0} 0 0 0 ${dark ? '.07' : '.09'} 0'/></filter><rect width='100%' height='100%' filter='url(%23g)'/></svg>`)}"),${p.bg}`,
  grid: (p) => `linear-gradient(${alpha(p.line, 12)} 1px,transparent 1px) 0 0/6cqw 6cqw,linear-gradient(90deg,${alpha(p.line, 12)} 1px,transparent 1px) 0 0/6cqw 6cqw,${p.bg}`,
  dots: (p) => `radial-gradient(${alpha(p.line, 22)} .5px,transparent 1.1px) 0 0/2.6cqw 2.6cqw,${p.bg}`,
  blueprint: (p) => `linear-gradient(${alpha(p.accent2, 22)} 1px,transparent 1px) 0 0/12cqw 12cqw,linear-gradient(90deg,${alpha(p.accent2, 22)} 1px,transparent 1px) 0 0/12cqw 12cqw,linear-gradient(${alpha(p.accent2, 9)} 1px,transparent 1px) 0 0/3cqw 3cqw,linear-gradient(90deg,${alpha(p.accent2, 9)} 1px,transparent 1px) 0 0/3cqw 3cqw,${p.bg}`,
  'diagonal-stripes': (p) => `repeating-linear-gradient(135deg,${alpha(p.line, 7)} 0 1.6cqw,transparent 1.6cqw 3.6cqw),${p.bg}`,
  halftone: (p) => `radial-gradient(circle at 0 0,${alpha(p.accent, 16)} 18%,transparent 19%) 0 0/3cqw 3cqw,radial-gradient(circle at 0 0,${alpha(p.accent, 10)} 18%,transparent 19%) 1.5cqw 1.5cqw/3cqw 3cqw,${p.bg}`,
  'soft-blobs': (p) => `radial-gradient(48% 30% at 18% 22%,${alpha(p.accent, 20)},transparent 70%),radial-gradient(42% 26% at 86% 70%,${alpha(p.accent2, 20)},transparent 70%),radial-gradient(36% 22% at 30% 92%,${alpha(p.line, 12)},transparent 70%),${p.bg}`,
};

const FRAME = {
  none: () => [],
  'thin-border': () => ['& .bgl::before{content:"";position:absolute;inset:2.6cqw;border:1px solid var(--frame)}', '&.w .bgl::before{inset:1.2cqw}'],
  'corner-brackets': () => ['& .bgl::before{content:"";position:absolute;inset:2.4cqw;background:linear-gradient(var(--frame),var(--frame)) 0 0/7cqw 2px,linear-gradient(var(--frame),var(--frame)) 0 0/2px 7cqw,linear-gradient(var(--frame),var(--frame)) 100% 0/7cqw 2px,linear-gradient(var(--frame),var(--frame)) 100% 0/2px 7cqw,linear-gradient(var(--frame),var(--frame)) 0 100%/7cqw 2px,linear-gradient(var(--frame),var(--frame)) 0 100%/2px 7cqw,linear-gradient(var(--frame),var(--frame)) 100% 100%/7cqw 2px,linear-gradient(var(--frame),var(--frame)) 100% 100%/2px 7cqw;background-repeat:no-repeat}',
    '&.w .bgl::before{inset:1.2cqw;background-size:3.4cqw 2px,2px 3.4cqw,3.4cqw 2px,2px 3.4cqw,3.4cqw 2px,2px 3.4cqw,3.4cqw 2px,2px 3.4cqw}'],
  'film-edge': () => ['& .bgl::before,& .bgl::after{content:"";position:absolute;top:0;bottom:0;width:3.2cqw;background:repeating-linear-gradient(180deg,transparent 0 1.4cqw,var(--frame) 1.4cqw 3.4cqw,transparent 3.4cqw 4.8cqw);opacity:.5}',
    '& .bgl::before{left:.8cqw}', '& .bgl::after{right:.8cqw}', '&.w .bgl::before,&.w .bgl::after{width:1.4cqw;background-size:100% 2.4cqw}'],
  'broadsheet-rules': () => ['& .bgl::before,& .bgl::after{content:"";position:absolute;left:4cqw;right:4cqw;height:1.1cqw;border-top:3px double var(--frame);border-bottom:1px solid var(--frame)}', '& .bgl::before{top:2.2cqw}', '& .bgl::after{bottom:2.2cqw}', '&.w .bgl::before,&.w .bgl::after{left:2cqw;right:2cqw;height:.5cqw}', '&.w .bgl::before{top:1cqw}', '&.w .bgl::after{bottom:1cqw}'],
  'tape-corners': () => ['& .bgl::before,& .bgl::after{content:"";position:absolute;top:1.6cqw;width:16cqw;height:4.4cqw;background:var(--tape);opacity:.55}', '& .bgl::before{left:-2cqw;transform:rotate(-24deg)}', '& .bgl::after{right:-2cqw;transform:rotate(24deg)}', '&.w .bgl::before,&.w .bgl::after{width:8cqw;height:2.2cqw;top:.8cqw}'],
  'rounded-card': () => ['& .bgl::before{content:"";position:absolute;inset:2cqw;border-radius:5cqw;border:1px solid var(--frame);background:var(--panel)}', '&.w .bgl::before{inset:1cqw;border-radius:2cqw}'],
  'side-rail': () => ['& .bgl::before{content:"";position:absolute;left:0;top:0;bottom:0;width:1.6cqw;background:var(--acc)}', '&.w .bgl::before{width:.7cqw}'],
};

// display, headings, text (UI), mono; the caption face and size. Fraunces, Newsreader, Geist, Geist Mono are the site's own.
const TYPE = {
  'serif-classic': { disp: 'Fraunces', head: 'Newsreader', ui: 'Geist', mono: 'Geist Mono', cap: 'head', size: 5.4 },
  'serif-grotesk-a': { disp: 'Playfair Display', head: 'Newsreader', ui: 'Space Grotesk', mono: 'JetBrains Mono', cap: 'ui', size: 4.8 },
  'serif-grotesk-b': { disp: 'Instrument Serif', head: 'IBM Plex Serif', ui: 'Archivo', mono: 'Geist Mono', cap: 'ui', size: 4.7 },
  'grotesk-bold': { disp: 'Bricolage Grotesque', head: 'Bricolage Grotesque', ui: 'Bricolage Grotesque', mono: 'JetBrains Mono', cap: 'ui', size: 4.9, weight: 700 },
  'condensed-news': { disp: 'Barlow Condensed', head: 'IBM Plex Serif', ui: 'Archivo', mono: 'JetBrains Mono', cap: 'disp', size: 6.4, weight: 700, upper: true },
  'mono-tech': { disp: 'JetBrains Mono', head: 'Space Grotesk', ui: 'Space Grotesk', mono: 'JetBrains Mono', cap: 'mono', size: 4.2 },
  'editorial-italic': { disp: 'Instrument Serif', head: 'Newsreader', ui: 'Geist', mono: 'Geist Mono', cap: 'disp', size: 6, style: 'italic', weight: 400 },
  'plex-sober': { disp: 'IBM Plex Serif', head: 'IBM Plex Serif', ui: 'Archivo', mono: 'JetBrains Mono', cap: 'head', size: 5 },
  'display-playfair': { disp: 'Playfair Display', head: 'Playfair Display', ui: 'Geist', mono: 'Geist Mono', cap: 'disp', size: 5.6, weight: 600 },
  'space-grotesk': { disp: 'Space Grotesk', head: 'Newsreader', ui: 'Space Grotesk', mono: 'Geist Mono', cap: 'ui', size: 4.8, weight: 600 },
};
const FALLBACK = { disp: 'Georgia,serif', head: 'Georgia,serif', ui: 'ui-sans-serif,system-ui,sans-serif', mono: 'ui-monospace,Menlo,monospace' };

const CAPTION = {
  'lower-third-bar': () => ['& .cap{text-align:left;margin:0 4cqw 5cqw;padding:3cqw 4cqw 3.4cqw;background:var(--panel2);border-left:1.2cqw solid var(--acc)}', '&.w .cap{margin:0 3.6cqw 2cqw;padding:1.1cqw 2cqw;border-left-width:.5cqw}'],
  'bottom-sheet': () => ['& .cap{margin:0 3cqw 3cqw;padding:4.4cqw 5cqw 5.6cqw;border-radius:4cqw;background:var(--panel2);border:1px solid var(--frame)}', '&.w .cap{margin:0 3.6cqw 1.8cqw;padding:1.3cqw 3cqw;border-radius:1.6cqw}'],
  boxed: () => ['& .cap span{background:var(--ink);color:var(--bg-solid);padding:.6cqw 1.8cqw;border-radius:.8cqw;line-height:1.5}', '&.w .cap span{padding:.3cqw .9cqw;border-radius:.4cqw}'],
  'underline-sweep': () => ['& .cap span{background:linear-gradient(var(--acc),var(--acc)) 0 100%/100% .7cqw no-repeat;padding-bottom:.6cqw}', '&.w .cap span{background-size:100% .3cqw}'],
  'word-highlight': () => ['& .cap .wd{background:linear-gradient(var(--mark),var(--mark)) 0 0/0% 100% no-repeat;color:inherit;animation:wdhl .35s both;border-radius:.4cqw;padding:0 .3cqw}', '@keyframes wdhl{to{background-size:100% 100%;color:var(--markink)}}'],
  'side-tag': () => ['& .cap{text-align:left;padding-left:12cqw;position:relative}', '& .cap::before{content:"";position:absolute;left:5cqw;top:2.6cqw;width:4cqw;height:4cqw;border-radius:1cqw;background:var(--acc)}', '&.w .cap{padding-left:6cqw}', '&.w .cap::before{left:3.6cqw;top:1.6cqw;width:1.4cqw;height:1.4cqw;border-radius:.4cqw}'],
};

const CARD = {
  ticket: () => ['& .card{border:1.5px dashed var(--cardline);border-radius:1.2cqw;position:relative;overflow:visible}', '& .card::before,& .card::after{content:"";position:absolute;top:50%;width:3.2cqw;height:3.2cqw;margin-top:-1.6cqw;border-radius:50%;background:var(--bg-solid);border:1.5px dashed var(--cardline)}', '& .card::before{left:-1.8cqw}', '& .card::after{right:-1.8cqw}', '&.w .card::before,&.w .card::after{width:1.4cqw;height:1.4cqw;margin-top:-.7cqw}', '&.w .card::before{left:-.8cqw}', '&.w .card::after{right:-.8cqw}'],
  'sticky-note': () => ['& .card{background:var(--note);color:var(--noteink);border:0;border-radius:.4cqw;transform:rotate(-.8deg);box-shadow:0 1.2cqw 2.4cqw rgba(0,0,0,.22)}', '& .card .s{color:var(--noteink);opacity:.7}'],
  'browser-window': () => ['& .card{position:relative;padding-top:7cqw;border-radius:1.8cqw}', '& .card::before{content:"";position:absolute;left:0;right:0;top:0;height:4.6cqw;border-bottom:1px solid var(--cardline);border-radius:1.8cqw 1.8cqw 0 0;background:radial-gradient(circle,var(--acc) 0 .8cqw,transparent .9cqw) 3cqw 50%/2.6cqw 2.6cqw no-repeat,radial-gradient(circle,var(--mute) 0 .8cqw,transparent .9cqw) 6cqw 50%/2.6cqw 2.6cqw no-repeat,radial-gradient(circle,var(--mute) 0 .8cqw,transparent .9cqw) 9cqw 50%/2.6cqw 2.6cqw no-repeat,var(--panel2)}',
    '&.w .card{padding-top:3.2cqw;border-radius:.8cqw}', '&.w .card::before{height:2.1cqw;border-radius:.8cqw .8cqw 0 0;background-size:1.2cqw 1.2cqw,1.2cqw 1.2cqw,1.2cqw 1.2cqw;background-position:1.4cqw 50%,2.8cqw 50%,4.2cqw 50%}'],
  'index-card': () => ['& .card{border-radius:.6cqw;background:repeating-linear-gradient(180deg,transparent 0 4.2cqw,var(--rulec) 4.2cqw calc(4.2cqw + 1px)),var(--card);border-left:.5cqw solid var(--acc)}', '&.w .card{background:repeating-linear-gradient(180deg,transparent 0 2cqw,var(--rulec) 2cqw calc(2cqw + 1px)),var(--card);border-left-width:.25cqw}'],
  'newspaper-clipping': () => ['& .card{border-radius:0;border:0;background:var(--clip);color:var(--clipink);clip-path:polygon(0 0,100% 0,100% 94%,96% 100%,92% 94%,88% 100%,84% 94%,80% 100%,76% 94%,72% 100%,68% 94%,64% 100%,60% 94%,56% 100%,52% 94%,48% 100%,44% 94%,40% 100%,36% 94%,32% 100%,28% 94%,24% 100%,20% 94%,16% 100%,12% 94%,8% 100%,4% 94%,0 100%);padding-bottom:4.6cqw}', '& .card .h,& .card .q{font-family:var(--head)}', '& .card .s{color:var(--clipink);opacity:.7}', '&.w .card{padding-bottom:2.4cqw}'],
  'plain-panel': () => ['& .card{border-radius:2cqw;border:0;background:var(--panel2)}', '&.w .card{border-radius:1cqw}'],
};

// how the frames move: the renderer turns these into the seam between scenes (render.cjs)
const TRANSITION = { cut: 'cut', wipe: 'wipe', slide: 'slide', push: 'push', 'fade-colour': 'fade-colour', iris: 'iris' };

// timing of the entrances (cards, captions, drawings); loops (spinning, scanning, the ticker) keep their own
const MOTION = {
  calm: { ease: 'cubic-bezier(.25,.1,.25,1)', speed: 0.85 },
  snappy: { ease: 'cubic-bezier(.2,.9,.2,1)', speed: 1.25 },
  bouncy: { ease: 'cubic-bezier(.34,1.56,.64,1)', speed: 1 },
  mechanical: { ease: 'linear', speed: 1.1 },
};
const LOOPS = ':not(.float):not(.spin):not(.scan):not(.bob):not(.arr):not(.ah):not(.wave i):not(.tk span):not(.lf)';

const LINE = {
  thin: () => ['& .dg .ln{stroke-width:.8}', '& .dg .lf{stroke-width:.7}', '& .dg .ac{stroke-width:1.2}'],
  medium: () => [],
  thick: () => ['& .dg .ln{stroke-width:2}', '& .dg .lf{stroke-width:1.6}', '& .dg .ac{stroke-width:2.6}', '& .dg .lt{stroke-width:1.2}'],
  'hand-drawn': (id) => [`& .dg{filter:url(#wob-${id})}`],
};
const FILL = {
  none: () => ['& .dg .lf{fill:none}', '& .dg .part.hot .lf{fill:var(--atint)}'],
  hatch: (id) => [`& .dg .lf{fill:url(#hatch-${id})}`, `& .dg .part.hot .lf{fill:url(#hatcha-${id})}`],
  dots: (id) => [`& .dg .lf{fill:url(#dots-${id})}`, `& .dg .part.hot .lf{fill:url(#dotsa-${id})}`],
  flat: () => ['& .dg .lf{fill:color-mix(in srgb,var(--line) 20%,transparent)}'],
};

// where the parts sit, per ratio (the frame's own grid in 16:9, its flex order in 9:16)
const LAYOUT = {
  '9x16': {
    standard: [],
    'headline-top': ['&.v .cap{order:1;padding:3.4cqw 6cqw 0;text-align:left}', '&.v .card{order:4;margin-bottom:6cqw}', '&.v .wave{order:5}'],
    masthead: ['& .top{flex-direction:column;align-items:flex-start;gap:1.4cqw}', '& .brand{font-size:9.4cqw}', '& .top .no{margin-left:0}'],
    centred: ['& .top{justify-content:center}', '& .top .no{margin-left:0}', '& .card{text-align:center}', '& .cap{text-align:center}'],
    'bottom-sheet': ['&.v .stage{order:1}', '&.v .card{order:3;margin-top:0}', '&.v .cap{order:4}'],
    'card-bottom': ['&.v .card{order:5;margin:0 4.5cqw 6cqw}', '&.v .cap{padding-bottom:3cqw}'],
    'rule-left': ['& .card{border-left:.9cqw solid var(--acc)}', '& .cap{text-align:left;padding-left:9cqw}'],
  },
  '16x9': {
    standard: [],
    'split-left': ['&.w .in{grid-template-columns:42% minmax(0,1fr);grid-template-rows:auto minmax(0,1fr) auto auto}', '&.w .card{grid-row:2;align-self:start;margin-top:2.4cqw}', '&.w .stage{grid-row:2/4}', '&.w .cap{grid-column:1;grid-row:3;text-align:left;padding:1cqw 2cqw 2.6cqw 3.6cqw;margin:0}', '&.w.nc .stage{grid-row:2}', '&.w.nc .cap{grid-column:1/-1;text-align:center;padding:1cqw 12cqw 2.6cqw}'],   // no card: the stage keeps the full width
    'split-right': ['&.w .in{grid-template-columns:minmax(0,1fr) 38%}', '&.w .card{grid-column:2;margin:0 3.6cqw 0 0}', '&.w .stage{grid-column:1}'],
    'headline-top': ['&.w .in{grid-template-rows:auto auto minmax(0,1fr) auto}', '&.w .cap{grid-row:2;text-align:left;padding:1.2cqw 3.6cqw 0}', '&.w .card,&.w .stage{grid-row:3}', '&.w .wave,&.w .tk{grid-row:4}'],
    masthead: ['&.w .top{margin:0 3.6cqw;padding:2cqw 0 1.2cqw;border-bottom:2px solid var(--line)}', '&.w .brand{font-size:4.4cqw}'],
    centred: ['&.w .top{justify-content:center}', '&.w .top .no{margin-left:2cqw}', '&.w .cap{text-align:center}'],
    'wide-stage': ['&.w .in{grid-template-columns:30% minmax(0,1fr)}', '&.w .card{margin-right:1cqw}'],
  },
};

const OPTIONS = {
  background: Object.keys(BACKGROUND), frame: Object.keys(FRAME), type: Object.keys(TYPE), caption: Object.keys(CAPTION), card: Object.keys(CARD),
  transition: Object.keys(TRANSITION), motion: Object.keys(MOTION), line_style: Object.keys(LINE), fill: Object.keys(FILL),
  layout: { '9x16': Object.keys(LAYOUT['9x16']), '16x9': Object.keys(LAYOUT['16x9']) },
};
const FIELDS = ['background', 'frame', 'type', 'caption', 'card', 'transition', 'motion', 'line_style', 'fill'];
const PALETTE = ['bg', 'ink', 'mute', 'line', 'accent', 'accent2'];

/** The recipe without its name, keys sorted, hex lower case: the same string Python hashes (editorial/check.py recipe_hash). */
function canonical(recipe) {
  const sort = (v) => (Array.isArray(v) ? v.map(sort) : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, sort(v[k])])) : typeof v === 'string' && /^#[0-9a-fA-F]{6}$/.test(v) ? v.toLowerCase() : v);
  const { name, ...rest } = recipe;
  return JSON.stringify(sort(rest));
}
const recipeHash = (recipe) => crypto.createHash('sha256').update(canonical(recipe)).digest('hex');

/** What is wrong with a recipe's shape (unknown component, bad colour). Empty when it can be compiled. */
function problems(recipe) {
  const bad = [];
  if (!recipe || typeof recipe !== 'object') return ['the recipe is not an object'];
  for (const k of PALETTE) if (!hexRe.test(String((recipe.palette || {})[k] || '').toLowerCase())) bad.push(`palette.${k} must be a #rrggbb colour`);
  for (const k of FIELDS) if (!OPTIONS[k].includes(recipe[k])) bad.push(`${k} ${JSON.stringify(recipe[k])} is not one of ${OPTIONS[k].join(', ')}`);
  for (const r of ['9x16', '16x9']) if (!OPTIONS.layout[r].includes((recipe.layout || {})[r])) bad.push(`layout.${r} ${JSON.stringify((recipe.layout || {})[r])} is not one of ${OPTIONS.layout[r].join(', ')}`);
  return bad;
}

function defs(id, p, recipe) {
  const out = [];
  if (recipe.line_style === 'hand-drawn') out.push(`<filter id="wob-${id}" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence type="fractalNoise" baseFrequency=".035" numOctaves="2" seed="7"/><feDisplacementMap in="SourceGraphic" scale="3.2"/></filter>`);
  if (recipe.fill === 'hatch') {
    out.push(`<pattern id="hatch-${id}" patternUnits="userSpaceOnUse" width="6" height="6" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="${p.line}" stroke-opacity=".45" stroke-width="1.4"/></pattern>`);
    out.push(`<pattern id="hatcha-${id}" patternUnits="userSpaceOnUse" width="6" height="6" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="${p.accent}" stroke-opacity=".75" stroke-width="1.8"/></pattern>`);
  }
  if (recipe.fill === 'dots') {
    out.push(`<pattern id="dots-${id}" patternUnits="userSpaceOnUse" width="5" height="5"><circle cx="2.5" cy="2.5" r=".9" fill="${p.line}" fill-opacity=".5"/></pattern>`);
    out.push(`<pattern id="dotsa-${id}" patternUnits="userSpaceOnUse" width="5" height="5"><circle cx="2.5" cy="2.5" r="1.2" fill="${p.accent}" fill-opacity=".85"/></pattern>`);
  }
  return out.length ? `<svg class="kitdefs" width="0" height="0" style="position:absolute" aria-hidden="true"><defs>${out.join('')}</defs></svg>` : '';
}

/** A recipe as a theme the library can draw. Throws when the recipe has problems(). */
function compile(recipe) {
  const bad = problems(recipe);
  if (bad.length) throw new Error('theme recipe: ' + bad.join('; '));
  const p = Object.fromEntries(PALETTE.map((k) => [k, recipe.palette[k].toLowerCase()]));
  const id = 'r-' + recipeHash(recipe).slice(0, 10);
  const dark = lum(p.bg) < 0.3;
  const onAccent = contrast(p.accent, p.bg) >= contrast(p.accent, p.ink) ? p.bg : p.ink;
  const onMark = contrast(p.accent2, p.ink) >= contrast(p.accent2, p.bg) ? p.ink : p.bg;
  const ty = TYPE[recipe.type];
  const fam = (k) => `"${ty[k]}",${FALLBACK[k]}`;
  const tokens = {
    '--bg': BACKGROUND[recipe.background](p, dark), '--bg-solid': p.bg, '--ink': p.ink, '--mute': p.mute, '--line': p.line, '--acc': p.accent, '--accink': onAccent,
    '--mark': p.accent2, '--markink': onMark, '--card': mix(p.ink, p.bg, dark ? 6 : 4), '--cardline': alpha(p.line, 45),
    '--disp': fam('disp'), '--head': fam('head'), '--ui': fam('ui'), '--mono': fam('mono'), '--headfont': 'var(--head)',
    '--capfont': `var(--${ty.cap})`, '--capsize': `${ty.size}cqw`, '--capweight': String(ty.weight || 500), '--capstyle': ty.style || 'normal',
    '--frame': alpha(p.line, 55), '--panel': alpha(p.ink, dark ? 4 : 3), '--panel2': mix(p.ink, p.bg, dark ? 9 : 6), '--tape': p.accent2,
    '--note': mix(p.accent2, '#ffffff', 55), '--noteink': '#2a2723', '--clip': '#f4efe3', '--clipink': '#2a2723', '--rulec': alpha(p.line, 18),
  };
  const mo = MOTION[recipe.motion];
  const css = [
    ...FRAME[recipe.frame](), ...CAPTION[recipe.caption](), ...CARD[recipe.card](), ...LINE[recipe.line_style](id), ...FILL[recipe.fill](id),
    ...LAYOUT['9x16'][recipe.layout['9x16']].filter((r) => !r.startsWith('&.w')).map((r) => r.replace(/^&\.v /, '&:not(.w).v ').replace(/^& /, '&:not(.w) ')),
    ...LAYOUT['16x9'][recipe.layout['16x9']],
    `& .card,& .cap span,& mark,& .stage *${LOOPS}{animation-timing-function:${mo.ease}}`,
  ];
  if (ty.upper) css.push('& .cap span{text-transform:uppercase;letter-spacing:.01em}');
  // keyframes are global: give them their own line, outside the theme's selector
  const keyframes = css.filter((r) => r.startsWith('@keyframes'));
  return {
    id, n: 0, name: String(recipe.name || id), description: 'A recipe theme', recipe: { ...recipe, palette: p }, dark,
    fonts: { display: ty.disp, head: ty.head, ui: ty.ui, mono: ty.mono }, layout: { ...recipe.layout },
    tokens, css: css.filter((r) => !r.startsWith('@keyframes')), keyframes,
    defs: defs(id, p, recipe), transition: recipe.transition, speed: mo.speed, words: recipe.caption === 'word-highlight',
  };
}

/** A random valid recipe from a seed: the property tests and the zero-failure stand-in editor use it. */
function random(seed, name) {
  let s = seed >>> 0 || 1;
  const r = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
  const pick = (a) => a[Math.floor(r() * a.length)];
  const hsl = (h, sat, l) => { const f = (n) => { const k = (n + h / 30) % 12, a = sat * Math.min(l, 1 - l); return l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)); }; return '#' + [f(0), f(8), f(4)].map((x) => Math.round(x * 255).toString(16).padStart(2, '0')).join(''); };
  for (;;) {
    const dark = r() < 0.6, h = r() * 360, ha = (h + 120 + r() * 120) % 360, hb = (ha + 90 + r() * 90) % 360;
    const palette = dark
      ? { bg: hsl(h, 0.25 + r() * 0.3, 0.07 + r() * 0.07), ink: hsl(h, 0.2, 0.92), mute: hsl(h, 0.15, 0.68), line: hsl(h, 0.35, 0.62), accent: hsl(ha, 0.85, 0.62), accent2: hsl(hb, 0.6, 0.6) }
      : { bg: hsl(h, 0.3 + r() * 0.3, 0.93 + r() * 0.04), ink: hsl(h, 0.25, 0.14), mute: hsl(h, 0.12, 0.4), line: hsl(h, 0.35, 0.3), accent: hsl(ha, 0.75, 0.38), accent2: hsl(hb, 0.55, 0.42) };
    if (contrast(palette.ink, palette.bg) < 4.5 || contrast(palette.mute, palette.bg) < 3 || contrast(palette.accent, palette.bg) < 3) continue;
    const recipe = { name: name || `Recipe ${seed}`, palette };
    for (const k of FIELDS) recipe[k] = pick(OPTIONS[k]);
    recipe.layout = { '9x16': pick(OPTIONS.layout['9x16']), '16x9': pick(OPTIONS.layout['16x9']) };
    return recipe;
  }
}

/** The kit as the briefing and the checker read it. */
const catalogue = () => ({ options: OPTIONS, palette: PALETTE, fields: FIELDS, fonts: Object.fromEntries(Object.entries(TYPE).map(([k, v]) => [k, `${v.disp} / ${v.head} / ${v.ui} / ${v.mono}`])) });

module.exports = { compile, problems, random, catalogue, canonical, recipeHash, contrast, lum, OPTIONS, FIELDS, PALETTE, TYPE };
