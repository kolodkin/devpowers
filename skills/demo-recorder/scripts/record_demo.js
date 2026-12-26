#!/usr/bin/env node
// Record a short demo video from a scenario (YAML or JSON) using Playwright.
//
//   node record_demo.js scenario.yaml -o demo.mp4 [--music calm|bright|ambient|lofi|bounce|steps|track.mp3 | --no-music]
//                       [--volume 0.35] [--speed 1.3] [--gif] [--voice af_heart]
//
// SKILL.md lists every scene and step type.
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync, spawnSync } = require('child_process');
const { makeMusic, MOODS } = require('./make_music.js');

const ASSETS = path.join(__dirname, '..', 'assets');

// Every installed copy of a module: the project's own first (run from its root), then
// whatever Node finds for this script.
function copies(...names) {
  const found = new Set();
  for (const name of names) {
    for (const paths of [[process.cwd()], undefined]) {
      try {
        found.add(require.resolve(name, paths && { paths }));
      } catch {}
    }
  }
  if (!found.size) throw new Error(`cannot find ${names.join(' or ')}: npm install ${names[0]}`);
  return [...found];
}

function loadScenario(file) {
  const text = fs.readFileSync(file, 'utf8');
  if (file.endsWith('.json')) return JSON.parse(text);
  const yaml = require(copies('yaml', 'js-yaml')[0]);
  return (yaml.parse || yaml.load)(text);
}

const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

// Stacking, top down: cursor dot, caption bar, the recorder's layer (terminal, title card), the page.
const Z = { cursor: 2147483647, caption: 2147483646, layer: 2147483645 };

