// Acceptance tests of SKILL.md's Voice-over section: node --test skills/demo-recorder/scripts/voice_over.test.js
// Real recordings; only the Kokoro model is a stand-in, so nothing is downloaded.
const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { promisify } = require('util');
const run = promisify(require('child_process').execFile);

const write = (file, body) => {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, body, { mode: 0o755 });
};
function tmp(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'voice_test_'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

// Called as `python kokoro_tts.py <voice> --lines <json> <dir>`: each line is a 2 s tone of volume $TONE.
const PYTHON = `#!/usr/bin/env node
const [, , , voice, , json, dir] = process.argv;
if (voice === 'wrong') throw new Error('no such voice');
JSON.parse(require('fs').readFileSync(json)).forEach((_, i) => require('child_process').execFileSync('ffmpeg',
  ['-loglevel', 'error', '-f', 'lavfi', '-i', 'sine=440:d=2,volume=' + process.env.TONE, '-ar', '24000', dir + '/' + i + '.wav']));
console.log('voice=' + voice);
`;

async function record(t, scenario, args = [], tone = 0) {
  const dir = tmp(t);
  write(path.join(dir, 'env/bin/python'), PYTHON);
  write(path.join(dir, 'env/ready'), '');
  write(path.join(dir, 's.json'), JSON.stringify(scenario));
  const out = path.join(dir, 'out.mp4');
  const { stdout } = await run('node', [path.join(__dirname, 'record_demo.js'), path.join(dir, 's.json'), '-o', out, ...args],
    { env: { ...process.env, TMPDIR: dir, KOKORO_ENV: path.join(dir, 'env'), TONE: String(tone) } });
  const { stderr } = await run('ffmpeg', ['-i', out, '-af', 'volumedetect', '-f', 'null', '-']);
  const probe = await run('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', out]);
  return {
    voice: stdout.match(/voice=(\S+)/)[1],
    lines: [...stdout.matchAll(/^say (\S+) \S+  (.*)$/gm)].map((m) => ({ start: Number(m[1]), text: m[2] })),
    seconds: Number(probe.stdout),
    db: Number(stderr.match(/mean_volume: (\S+)/)[1]),
    audio: stderr.match(/Audio: aac.*/)[0],
  };
}

const terminal = (...steps) => ({ scenes: [{ type: 'terminal', hold: 0, steps }] });

// req: demo, voice, say
test('every kind of say: is spoken, from its own moment', async (t) => {
  const r = await record(t, {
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
test('the next line, a title card and the video wait for the line in progress', async (t) => {
  const r = await record(t, {
    title: 'T', title_duration: 0.1, say: 'a',
    ...terminal({ say: 'b', pause: 0 }, { say: 'c', pause: 0 }),
  }, ['--no-music']);
  const [card, first, second] = r.lines.map((l) => l.start);
  assert.ok(first - card > 2.3, `card ${card}, first ${first}`);
  assert.ok(second - first > 2.3, `first ${first}, second ${second}`);
  assert.ok(r.seconds - second > 2, `second ${second}, end ${r.seconds}`);
});

// req: demo, voice, narrator
test('the narrator is --voice, else voice:, else af_heart', async (t) => {
  const say = terminal({ say: 'hi' });
  const all = await Promise.all([record(t, say, ['--no-music']), record(t, { ...say, voice: 'bm_george' }, ['--no-music']),
    record(t, { ...say, voice: 'bm_george' }, ['--no-music', '--voice', 'am_michael'])]);
  assert.deepEqual(all.map((r) => r.voice), ['af_heart', 'bm_george', 'am_michael']);
});

// req: demo, voice, music volume
test('music under a voice plays at 0.12 unless --volume is given', async (t) => {
  const say = terminal({ say: 'hi' });
  const [auto, same, loud] = await Promise.all([[], ['--volume', '0.12'], ['--volume', '0.35']].map((a) => record(t, say, a)));
  assert.ok(Math.abs(auto.db - same.db) < 1.5, `${auto.db} ${same.db}`);
  assert.ok(loud.db - auto.db > 6, `${loud.db} ${auto.db}`);
  assert.match(auto.audio, /44100 Hz, stereo/);
});

// req: demo, voice, up front
test('a line that cannot be spoken fails before anything is recorded', async (t) => {
  const failure = (scenario, args) => record(t, scenario, args).then(() => assert.fail('recorded'), (e) => e);
  const [wrong, empty] = await Promise.all([failure(terminal({ say: 'hi' }), ['--voice', 'wrong']), failure(terminal({ say: null }))]);
  assert.match(wrong.stderr, /no such voice/);
  assert.match(empty.stderr, /a say: has no text/);
  assert.doesNotMatch(wrong.stdout + empty.stdout, /scene 1/);
});

// req: demo, voice, setup
test('the first use sets Kokoro up in ~/.kokoro-tts, again if interrupted, then never', async (t) => {
  const home = tmp(t);
  const sh = (body) => `#!/usr/bin/env bash\nset -e\n${body}\n`;
  write(path.join(home, 'bin/uname'), sh('echo Linux'));
  write(path.join(home, 'python'), sh(''));
  write(path.join(home, 'bin/uv'), sh(`echo "$1" >> "$HOME/uv.log"
if [ "$1" = venv ]; then mkdir -p "\${@: -1}/bin"; cp "$HOME/python" "\${@: -1}/bin/python"; exit; fi
[ -z "$OFFLINE" ]`));
  const { KOKORO_ENV, ...env } = process.env;
  const speak = (more) => run(path.join(__dirname, 'kokoro_tts.sh'), ['af_heart', 'x.wav', 'hi'],
    { env: { ...env, HOME: home, PATH: `${home}/bin:${env.PATH}`, ...more } });
  await assert.rejects(speak({ OFFLINE: '1' }));
  await speak();
  assert.ok(fs.existsSync(path.join(home, '.kokoro-tts/.kokoro-env/bin/python')));
  await speak();
  assert.equal(fs.readFileSync(path.join(home, 'uv.log'), 'utf8'), 'venv\npip\npip\n');
});
