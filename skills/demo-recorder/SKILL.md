---
name: demo-recorder
description: Record short demo videos (MP4, optional GIF) of anything that runs in a browser or a terminal — tool tours, startup guides, PR/feature demos, CLI walkthroughs — using Playwright, with captions, a visible cursor, title cards, a mock terminal, background music and an optional voice-over (local Kokoro text-to-speech).
---

# Demo recorder

Turns a YAML scenario into a finished MP4 in one pass. You bring a running target
(a web app, a page, a CLI) and a story.

- Playwright drives a headless Chromium and records the tab.
- Terminal scenes play in a mock terminal (xterm.js) in the same tab, so browser and
  terminal footage land in one recording.
- ffmpeg converts to MP4 and adds background music with fade in/out.

Files:
- `scripts/record_demo.js` — the recorder. Needs `node`, `playwright`, `ffmpeg` 4.4+, and for a
  YAML scenario `yaml` or `js-yaml` (a `.json` scenario needs neither). Run it from the
  project root: it takes the modules the project has installed.
- `scripts/make_music.js` — the generated music moods behind `--music`.
- `scripts/kokoro_tts.sh`, `kokoro_tts.py`, `kokoro_setup.sh` — the voice behind `say:` (see Voice-over).
- `assets/xterm.js`, `assets/xterm.css` — xterm.js 5.5, inlined so no network is needed.
- `examples/live-share/` — `app.js` (a note app whose state lives in the tab) and
  `scenario.yaml`, which uses `overlay`, `paste: clipboard` and `capture` together.

## Workflow

0. **Use the project's Playwright first.** If it has `playwright.config.*`, an `e2e/` or
   `tests/` folder, or `playwright` in its dependencies:
   - start the app as the config's `webServer` (or the e2e run script) does: same port,
     env and seeded test data;
   - take selectors and click-paths from the e2e specs, page objects and helpers;
   - nothing to install: the recorder uses the project's Playwright, and falls back to
     another installed copy when that one lacks its browser or video encoder.
   Without one, start at step 1.
1. **Get the target running where the browser can reach it:** locally (`127.0.0.1`), with
   the repo's own run script or skill, or at a reachable URL. Put made-up sample data on
   screen, never real customer or tenant data.
2. **Map the screens before writing the scenario.** With a throwaway Playwright script,
   open each screen, screenshot it, and dump `button, a, input, textarea, select,
   [aria-label]` with their text and labels. Prefer stable selectors:
   `[aria-label="..."]`, `text="Exact text"`, `button:has-text("Run")`; add `>> nth=0`
   when text repeats. App state persists between runs, so use a fresh data directory or
   instance when the story needs a clean start.
3. **Write the scenario** (format below) from the story: one caption per idea,
   1–2 s of `wait` after anything the viewer must read, 20–60 s total. See Pacing.
4. **Record** (see Commands).
5. **Check before delivering.** Build a contact sheet and look at it:
   `ffmpeg -i out.mp4 -vf "fps=1/4,scale=640:-1,tile=4x4" -frames:v 1 sheet.png`.
   Fix wrong clicks, missing captions, stray terminal warnings and blank or loading
   frames, then re-record.
6. **Deliver** the MP4 (and GIF if asked), and say which parts were scripted.

## Shaping common kinds of demo

- **Tool tour** — open on the landing screen, one scene per main feature, captions
  saying what each does, an outro naming the tool.
- **Startup guide** — number the captions as steps ("1 · Install", "2 · Connect", …).
  Start with the terminal scene of setup commands, then the first-run flow in the
  browser on a fresh instance, ending on the first useful result.
- **PR / feature demo** — run the PR branch locally. Open with a title card naming the
  change, show the before state if it helps (the base branch as its own scene), then the
  new behaviour, with `highlight:` on what changed. Keep it under 30–45 s so it can be
  attached to the PR.
- **CLI walkthrough** — terminal scenes only; use `comment:` lines as narration and
  `clear` between topics.
- **App + another tool** (a terminal, an AI agent) — make the other tool's scenes
  `overlay: true`. Script the other tool's side, but make the app's own changes real (its
  API, e.g. curl from a browser `run:` with a `capture:`d id), never faked in the page.

## Pacing

- Keep captions short. Split one idea into a "…" pair ("3 · Click Share…" /
  "3 · …the link is copied to the clipboard") so a caption never covers a toast or the
  element being shown.
- Hold transient UI: `hover:` a toast or tooltip so it stays open while the viewer reads it.
- Slow down for anything that happens off-screen (clipboard, another app): show the empty
  target (~2.5 s), caption the action ("paste the link (Ctrl+V)", ~2.5 s), then show the
  result (~2.5 s).

## Commands

```bash
node scripts/record_demo.js scenario.yaml -o out/demo.mp4                 # generated music, calm
node scripts/record_demo.js scenario.yaml -o out/demo.mp4 --music lofi   # calm|bright|ambient|lofi|bounce|steps
node scripts/record_demo.js scenario.yaml -o out/demo.mp4 --music track.mp3 --volume 0.3
node scripts/record_demo.js scenario.yaml -o out/demo.mp4 --no-music --gif --speed 1.3
```

`--speed` > 1 shortens waits and typing; `--gif` also writes a 960-px GIF; `--voice` picks the
narrator (see Voice-over).
A supplied music track is looped and trimmed to the video length.
Generated music: `node scripts/make_music.js -d 45 --mood lofi -o m.wav` (same moods; `--bpm` overrides the tempo).

## Scenario format

