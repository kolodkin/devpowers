#!/usr/bin/env python3
"""Record a short demo video from a YAML scenario using Playwright.

Usage:
    python3 record_demo.py scenario.yaml -o demo.mp4 [--music track.mp3 | --music auto | --no-music]

Scenario format (see SKILL.md for every step type):
    title: Query view tour
    viewport: [1280, 720]
    scenes:
      - type: browser
        url: http://localhost:8000
        steps:
          - caption: "Open the query view"
          - click: "text=Query"
          - type: {selector: "#sql", text: "SELECT 1"}
          - wait: 1.5
      - type: terminal
        steps:
          - run: "ls -la"
"""
import argparse, html, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

import yaml
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets"

CURSOR_JS = r"""
(() => {
  if (window.top !== window || document.getElementById('__demo_cursor')) return;  // not once per iframe
  const c = document.createElement('div');
  c.id = '__demo_cursor';
  Object.assign(c.style, {position:'fixed', left:'-40px', top:'-40px', width:'22px', height:'22px',
    borderRadius:'50%', background:'rgba(255,80,80,.35)', border:'2px solid rgba(255,80,80,.9)',
    zIndex:2147483647, pointerEvents:'none', transform:'translate(-50%,-50%)',
    transition:'width .12s, height .12s'});
  const cap = document.createElement('div');
  cap.id = '__demo_caption';
  Object.assign(cap.style, {position:'fixed', left:'50%', bottom:'36px', transform:'translateX(-50%)',
    maxWidth:'80%', padding:'12px 22px', borderRadius:'12px', background:'rgba(15,17,22,.86)',
    color:'#fff', font:'600 22px/1.3 system-ui, -apple-system, Segoe UI, sans-serif',
    zIndex:2147483646, pointerEvents:'none', opacity:'0', transition:'opacity .3s',
    boxShadow:'0 6px 24px rgba(0,0,0,.35)', textAlign:'center'});
  const add = () => { document.body.appendChild(c); document.body.appendChild(cap); };
  if (document.body) add(); else document.addEventListener('DOMContentLoaded', add);
  document.addEventListener('mousemove', e => { c.style.left = e.clientX+'px'; c.style.top = e.clientY+'px'; }, true);
  document.addEventListener('mousedown', () => { c.style.width='14px'; c.style.height='14px'; }, true);
  document.addEventListener('mouseup', () => { c.style.width='22px'; c.style.height='22px'; }, true);
  window.__demoCursor = true;
  window.__demoCaption = (t) => { cap.textContent = t || ''; cap.style.opacity = t ? '1' : '0'; };
})();
"""

TITLE_HTML = """<!doctype html><html><body style="margin:0;height:100vh;display:flex;flex-direction:column;
align-items:center;justify-content:center;background:{bg};color:#fff;font-family:system-ui,-apple-system,Segoe UI,sans-serif">
<div style="font-size:56px;font-weight:700;letter-spacing:-.02em">{title}</div>
<div style="font-size:26px;opacity:.7;margin-top:14px">{subtitle}</div></body></html>"""


