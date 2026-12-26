// Acceptance tests of SKILL.md's Voice-over section: node --test skills/demo-recorder/scripts/voice_over.test.js
// Real recordings; only the Kokoro model is a stand-in, so nothing is downloaded.
const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync, spawnSync } = require('child_process');

const script = (body) => ({ mode: 0o755, body: `#!/usr/bin/env bash\nset -e\n${body}\n` });
const write = (file, { mode, body }) => {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, body, { mode });
};

// Called as `python kokoro_tts.py <voice> --script <json> <wav>`: logs its input, writes a tone of volume $TONE.
const PYTHON = script(`echo "$2" > "$LOG/voice"; cp "$4" "$LOG/lines.json"
ffmpeg -y -loglevel error -f lavfi -i "sine=440:d=60,volume=$TONE" -ar 24000 "$5"; echo wrote`);

function record(t, scenario, args = [], tone = 0) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'voice_test_'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  write(path.join(dir, 'env/bin/python'), PYTHON);
  fs.writeFileSync(path.join(dir, 's.json'), JSON.stringify(scenario));
  const out = path.join(dir, 'out.mp4');
  execFileSync('node', [path.join(__dirname, 'record_demo.js'), path.join(dir, 's.json'), '-o', out, ...args],
    { env: { ...process.env, KOKORO_ENV: path.join(dir, 'env'), LOG: dir, TONE: String(tone) } });
  const volume = spawnSync('ffmpeg', ['-i', out, '-af', 'volumedetect', '-f', 'null', '-'], { encoding: 'utf8' }).stderr;
  return {
    voice: fs.readFileSync(path.join(dir, 'voice'), 'utf8').trim(),
    lines: JSON.parse(fs.readFileSync(path.join(dir, 'lines.json'), 'utf8')),
    seconds: Number(execFileSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', out])),
    db: Number(volume.match(/mean_volume: (\S+)/)[1]),
  };
}

const FIVE = 'one two three four five'; // about 2.65 s with its lead and tail
const terminal = (...steps) => ({ scenes: [{ type: 'terminal', hold: 0, steps }] });

// req: demo, voice, say
test('every kind of say: is spoken, from its own moment', (t) => {
  const r = record(t, {
    title: 'T', title_duration: 0.1, say: 'opening',
    scenes: [
      { type: 'title', title: 'S', duration: 0.1, say: 'section' },
      { type: 'terminal', hold: 0, steps: [{ wait: 2 }, { say: 'terminal' }] },
      { type: 'browser', url: 'data:text/html,hi', hold: 0, steps: [{ say: 'browser' }] },
    ],
    outro: 'O', outro_say: 'closing',
  }, ['--no-music'], 1);
  assert.deepEqual(r.lines.map((l) => l.text), ['opening', 'section', 'terminal', 'browser', 'closing']);
  assert.ok(r.lines[2].start - r.lines[1].start > 2, 'the terminal line waits for the step before it');
  assert.ok(r.db > -40, `the voice is in the video: ${r.db} dB`);
});

// req: demo, voice, no overlap
test('the next line, a title card and the video wait for the line in progress', (t) => {
  const r = record(t, {
    title: 'T', title_duration: 0.1, say: FIVE,
    ...terminal({ say: FIVE, pause: 0 }, { say: FIVE, pause: 0 }),
  }, ['--no-music']);
  const [card, first, second] = r.lines.map((l) => l.start);
  assert.ok(first - card > 2.6, `card ${card}, first ${first}`);
  assert.ok(second - first > 2.6, `first ${first}, second ${second}`);
  assert.ok(r.seconds - second > 2.5, `second ${second}, end ${r.seconds}`);
});

// req: demo, voice, narrator
test('the narrator is --voice, else voice:, else af_heart', (t) => {
  const say = terminal({ say: 'hi' });
  assert.equal(record(t, say, ['--no-music']).voice, 'af_heart');
  assert.equal(record(t, { ...say, voice: 'bm_george' }, ['--no-music']).voice, 'bm_george');
  assert.equal(record(t, { ...say, voice: 'bm_george' }, ['--no-music', '--voice', 'am_michael']).voice, 'am_michael');
});

// req: demo, voice, music volume
test('music under a voice plays at 0.12 unless --volume is given', (t) => {
  const say = terminal({ say: FIVE });
  const { db } = record(t, say);
  assert.ok(Math.abs(db - record(t, say, ['--volume', '0.12']).db) < 1.5);
  assert.ok(record(t, say, ['--volume', '0.35']).db - db > 6);
});

// req: demo, voice, setup
test('the first use sets Kokoro up in ~/.kokoro-tts, the next does not', (t) => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'voice_test_'));
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  write(path.join(home, 'bin/uname'), script('echo Linux'));
  write(path.join(home, 'python'), script('echo wrote'));
  write(path.join(home, 'bin/uv'), script(`echo "$1" >> "$HOME/uv.log"
if [ "$1" = venv ]; then mkdir -p "\${@: -1}/bin"; cp "$HOME/python" "\${@: -1}/bin/python"; fi`));
  const { KOKORO_ENV, ...env } = process.env;
  const speak = () => execFileSync(path.join(__dirname, 'kokoro_tts.sh'), ['af_heart', 'x.wav', 'hi'],
    { env: { ...env, HOME: home, PATH: `${home}/bin:${env.PATH}` } });
  speak();
  assert.ok(fs.existsSync(path.join(home, '.kokoro-tts/.kokoro-env/bin/python')));
  speak();
  assert.equal(fs.readFileSync(path.join(home, 'uv.log'), 'utf8'), 'venv\npip\n');
});