```yaml
title: Feature name in 30 seconds   # optional opening title card
subtitle: One-line context
title_duration: 2.5
viewport: [1280, 720]
scenes:
  - type: terminal
    window_title: terminal
    cwd: /path/to/project
    steps:
      - caption: "1 · Start the app"
      - comment: "serves on http://localhost:3000"
      - run: "npm start"
        output: |                    # scripted: the command is not executed
          > app@1.0.0 start
          Listening on http://localhost:3000
      - run: "mytool --help"         # real: executed, actual output shown
        max_lines: 14
        stderr: false
  - type: browser
    url: http://127.0.0.1:3000/
    steps:
      - caption: "2 · Sign in with the demo account"
      - type: {selector: '[aria-label="Email"]', text: "demo@example.com", delay: 40}
      - click: 'button:has-text("Continue")'
      - wait_for: 'text="Welcome"'
      - highlight: '[data-testid="new-widget"]'
      - wait: 2
  - type: title
    title: Section break
    duration: 2
outro: Thanks for watching
outro_subtitle: repo or command to remember
```

Browser steps (each may add `pause: <seconds>`, default 0.6):
`goto: url` · `caption: text` · `hide_caption` · `click: selector` · `hover: selector` ·
`type: {selector, text, delay?, clear?}` · `press: Enter` · `select: {selector, value}` ·
`scroll: pixels` · `wait: seconds` · `wait_for: selector` · `highlight: selector` · `eval: js` ·
`run: cmd` (a real shell command while the page is on screen, e.g. an API call the page reacts
to; fails the recording on a non-zero exit) · `say: text` (see Voice-over) · `dialog: text` (answers the next native
alert/confirm/prompt, which the video cannot show — caption it) ·
`capture: {as: NAME, selector?, attr?, eval?, clipboard?: true}` (stores a value read now:
the element's `attr`, else its value or text; an `eval` result; or the clipboard text).
Reach into an iframe with `iframe.sel >> internal:control=enter-frame >> inner.sel`.
Scene options: `url` (none: continue on the current page), `wait_until` (also used by
`goto:` steps), `hold` (seconds to linger at the end, default 1).

Terminal steps: `run: cmd` (options: `output`, `max_lines`, `line_delay`, `stderr`,
`timeout`, `delay` per typed char) · `type_only: cmd` · `paste: text` / `paste: clipboard`
(the whole text, or what the page copied, at the prompt at once; never executed, optional
scripted `output`) · `comment: text` · `clear` · `caption` · `hide_caption` · `say` · `wait`.
Scene options: `window_title`, `cwd`, `env`, `prompt`, `font_size`, `theme`, `cols`, `overlay`.

`overlay: true` (terminal and title scenes) draws the scene over the current page and removes
it at the end, so the next browser scene continues on the same live page. Without it the
scene replaces the page, and state held by the tab (a live connection, sessionStorage,
unsaved edits) is lost.

`$NAME` / `${NAME}` expands from `capture:` values and the environment in browser `url`,
`goto:` and `run:`; in terminal `run:`, `type_only:` and `paste:` (typed on screen) from
captures only, so a secret in the environment never shows. Captures come from the page:
quote them in commands.

## Voice-over

`say: text` speaks a line from that moment, with Kokoro, on this machine: as a step in any
scene, as `say:` on a title scene, or top-level `say:` / `outro_say:` for the opening and outro cards. <!-- req: demo, voice, say: a line is spoken from its say -->

- Lines never overlap: the next `say`, a title card's end and the video's end wait for the
  line in progress. Other steps carry on meanwhile. <!-- req: demo, voice, no overlap -->
- First use runs `scripts/kokoro_setup.sh` (about a minute, downloads the model); the env lives
  in `~/.kokoro-tts`. Needs `uv`, on macOS also Homebrew. <!-- req: demo, voice, setup: first use sets up Kokoro -->
- Voices: `af_heart` (default), `am_michael` (US male), `bm_george` (UK male), from `--voice`
  or a top-level `voice:`. <!-- req: demo, voice, narrator -->
- Music plays at 0.12 under a voice unless `--volume` is given. <!-- req: demo, voice, music volume -->
- Lines are generated before recording starts, so a wrong voice name or missing `uv` fails at once. <!-- req: demo, voice, up front -->
- Write for the ear: spell out what would be misread ("M P 4", "dev powers").
- One line alone: `scripts/kokoro_tts.sh am_michael sample.wav "Hello there"`.

## Terminal mock

Terminal scenes are not a capture of a real terminal: the recorder types each command into
an xterm.js window, then writes the output line by line.

Output comes from one of two places:
- **Real** — `run: cmd` executes the command in `cwd` and shows what it printed (ANSI
  colors kept). Keep these quick and read-only: `--help`, `ls`, `git log --oneline -5`.
- **Scripted** — add `output: |` with the lines to show; nothing is executed. Use it for
  commands that never exit, take long, change state or can't run here. Copy the lines
  from a real run.

## Notes

- Clicks move a visible red cursor dot to the target; captions sit bottom-centre, above every
  layer the recorder adds and just under the cursor dot.
- The context is granted `clipboard-read` and `clipboard-write`.
- No sound reported? Some in-app previews play muted. Check the track with
  `ffmpeg -i out.mp4 -af volumedetect -f null -` (mean_volume near -91 dB is silence), and
  send the music alone (`ffmpeg -i out.mp4 -vn -t 15 music.mp3`) to tell a silent file
  from a muted player.
- 1280×720 is a good default; use `[1920, 1080]` for crisper full-screen playback.
