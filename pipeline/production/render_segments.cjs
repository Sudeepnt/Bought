/* Concatenate story renders from the approved studio. The worker adds the soundtrack. */
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const category = process.argv[2];
const categories = ['geopolitics', 'technology', 'business'];
if (!categories.includes(category)) throw new Error('Unknown Bought roundup category');

const episode = path.resolve('episodes', category);
const input = fs.readFileSync(path.join(episode, 'timeline.json'), 'utf8');
const timeline = JSON.parse(input);
const timelineHash = createHash('sha256').update(input).digest('hex');
const stories = timeline.chunks.slice(1);
if (stories.length !== 10) throw new Error('A roundup needs ten stories');
const engine = category === 'geopolitics' ? 'geopolitics' : 'category';
const renderer = path.resolve('engines', engine, 'render-story.cjs');
const segments = path.join(episode, 'segments');
const fps = 24;

function run(command, args) {
  const result = spawnSync(command, args, { stdio: 'inherit' });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${command} failed (${result.status ?? result.signal})`);
}

function renderStory(story, index) {
  const label = String(index + 1).padStart(2, '0');
  const video = path.join(segments, label + '.mp4');
  const metadata = path.join(segments, label + '.json');
  const first = index === 0 ? 0 : Math.ceil(story.start * fps);
  const last = Math.ceil((stories[index + 1]?.start ?? timeline.duration) * fps);
  const cached = fs.existsSync(metadata) && fs.existsSync(video) && JSON.parse(fs.readFileSync(metadata, 'utf8'));
  if (cached && cached.timeline === timelineHash && cached.story === story.id && cached.theme === story.world_id &&
      cached.from_frame === first && cached.to_frame === last && fs.statSync(video).size > 1024) {
    return video;
  }
  run(process.execPath, [renderer, episode, String(index)]);
  const rendered = JSON.parse(fs.readFileSync(metadata, 'utf8'));
  if (rendered.story !== story.id || rendered.from_frame !== first || rendered.to_frame !== last) {
    throw new Error(`Unexpected frame range for story ${index + 1}`);
  }
  fs.writeFileSync(metadata + '.tmp', JSON.stringify({ ...rendered, timeline: timelineHash }));
  fs.renameSync(metadata + '.tmp', metadata);
  return video;
}

const clips = stories.map(renderStory);
const playlist = path.join(episode, 'concat.txt');
const quote = file => "'" + file.replaceAll("'", "'\\''") + "'";
fs.writeFileSync(playlist, clips.map(file => `file ${quote(file)}\n`).join(''));
const temporary = path.join(episode, '.video.mp4');
run('ffmpeg', ['-nostdin', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', playlist,
               '-map', '0:v:0', '-c', 'copy', '-movflags', '+faststart', temporary]);
fs.renameSync(temporary, path.join(episode, 'video.mp4'));
