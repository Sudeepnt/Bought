// Pictures in a video: a library image (CC0 or ours) or a story image the owner has cleared. Never chosen by a plan
// directly (it is not in the plan schema): the editor's "image" scene becomes this template, and build.py fills src with
// a file:// address (renderer) or a small data: URI (the desk's preview). Each picture moves slowly; never a still.
'use strict';
const { esc, str, oneOf } = require('./_kit.cjs');

const MOTIONS = ['push_in', 'pull_back', 'pan_left', 'pan_right', 'drift'];
const safeSrc = (s) => (/^(file:\/\/|data:image\/(png|jpeg|webp|gif);base64,)/.test(String(s || '')) ? String(s) : '');

const photo = {
  id: 'photo', internal: true, summary: 'A picture that moves slowly (push in, pull back, pan or drift), with a short caption and its credit.',
  fields: () => ({ src: str('set by the build: the picture file'), motion: oneOf(MOTIONS, 'how the picture moves'), caption: str('a few words about the picture'), credit: str('who made it, shown small') }),
  required: ['src'],
  render(d) {
    const src = safeSrc(d.src);
    const img = src ? `<img src="${esc(src)}" alt="">` : '<span class="ph-none"></span>';
    return {
      stage: `<figure class="ph m-${MOTIONS.includes(d.motion) ? d.motion : 'push_in'}">${img}${d.caption ? `<figcaption>${esc(d.caption)}</figcaption>` : ''}${d.credit ? `<small>${esc(d.credit)}</small>` : ''}</figure>`,
      nocard: true,
    };
  },
};

module.exports = [photo];
module.exports.MOTIONS = MOTIONS;
