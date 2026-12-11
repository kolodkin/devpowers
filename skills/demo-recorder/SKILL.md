---
name: demo-recorder
description: Record short demo videos (MP4, optional GIF) of anything that runs in a browser or a terminal — tool tours, startup guides, PR/feature demos, CLI walkthroughs — using Playwright, with captions, a visible cursor, title cards, a mock terminal and background music. No voiceover.
---

# Demo recorder

This skill is about *how* to record, not *what* to show. You bring a running target
(a web app, a page, a CLI) and a story; the skill turns a YAML scenario into a
finished MP4 in one pass:

- Playwright drives a headless Chromium and records the tab as video.
- Terminal scenes play in a mock terminal (xterm.js) inside the same tab, so browser
  and terminal footage land in one continuous recording with no other tools.
- ffmpeg converts to MP4 and lays background music under it with fade in/out.

Files:
- `scripts/record_demo.py` — the recorder (needs `playwright`, `pyyaml`, `ffmpeg`).
- `scripts/make_music.py` — generates a soft royalty-free pad (`numpy`); used by `--music auto`.
- `assets/xterm.js`, `assets/xterm.css` — xterm.js 5.5, inlined so no network is needed.

## Workflow

0. **Use the project's Playwright first.** Assume the project already uses Playwright
   until it proves otherwise: look for `playwright.config.*`, an `e2e/` or `tests/`
   folder, and `@playwright/test` / `playwright` in its dependencies. If they're there,
   reuse them:
   - start the app the way the config's `webServer` (or the e2e run script) does, with
     the same port, env and seeded test data;
   - read the existing e2e specs, page objects and helpers for selectors and the
     click-paths through each screen, rather than discovering them from scratch;
   - use the project's installed Playwright browsers when the recorder's own can't launch:
     install the Python `playwright` at the same version as the project's Node one, so both
     look for the same browser build.
   The recorder script itself stays the same; only setup and selectors come from the
   project. Fall back to the steps below when the project has no Playwright.
1. **Get the target running where the browser can reach it.** Headless Chromium only
   sees what this machine sees: start the app locally (`127.0.0.1`) — using the repo's
   own run script or skill if it has one — or use a reachable URL. Put made-up sample
   data on screen, never real customer or tenant data.
2. **Map the screens before writing the scenario.** With a throwaway Playwright script,
   open each screen, screenshot it, and dump `button, a, input, textarea, select,
   [aria-label]` with their text and labels. Prefer stable selectors:
   `[aria-label="..."]`, `text="Exact text"`, `button:has-text("Run")`,
   `button:text-is("Connect")`; add `>> nth=0` when text repeats. Navigation items
   are often links rather than buttons. App state persists between runs (saved
   items, sessions), so reset it or use a fresh data directory/instance if the
   story needs a clean start.
3. **Write the scenario** (format below) from the story: one caption per idea,
   1–2 s of `wait` after anything the viewer must read, 20–60 s total.
4. **Record** (see Commands).
5. **Check before delivering.** Build a contact sheet and look at it:
   `ffmpeg -i out.mp4 -vf "fps=1/4,scale=640:-1,tile=4x4" -frames:v 1 sheet.png`.
   Look for wrong clicks, missing captions, stray warnings in terminal output, and
   blank or loading frames; fix the scenario and re-record.
6. **Deliver** the MP4 (and GIF if asked), and say which terminal scenes used
   scripted output.

## Shaping common kinds of demo

The recorder is the same for all of these; only the scenario changes.

- **Tool tour** — open on the landing screen, one scene per main feature, captions
  saying what each does, an outro naming the tool.
- **Startup guide** — number the captions as steps ("1 · Install", "2 · Connect", …).
  Start with the terminal scene of setup commands, then the first-run flow in the
  browser on a fresh instance, ending on the first useful result.
- **PR / feature demo** — check out the PR branch and run it locally. Open with a title
  card naming the change (PR number and title), show the before state if it helps
  (record the base branch as its own scene or a second video), then the new behaviour,
  captions pointing at what changed (`highlight:` the new element). Keep it under
  30–45 s so it can be attached to the PR.
- **CLI walkthrough** — terminal scenes only; use `comment:` lines as narration and
  `clear` between topics.

## Commands

```bash
python3 scripts/record_demo.py scenario.yaml -o out/demo.mp4                 # generated music
python3 scripts/record_demo.py scenario.yaml -o out/demo.mp4 --music track.mp3 --volume 0.3
python3 scripts/record_demo.py scenario.yaml -o out/demo.mp4 --no-music --gif --speed 1.3
```

`--speed` > 1 shortens waits and typing; `--gif` also writes a 960-px GIF.
A supplied music track is looped and trimmed to the video length.
Generated music: `python3 scripts/make_music.py -d 45 --mood calm|bright --bpm 92 -o m.wav`.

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
to; fails the recording on a non-zero exit) · `dialog: text` (answers the next native
alert/confirm/prompt, which the video cannot show — caption it).
Reach into an iframe with `iframe.sel >> internal:control=enter-frame >> inner.sel`.
Scene options: `url`, `wait_until` (also used by `goto:` steps), `hold` (seconds to linger at the end, default 1).

Terminal steps: `run: cmd` (options: `output`, `max_lines`, `line_delay`, `stderr`,
`timeout`, `delay` per typed char) · `type_only: cmd` · `comment: text` · `clear` ·
`caption` · `hide_caption` · `wait`.
Scene options: `window_title`, `cwd`, `env`, `prompt`, `font_size`, `theme`, `cols`.

`$VAR` / `${VAR}` in a browser scene's `url` and in browser `run:` commands is expanded from the
environment, for values only known at record time such as a session URL. Nothing else is
expanded, so a secret in the environment never ends up typed on screen.

## Terminal mock

Terminal scenes are not a screen capture of a real terminal. The recorder loads an
xterm.js window (title bar, traffic-light dots, dark theme) into the Playwright page,
types each command character by character, then writes the output line by line.

Output comes from one of two places:
- **Real** — `run: cmd` executes the command in `cwd` and shows what it printed
  (ANSI colors kept). Use for quick, read-only commands: `--help`, `ls`, a short query,
  `git log --oneline -5`, a test run that finishes fast.
- **Scripted** — add `output: |` with the lines to show; nothing is executed. Use it for
  commands that never exit (servers, watchers), take long, change state (installs,
  config changes, deploys, pushes), or can't run in this environment. Copy the lines
  from a real run so the demo stays truthful, and tell the user which scenes used it.

## Notes

- Clicks move a visible red cursor dot smoothly to the target; captions sit bottom-centre.
- Commands in `run:` really execute, so keep them read-only or script their output.
- 1280×720 is a good default; use `[1920, 1080]` for crisper full-screen playback.