class Recorder:
    def __init__(self, page, speed=1.0):
        self.page, self.speed, self.wait_until = page, speed, "networkidle"

    def sleep(self, s):
        self.page.wait_for_timeout(int(s * 1000 / self.speed))

    def caption(self, text):
        self.page.evaluate("t => window.__demoCaption && window.__demoCaption(t)", text)

    def move_to(self, selector):
        loc = self.page.locator(selector).first
        loc.scroll_into_view_if_needed()
        box = loc.bounding_box()
        if not box:
            return loc
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        self.page.mouse.move(x, y, steps=25)
        # over an iframe the page gets no mousemove, so place the dot directly
        self.page.evaluate("([x, y]) => { const c = document.getElementById('__demo_cursor');"
                           " if (c) { c.style.left = x + 'px'; c.style.top = y + 'px'; } }", [x, y])
        self.sleep(0.25)
        return loc

    def common_step(self, kind, arg):
        """caption / hide_caption / wait, the same in every scene; False for any other kind."""
        if kind == "caption":
            self.caption(arg)
        elif kind == "hide_caption":
            self.caption("")
        elif kind == "wait":
            self.sleep(float(arg))
        else:
            return False
        return True

    # ---- browser steps -------------------------------------------------
    def browser_step(self, step):
        p = self.page
        if isinstance(step, str):
            step = {step: None}
        (kind, arg), = [(k, v) for k, v in step.items() if k != "pause"]
        if self.common_step(kind, arg):
            pass
        elif kind == "goto":
            p.goto(arg, wait_until=self.wait_until)
        elif kind == "click":
            self.move_to(arg).click()
        elif kind == "hover":
            self.move_to(arg)
        elif kind == "type":
            loc = self.move_to(arg["selector"])
            loc.click()
            if arg.get("clear", True):
                loc.fill("")
            loc.press_sequentially(arg["text"], delay=int(arg.get("delay", 55) / self.speed))
        elif kind == "press":
            p.keyboard.press(arg)
        elif kind == "select":
            self.move_to(arg["selector"]).select_option(arg["value"])
        elif kind == "scroll":
            dy = arg if isinstance(arg, (int, float)) else arg.get("y", 400)
            for _ in range(10):
                p.mouse.wheel(0, dy / 10)
                p.wait_for_timeout(35)
        elif kind == "wait_for":
            p.locator(arg).first.wait_for(timeout=30000)
        elif kind == "highlight":
            p.locator(arg).first.evaluate(
                "e => { e.style.outline='3px solid #ff5050'; e.style.outlineOffset='3px';"
                " setTimeout(() => { e.style.outline=''; }, 1800); }")
            self.move_to(arg)
        elif kind == "eval":
            p.evaluate(arg)
        elif kind == "run":  # a real command while the page is on screen, e.g. an API call the page reacts to
            r = subprocess.run(os.path.expandvars(arg), shell=True, capture_output=True, text=True, timeout=120)
            if r.returncode:
                sys.exit(f"run step failed ({r.returncode}): {arg}\n{r.stdout}{r.stderr}")
        elif kind == "dialog":  # answer the next alert/confirm/prompt (native dialogs are not in the video)
            p.once("dialog", lambda d: d.accept(str(arg)))
        else:
            raise ValueError(f"unknown browser step: {kind}")
        self.sleep(float(step.get("pause", 0.6)))

    # ---- terminal ------------------------------------------------------
    def open_terminal(self, scene):
        theme = scene.get("theme", {"background": "#0f1116", "foreground": "#e6e6e6"})
        css = (ASSETS / "xterm.css").read_text()
        js = (ASSETS / "xterm.js").read_text()
        title = html.escape(scene.get("window_title", "terminal"))
        self.page.set_content(f"""<!doctype html><html><head><style>{css}
          body{{margin:0;height:100vh;background:#1c1f26;display:flex;align-items:center;justify-content:center}}
          .win{{width:92%;height:86%;border-radius:12px;overflow:hidden;box-shadow:0 20px 60px rgba(0,0,0,.5);
               background:{theme['background']};display:flex;flex-direction:column}}
          .bar{{height:34px;display:flex;align-items:center;gap:8px;padding:0 14px;background:#2a2e37;
               color:#aaa;font:13px system-ui}} .d{{width:12px;height:12px;border-radius:50%}}
          #t{{flex:1;padding:14px}}</style></head><body>
          <div class="win"><div class="bar"><span class="d" style="background:#ff5f57"></span>
          <span class="d" style="background:#febc2e"></span><span class="d" style="background:#28c840"></span>
          <span style="margin-left:10px">{title}</span></div><div id="t"></div></div>
          <script>{js}</script><script>
          var term = new Terminal({{fontSize:{scene.get('font_size', 18)}, cols:{scene.get('cols', 100)},
            cursorBlink:true, convertEol:true,
            fontFamily:'DejaVu Sans Mono, Menlo, monospace', theme:{json.dumps(theme)}}});
          term.open(document.getElementById('t'));
          window.w = s => new Promise(r => term.write(s, r));
          </script></body></html>""")
        self.page.add_script_tag(content=CURSOR_JS)
        self.prompt = scene.get("prompt", "\x1b[1;32m$\x1b[0m ")
        self.cwd = os.path.expanduser(scene.get("cwd", os.getcwd()))
        self.env = {**os.environ, "TERM": "xterm-256color", "COLUMNS": str(scene.get("cols", 100)),
                    "FORCE_COLOR": "1", "CLICOLOR_FORCE": "1", **{k: str(v) for k, v in scene.get("env", {}).items()}}
        self.tw(self.prompt)

    def tw(self, s):
        self.page.evaluate("s => window.w(s)", s)

    def terminal_step(self, step):
        if isinstance(step, str):
            step = {step: None} if step in ("clear", "hide_caption") else {"run": step}
        kind = next(k for k in step if k != "pause")
        arg = step[kind]
        if kind in ("run", "type_only"):
            for ch in arg:
                self.tw(ch)
                self.page.wait_for_timeout(int(step.get("delay", 45) / self.speed))
            self.sleep(0.35)
            self.tw("\r\n")
            if kind == "run":
                out = step.get("output")
                if out is None:
                    r = subprocess.run(arg, shell=True, cwd=self.cwd, env=self.env, capture_output=True,
                                       text=True, timeout=step.get("timeout", 120))
                    out = r.stdout + (r.stderr if step.get("stderr", True) else "")
                lines = out.replace("\r\n", "\n").split("\n")
                if lines and lines[-1] == "":
                    lines.pop()
                limit = step.get("max_lines", 40)
                if len(lines) > limit:
                    lines = lines[:limit] + [f"\x1b[2m… ({len(lines) - limit} more lines)\x1b[0m"]
                per_line = step.get("line_delay", 0.03)
                for ln in lines:
                    self.tw(ln + "\r\n")
                    self.sleep(per_line)
            self.tw(self.prompt)
        elif self.common_step(kind, arg):
            pass
        elif kind == "clear":
            self.tw("\x1b[2J\x1b[H" + self.prompt)
        elif kind == "comment":
            self.tw(f"\x1b[2;3m# {arg}\x1b[0m\r\n" + self.prompt)
        else:
            raise ValueError(f"unknown terminal step: {kind}")
        self.sleep(float(step.get("pause", 0.8)))

    def title_card(self, scene):
        self.page.set_content(TITLE_HTML.format(
            title=html.escape(scene.get("title", "")), subtitle=html.escape(scene.get("subtitle", "")),
            bg=scene.get("background", "linear-gradient(135deg,#141824,#26324a)")))
        self.page.add_script_tag(content=CURSOR_JS)
        self.sleep(float(scene.get("duration", 2.5)))