// Runs in the page: the cursor dot and the caption bar.
function cursorAndCaption(Z) {
  if (window.top !== window || document.getElementById('__demo_cursor')) return; // not once per iframe
  const c = document.createElement('div');
  c.id = '__demo_cursor';
  Object.assign(c.style, { position: 'fixed', left: '-40px', top: '-40px', width: '22px', height: '22px',
    borderRadius: '50%', background: 'rgba(255,80,80,.35)', border: '2px solid rgba(255,80,80,.9)',
    zIndex: Z.cursor, pointerEvents: 'none', transform: 'translate(-50%,-50%)',
    transition: 'width .12s, height .12s' });
  const cap = document.createElement('div');
  cap.id = '__demo_caption';
  Object.assign(cap.style, { position: 'fixed', left: '50%', bottom: '36px', transform: 'translateX(-50%)',
    maxWidth: '80%', padding: '12px 22px', borderRadius: '12px', background: 'rgba(15,17,22,.86)',
    color: '#fff', font: '600 22px/1.3 system-ui, -apple-system, Segoe UI, sans-serif',
    zIndex: Z.caption, pointerEvents: 'none', opacity: '0', transition: 'opacity .3s',
    boxShadow: '0 6px 24px rgba(0,0,0,.35)', textAlign: 'center' });
  const add = () => { document.body.appendChild(c); document.body.appendChild(cap); };
  if (document.body) add(); else document.addEventListener('DOMContentLoaded', add);
  document.addEventListener('mousemove', (e) => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
  document.addEventListener('mousedown', () => { c.style.width = '14px'; c.style.height = '14px'; }, true);
  document.addEventListener('mouseup', () => { c.style.width = '22px'; c.style.height = '22px'; }, true);
  window.__demoCaption = (t) => { cap.textContent = t || ''; cap.style.opacity = t ? '1' : '0'; };
}

const titleHtml = (s) => `<div style="height:100%;display:flex;flex-direction:column;
align-items:center;justify-content:center;background:${s.background || 'linear-gradient(135deg,#141824,#26324a)'};color:#fff;
font-family:system-ui,-apple-system,Segoe UI,sans-serif">
<div style="font-size:56px;font-weight:700;letter-spacing:-.02em">${esc(s.title)}</div>
<div style="font-size:26px;opacity:.7;margin-top:14px">${esc(s.subtitle)}</div></div>`;

// A step is a bare name or a one-key map, plus an optional `pause`.
function parseStep(step, bare) {
  if (typeof step === 'string') step = bare(step);
  const kind = Object.keys(step).find((k) => k !== 'pause');
  return { kind, arg: step[kind], step };
}

class Recorder {
  constructor(page, speed, voice) {
    Object.assign(this, { page, speed, voice, waitUntil: 'networkidle', vars: {}, t0: Date.now(), said: [], sayEnd: 0 });
  }

  // Lines never overlap: the next one, and the end of the video, wait for this one plus a breath.
  async say(text) {
    await this.sayDone();
    const start = (Date.now() - this.t0) / 1000;
    const line = this.voice.get(String(text));
    console.log(`say ${start.toFixed(2)} +${line.seconds.toFixed(2)}  ${text}`);
    this.said.push({ start, file: line.file });
    this.sayEnd = Date.now() + (line.seconds + 0.4) * 1000;
  }

  sayDone() {
    return this.page.waitForTimeout(Math.max(0, this.sayEnd - Date.now()));
  }

  // $NAME / ${NAME} from `capture:` values, then (env = true) from the environment
  expand(s, env = true) {
    return String(s).replace(/\$\{(\w+)\}|\$(\w+)/g,
      (m, a, b) => this.vars[a || b] ?? (env ? process.env[a || b] : undefined) ?? m);
  }

  clipboard() {
    return this.page.evaluate(() => navigator.clipboard.readText());
  }

  sleep(s) {
    return this.page.waitForTimeout((s * 1000) / this.speed);
  }

  caption(text) {
    return this.page.evaluate((t) => window.__demoCaption && window.__demoCaption(t), text);
  }

  // A full-screen layer for a terminal or title scene: over the live page (overlay: true, so the
  // tab's state survives) or on a blank page that replaces it.
  async showLayer(scene, html) {
    if (!scene.overlay) {
      await this.page.setContent("<!doctype html><body style='margin:0;background:#141824'></body>");
      await this.page.evaluate(cursorAndCaption, Z);
    }
    await this.page.evaluate(([html, z]) => {
      const d = document.createElement('div');
      d.id = '__demo_layer';
      d.style.cssText = `position:fixed;inset:0;z-index:${z}`;
      d.innerHTML = html;
      document.body.appendChild(d);
    }, [html, Z.layer]);
  }

  hideLayer() {
    return this.page.evaluate(() => document.getElementById('__demo_layer')?.remove());
  }

  async moveTo(selector) {
    const loc = this.page.locator(selector).first();
    await loc.scrollIntoViewIfNeeded();
    const box = await loc.boundingBox();
    if (!box) return loc;
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    await this.page.mouse.move(x, y, { steps: 25 });
    // over an iframe the page gets no mousemove, so place the dot directly
    await this.page.evaluate(([x, y]) => {
      const c = document.getElementById('__demo_cursor');
      if (c) { c.style.left = x + 'px'; c.style.top = y + 'px'; }
    }, [x, y]);
    await this.sleep(0.25);
    return loc;
  }

  // caption / hide_caption / wait, the same in every scene; false for any other kind
  async commonStep(kind, arg) {
    if (kind === 'caption') await this.caption(arg);
    else if (kind === 'hide_caption') await this.caption('');
    else if (kind === 'say') await this.say(arg);
    else if (kind === 'wait') await this.sleep(Number(arg));
    else return false;
    return true;
  }

  async browserStep(raw) {
    const p = this.page;
    const { kind, arg, step } = parseStep(raw, (s) => ({ [s]: null }));
    if (await this.commonStep(kind, arg)) {
    } else if (kind === 'goto') {
      await p.goto(this.expand(arg), { waitUntil: this.waitUntil });
    } else if (kind === 'click') {
      await (await this.moveTo(arg)).click();
    } else if (kind === 'hover') {
      await this.moveTo(arg);
    } else if (kind === 'type') {
      const loc = await this.moveTo(arg.selector);
      await loc.click();
      if (arg.clear ?? true) await loc.fill('');
      await loc.pressSequentially(arg.text, { delay: (arg.delay ?? 55) / this.speed });
    } else if (kind === 'press') {
      await p.keyboard.press(arg);
    } else if (kind === 'select') {
      await (await this.moveTo(arg.selector)).selectOption(arg.value);
    } else if (kind === 'scroll') {
      for (let i = 0; i < 10; i++) {
        await p.mouse.wheel(0, arg / 10);
        await p.waitForTimeout(35);
      }
    } else if (kind === 'wait_for') {
      await p.locator(arg).first().waitFor({ timeout: 30000 });
    } else if (kind === 'highlight') {
      await p.locator(arg).first().evaluate((e) => {
        e.style.outline = '3px solid #ff5050';
        e.style.outlineOffset = '3px';
        setTimeout(() => { e.style.outline = ''; }, 1800);
      });
      await this.moveTo(arg);
    } else if (kind === 'eval') {
      await p.evaluate(arg);
    } else if (kind === 'run') {
      // a real command while the page is on screen, e.g. an API call the page reacts to
      const r = spawnSync(this.expand(arg), { shell: true, encoding: 'utf8', timeout: 120000 });
      if (r.status !== 0) throw new Error(`run step failed (${r.status}): ${arg}\n${r.stdout}${r.stderr}`);
    } else if (kind === 'capture') {
      // a value only known while recording, for $NAME in later run:, paste: and url values
      let v;
      if (arg.clipboard) v = await this.clipboard();
      else if (arg.eval) v = await p.evaluate(arg.eval);
      else if (arg.attr) v = await p.locator(arg.selector).first().getAttribute(arg.attr);
      else v = await p.locator(arg.selector).first().evaluate((e) => e.value ?? e.innerText);
      if (v == null) throw new Error(`capture ${arg.as}: nothing read`);
      this.vars[arg.as] = String(v).trim();
    } else if (kind === 'dialog') {
      // answers the next alert/confirm/prompt (native dialogs are not in the video)
      p.once('dialog', (d) => d.accept(String(arg)));
    } else {
      throw new Error(`unknown browser step: ${kind}`);
    }
    await this.sleep(step.pause ?? 0.6);
  }

  async openTerminal(scene) {
    const theme = scene.theme || { background: '#0f1116', foreground: '#e6e6e6' };
    const cols = scene.cols ?? 100;
    const read = (f) => fs.readFileSync(path.join(ASSETS, f), 'utf8');
    // selectors scoped to the layer, so an overlay and the app's own classes leave each other alone
    const L = '#__demo_layer';
    await this.showLayer(scene, `<style>${read('xterm.css')}
      ${L}{background:#1c1f26;display:flex;align-items:center;justify-content:center}
      ${L} .win{width:92%;height:86%;border-radius:12px;overflow:hidden;box-shadow:0 20px 60px rgba(0,0,0,.5);
           background:${theme.background};display:flex;flex-direction:column}
      ${L} .bar{height:34px;display:flex;align-items:center;gap:8px;padding:0 14px;background:#2a2e37;
           color:#aaa;font:13px system-ui} ${L} .d{width:12px;height:12px;border-radius:50%}
      ${L} .t{flex:1;padding:14px}</style>
      <div class="win"><div class="bar"><span class="d" style="background:#ff5f57"></span>
      <span class="d" style="background:#febc2e"></span><span class="d" style="background:#28c840"></span>
      <span style="margin-left:10px">${esc(scene.window_title ?? 'terminal')}</span></div><div class="t"></div></div>`);
    // loaded into a private module object, so the app's globals (an AMD define, its own Terminal) stay as they are
    if (!(await this.page.evaluate(() => !!window.__DemoTerminal))) {
      await this.page.evaluate(`(() => { var module = {}, exports = {}, define;\n${read('xterm.js')}
        ;window.__DemoTerminal = module.exports.Terminal; })()`);
    }
    await this.page.evaluate((opts) => {
      const term = new window.__DemoTerminal({ ...opts, cursorBlink: true, convertEol: true,
        fontFamily: 'DejaVu Sans Mono, Menlo, monospace' });
      term.open(document.querySelector('#__demo_layer .t'));
      window.__demoWrite = (s) => new Promise((r) => term.write(s, r));
    }, { fontSize: scene.font_size ?? 18, cols, theme });
    this.prompt = scene.prompt ?? '\x1b[1;32m$\x1b[0m ';
    this.cwd = (scene.cwd ?? process.cwd()).replace(/^~/, os.homedir());
    this.env = { ...process.env, TERM: 'xterm-256color', COLUMNS: String(cols), FORCE_COLOR: '1',
      CLICOLOR_FORCE: '1', ...scene.env };
    await this.tw(this.prompt);
  }

  tw(s) {
    return this.page.evaluate((s) => window.__demoWrite(s), s);
  }

  async terminalStep(raw) {
    const bare = (s) => (['clear', 'hide_caption'].includes(s) ? { [s]: null } : { run: s });
    const { kind, arg, step } = parseStep(raw, bare);
    if (kind === 'run' || kind === 'type_only' || kind === 'paste') {
      // captures only: an env $VAR stays as typed (the shell expands it), so a secret never shows
      const text = kind === 'paste' && arg === 'clipboard' ? await this.clipboard() : this.expand(arg, false);
      if (kind === 'paste') {
        await this.tw(text);
      } else {
        for (const ch of text) {
          await this.tw(ch);
          await this.page.waitForTimeout((step.delay ?? 45) / this.speed);
        }
      }
      await this.sleep(0.35);
      await this.tw('\r\n');
      let out = step.output; // a paste is never executed: it may come from the page
      if (out == null && kind === 'run') {
        const r = spawnSync(text, { shell: true, cwd: this.cwd, env: this.env, encoding: 'utf8',
          timeout: (step.timeout ?? 120) * 1000 });
        out = (r.stdout || '') + ((step.stderr ?? true) ? r.stderr || '' : '');
      }
      if (out != null) {
        let lines = String(out).replace(/\r\n/g, '\n').split('\n');
        if (lines.at(-1) === '') lines.pop();
        const limit = step.max_lines ?? 40;
        if (lines.length > limit) {
          lines = [...lines.slice(0, limit), `\x1b[2m… (${lines.length - limit} more lines)\x1b[0m`];
        }
        for (const ln of lines) {
          await this.tw(ln + '\r\n');
          await this.sleep(step.line_delay ?? 0.03);
        }
      }
      await this.tw(this.prompt);
    } else if (await this.commonStep(kind, arg)) {
    } else if (kind === 'clear') {
      await this.tw('\x1b[2J\x1b[H' + this.prompt);
    } else if (kind === 'comment') {
      await this.tw(`\x1b[2;3m# ${arg}\x1b[0m\r\n` + this.prompt);
    } else {
      throw new Error(`unknown terminal step: ${kind}`);
    }
    await this.sleep(step.pause ?? 0.8);
  }

  async titleCard(scene) {
    await this.showLayer(scene, titleHtml(scene));
    if (scene.say) await this.say(scene.say);
    await this.sleep(scene.duration ?? 2.5);
    if (scene.say) await this.sayDone(); // the card stays up for its own line
  }
}

function parseArgs(argv) {
  const a = { output: 'demo.mp4', music: 'auto', speed: 1, gif: false, noMusic: false };
  for (let i = 0; i < argv.length; i++) {
    const v = argv[i];
    if (v === '-o' || v === '--output') a.output = argv[++i];
    else if (v === '--music') a.music = argv[++i];
    else if (v === '--volume') a.volume = Number(argv[++i]);
    else if (v === '--voice') a.voice = argv[++i];
    else if (v === '--speed') a.speed = Number(argv[++i]);
    else if (v === '--gif') a.gif = true;
    else if (v === '--no-music') a.noMusic = true;
    else if (!v.startsWith('-') && !a.scenario) a.scenario = v;
    else throw new Error(`unknown argument: ${v}`);
  }
  if (!a.scenario) throw new Error('usage: record_demo.js scenario.yaml [-o demo.mp4]');
  if (!a.noMusic && a.music !== 'auto' && !Object.hasOwn(MOODS, a.music) && !fs.existsSync(a.music)) {
    throw new Error(`--music ${a.music}: not a mood (${Object.keys(MOODS).join(', ')}) and no such file`);
  }
  return a;
}

// Every `say:` of the scenario, spoken before the browser opens: the recording can then wait out each line's
// real length, and a wrong voice or a missing tool fails at once. Text -> { file, seconds }.
function synthesize(scenes, voice, work) {
  const said = scenes.flatMap((scene) => [scene.say, ...(scene.steps || []).map((st) => st.say)]);
  if (scenes.some((s) => s.type !== 'title' && s.say !== undefined)) {
    throw new Error('say: on a browser or terminal scene goes in its steps');
  }
  const texts = [...new Set(said.filter((t) => t !== undefined).map((t) => String(t ?? '')))];
  if (texts.some((t) => !t.trim())) throw new Error('a say: has no text');
  if (!texts.length) return new Map();
  const json = path.join(work, 'lines.json');
  fs.writeFileSync(json, JSON.stringify(texts));
  execFileSync(path.join(__dirname, 'kokoro_tts.sh'), [voice, '--lines', json, work], { stdio: 'inherit' });
  return new Map(texts.map((t, i) => {
    const file = path.join(work, `${i}.wav`);
    return [t, { file, seconds: duration(file) }];
  }));
}

const duration = (file) => Number(execFileSync('ffprobe',
  ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', file], { encoding: 'utf8' }));

const ffmpeg = (...args) => execFileSync('ffmpeg', ['-y', '-loglevel', 'error', ...args], { stdio: 'inherit' });

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const sc = loadScenario(args.scenario);
  const [width, height] = sc.viewport || [1280, 720];
  const work = fs.mkdtempSync(path.join(os.tmpdir(), 'demo_'));
  const scenes = [...(sc.scenes || [])];
  if (sc.title) scenes.unshift({ type: 'title', title: sc.title, subtitle: sc.subtitle, duration: sc.title_duration, say: sc.say });
  if (sc.outro) scenes.push({ type: 'title', title: sc.outro, subtitle: sc.outro_subtitle, say: sc.outro_say });
  const voice = synthesize(scenes, args.voice ?? sc.voice ?? 'af_heart', work);
  // A Playwright copy can be installed without its browser or its video encoder: use the first that records.
  let browser, ctx, page, failure;
  for (const copy of copies('playwright')) {
    try {
      browser = await require(copy).chromium.launch();
      ctx = await browser.newContext({ viewport: { width, height }, recordVideo: { dir: work, size: { width, height } },
        ignoreHTTPSErrors: true, ...sc.context });
      await ctx.grantPermissions(['clipboard-read', 'clipboard-write']);
      await ctx.addInitScript(cursorAndCaption, Z);
      page = await ctx.newPage();
      break;
    } catch (e) {
      failure = e;
      await browser?.close();
      page = null;
    }
  }
  if (!page) throw failure;
  const rec = new Recorder(page, args.speed, voice);
  await page.setContent("<body style='margin:0;background:#141824'></body>");
  for (const [i, scene] of scenes.entries()) {
    const kind = scene.type || 'browser';
    console.log(`scene ${i + 1}: ${kind} ${scene.url || scene.title || ''}`);
    if (kind === 'title') {
      await rec.titleCard(scene);
    } else {
      if (kind === 'terminal') {
        await rec.openTerminal(scene);
        await rec.sleep(0.6);
        for (const st of scene.steps || []) await rec.terminalStep(st);
      } else {
        rec.waitUntil = scene.wait_until || 'networkidle';
        if (scene.url) {
          // env expansion only in url, goto: and browser run:, so a secret never lands in typed text
          await page.goto(rec.expand(scene.url), { waitUntil: rec.waitUntil });
          await page.mouse.move(width / 2, height / 2);
          await rec.sleep(0.8);
        }
        for (const st of scene.steps || []) await rec.browserStep(st);
      }
      await rec.caption('');
      await rec.sleep(scene.hold ?? 1);
    }
    if (scene.overlay) await rec.hideLayer(); // the next browser scene continues on the same live page
  }
  await rec.sayDone();
  const dur = (Date.now() - rec.t0) / 1000;
  const video = page.video();
  await ctx.close();
  await browser.close();

  const raw = path.join(work, 'raw.mp4');
  // the recording can stop at the last screen change: hold the last frame to the real end
  ffmpeg('-i', await video.path(), '-vf', `tpad=stop_mode=clone:stop_duration=${dur.toFixed(2)}`, '-t', dur.toFixed(2),
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-r', '30', raw);
  fs.mkdirSync(path.dirname(path.resolve(args.output)), { recursive: true });
  // audio inputs after the video: the spoken lines, then the music
  const inputs = [];
  const chains = [];
  for (const { start, file } of rec.said) {
    inputs.push('-i', file);
    chains.push(`adelay=${Math.round(start * 1000)}:all=1`);
  }
  if (!args.noMusic) {
    let music = args.music;
    const mood = music === 'auto' ? 'calm' : music;
    if (Object.hasOwn(MOODS, mood)) {
      music = path.join(work, 'music.wav');
      makeMusic({ duration: dur + 1, output: music, mood });
    }
    const fade = Math.min(2, dur / 4);
    // quieter under a voice
    chains.push(`volume=${args.volume ?? (chains.length ? 0.12 : 0.35)},afade=t=in:st=0:d=1,` +
      `afade=t=out:st=${Math.max(dur - fade, 0).toFixed(2)}:d=${fade.toFixed(2)}`);
    inputs.push('-stream_loop', '-1', '-i', music);
  }
  if (!chains.length) {
    fs.copyFileSync(raw, args.output);
  } else {
    const mix = `${chains.map((_, i) => `[a${i}]`).join('')}amix=inputs=${chains.length}:normalize=0,apad[a]`;
    ffmpeg('-i', raw, ...inputs, '-filter_complex', [...chains.map((c, i) => `[${i + 1}:a]aformat=sample_rates=44100:channel_layouts=stereo,${c}[a${i}]`), mix].join(';'),
      '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k', '-t', dur.toFixed(2),
      '-movflags', '+faststart', args.output);
  }
  if (args.gif) {
    const gif = args.output.replace(/\.[^.]+$/, '') + '.gif';
    ffmpeg('-i', args.output, '-vf',
      'fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse', gif);
    console.log(`gif: ${gif}`);
  }
  fs.rmSync(work, { recursive: true, force: true });
  console.log(`done: ${args.output} (${dur.toFixed(1)}s)`);
}

main().catch((e) => {
  console.error(e.message || e);
  process.exit(1);
});