def build_music(path_or_auto, duration, workdir):
    if path_or_auto == "auto":
        out = Path(workdir) / "music.wav"
        subprocess.run([sys.executable, str(HERE / "make_music.py"), "-d", str(duration + 1), "-o", str(out)],
                       check=True)
        return str(out)
    return path_or_auto


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario")
    ap.add_argument("-o", "--output", default="demo.mp4")
    ap.add_argument("--music", default="auto", help="path to an audio file, or 'auto' to generate a soft pad")
    ap.add_argument("--no-music", action="store_true")
    ap.add_argument("--volume", type=float, default=0.35)
    ap.add_argument("--speed", type=float, default=1.0, help=">1 makes waits/typing faster")
    ap.add_argument("--gif", action="store_true", help="also write a GIF next to the MP4")
    args = ap.parse_args()

    sc = yaml.safe_load(Path(args.scenario).read_text())
    w, h = sc.get("viewport", [1280, 720])
    work = tempfile.mkdtemp(prefix="demo_")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": w, "height": h}, record_video_dir=work,
                                  record_video_size={"width": w, "height": h},
                                  ignore_https_errors=True, **sc.get("context", {}))
        ctx.add_init_script(CURSOR_JS)
        page = ctx.new_page()
        rec = Recorder(page, args.speed)
        page.set_content("<body style='margin:0;background:#141824'></body>")
        if sc.get("title"):
            rec.title_card({"title": sc["title"], "subtitle": sc.get("subtitle", ""),
                            "duration": sc.get("title_duration", 2.5)})
        for i, scene in enumerate(sc.get("scenes", [])):
            kind = scene.get("type", "browser")
            print(f"scene {i + 1}: {kind} {scene.get('url', scene.get('title', ''))}", flush=True)
            if kind == "title":
                rec.title_card(scene)
                continue
            if kind == "terminal":
                rec.open_terminal(scene)
                rec.sleep(0.6)
                for st in scene.get("steps", []):
                    rec.terminal_step(st)
            else:
                rec.wait_until = scene.get("wait_until", "networkidle")
                if scene.get("url"):
                    # env expansion only here and in `run:`, so a secret never lands in typed text
                    page.goto(os.path.expandvars(scene["url"]), wait_until=rec.wait_until)
                    page.mouse.move(w / 2, h / 2)
                    rec.sleep(0.8)
                for st in scene.get("steps", []):
                    rec.browser_step(st)
            rec.caption("")
            rec.sleep(float(scene.get("hold", 1.0)))
        if sc.get("outro"):
            rec.title_card({"title": sc["outro"], "subtitle": sc.get("outro_subtitle", ""), "duration": 2.5})
        video_path = page.video.path()
        ctx.close()
        browser.close()

    raw = Path(work) / "raw.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video_path,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-r", "30", str(raw)], check=True)
    dur = probe_duration(str(raw))
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.no_music:
        shutil.copy(raw, out)
    else:
        music = build_music(args.music, dur, work)
        fade = min(2.0, dur / 4)
        af = (f"volume={args.volume},afade=t=in:st=0:d=1,afade=t=out:st={max(dur - fade, 0):.2f}:d={fade:.2f}")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-stream_loop", "-1", "-i", music,
                        "-filter:a", af, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                        "-b:a", "160k", "-t", f"{dur:.2f}", "-movflags", "+faststart", str(out)], check=True)
    if args.gif:
        gif = out.with_suffix(".gif")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-vf",
                        "fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse",
                        str(gif)], check=True)
        print(f"gif: {gif}")
    shutil.rmtree(work, ignore_errors=True)
    print(f"done: {out} ({dur:.1f}s)")


if __name__ == "__main__":
    main()
