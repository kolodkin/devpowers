"""Write one self-contained HTML page of a branch's Markdown changes: a file
list, then each file's diff with line numbers and a Viewed checkbox (kept in
the viewer's localStorage per PR, and cleared for a file whose diff changes).
Published as a claude.ai artifact declaring `comments: {composer_only: true}`,
each line gets a + button that opens the shell's comment composer on it; a
line's id (`<file>-n<new line>`, `<file>-o<old line>` when removed) names it.

    python3 md_diff.py --pr 177 --pr-title "..." \\
        --pr-url https://github.com/OWNER/REPO/pull/177 --out .md-diff/index.html

The same branch, base and arguments always give the same bytes."""

from __future__ import annotations

import argparse
import hashlib
import html
import re
import subprocess
from pathlib import Path

STYLE = """
/* VOICE: a careful reviewer's printout, plain and exact.
   IDEA: a Swiss timetable of changes, files as stops, lines as departures.
   PICTURE: the diff tables themselves, large and readable.
   COLOUR and TYPE: white and black, signal red for removals, one green for additions; Archivo + JetBrains Mono.
   LAYOUT: strict left edge, thick top rule, file list then one section per file. */
:root{color-scheme:light dark;--bg:light-dark(#fff,#0e0e0e);--ink:light-dark(#111,#eee);--mute:light-dark(#666,#9a9a9a);--rule:light-dark(#111,#eee);--line:light-dark(#e6e6e6,#262626);--red:#e4002b;--addbg:light-dark(#e9f7ee,#0f2a19);--delbg:light-dark(#fde8ec,#33121a);--hbg:light-dark(#f3f3f3,#1a1a1a);--grn:light-dark(#0a7a3c,#4fd18b);--selbg:light-dark(rgb(255 196 0/.35),rgb(255 196 0/.22));--selbar:light-dark(#d29b00,#f5c542)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Archivo,system-ui,sans-serif;overflow-x:clip}
html{scroll-padding-top:16px}
.band{padding:clamp(28px,4vw,64px) max(5vw,16px);max-width:1240px;margin:0 auto}
header{border-top:8px solid var(--rule)}
h1{font-size:clamp(32px,5vw,52px);line-height:1.05;font-weight:800;font-stretch:112%;margin:0 0 12px;text-wrap:balance}
.lede{margin:0;color:var(--mute);max-width:70ch}
.lede a{color:var(--ink)}
.tot{font-size:clamp(28px,4vw,40px);font-weight:800;font-stretch:112%;margin:20px 0 0;display:flex;gap:24px}
.pa{color:var(--grn);font-weight:700}.pd{color:var(--red);font-weight:700}
#files ol{list-style:none;padding:0;margin:16px 0 0;border-top:2px solid var(--rule)}
#files li{display:flex;justify-content:space-between;gap:16px;padding:10px 0;border-bottom:1px solid var(--line);flex-wrap:wrap}
#files a{color:var(--ink);font-weight:600;text-decoration:none;overflow-wrap:anywhere}#files a:hover,#files a:focus-visible{text-decoration:underline}
.n{color:var(--mute);font-size:14px;white-space:nowrap}
h2{font-size:20px;font-weight:800;margin:0 0 12px;padding-top:12px;border-top:4px solid var(--rule);display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;overflow-wrap:anywhere}
section{margin-top:48px}
.scroll{overflow-x:auto;border:1px solid var(--line)}
table.diff{border-collapse:collapse;width:100%;font:13px/1.5 "JetBrains Mono",ui-monospace,monospace;font-variant-ligatures:none}
.diff td{padding:0 10px;vertical-align:top;white-space:pre-wrap;overflow-wrap:anywhere}
.diff td:nth-child(-n+2){width:1%;text-align:right;color:var(--mute);white-space:nowrap;user-select:none;padding:0 6px}
.diff tr.a td:last-child{background-color:var(--addbg)}.diff tr.d td:last-child{background-color:var(--delbg)}
.diff tr.a td:nth-child(2){color:var(--grn)}.diff tr.d td:first-child{color:var(--red)}
.diff tr.h td{background:var(--hbg);color:var(--mute);padding:4px 10px}
.top{display:inline-block;margin-top:10px;color:var(--mute);font-size:14px;padding:12px 0}
@media(max-width:600px){.diff td{padding:0 6px}}
.hr{display:flex;gap:16px;align-items:center;flex-wrap:wrap}
.vw{display:inline-flex;align-items:center;gap:8px;font-size:14px;font-weight:600;cursor:pointer;min-height:44px;padding:0 12px;border:1px solid var(--line)}
.vw input{width:18px;height:18px;accent-color:var(--grn);margin:0}
.vw:has(input:checked){border-color:var(--grn);color:var(--grn)}
section.done .scroll,section.done .top{display:none}
section.done h2{color:var(--mute)}
li.done a{color:var(--mute)!important;text-decoration:line-through}
li.done::before{content:"✓";color:var(--grn);font-weight:800;margin-right:8px}
#files li{align-items:baseline}#files li a{flex:1}
.prog{margin:8px 0 0;color:var(--mute);font-size:14px}
.diff td:first-child{position:relative}
.cm{display:none;position:absolute;left:3px;top:50%;width:22px;height:22px;margin-top:-11px;padding:0;border:0;border-radius:50%;background:var(--ink);color:var(--bg);cursor:pointer;opacity:0;transform:scale(.6);transition:opacity .12s,transform .12s;box-shadow:0 1px 4px rgb(0 0 0/.35)}
.cm svg{display:block;width:12px;height:12px;margin:auto}
.can-comment .cm{display:block}.can-comment tr[data-comment-target] td:nth-child(-n+2){cursor:pointer}
.diff tr:has(td:nth-child(-n+2):hover) .cm,.cm:focus-visible{opacity:1;transform:scale(1)}
.diff tr.sel td{background-image:linear-gradient(var(--selbg),var(--selbg))}.diff tr.sel td:first-child{box-shadow:inset 3px 0 var(--selbar)}
.prog button{font:inherit;color:var(--ink);background:none;border:1px solid var(--line);padding:4px 10px;margin-left:12px;cursor:pointer;min-height:32px}
"""

SCRIPT = """{
const KEY=__KEY__;
let seen={};try{seen=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
const boxes=[...document.querySelectorAll('.vw input')];
const prog=document.getElementById('prog');
function save(){try{localStorage.setItem(KEY,JSON.stringify(seen))}catch(e){}}
function paint(){
  for(const b of boxes){const f=b.dataset.f,on=seen[f]===b.dataset.h;b.checked=on;
    document.getElementById(f).classList.toggle('done',on);
    document.querySelector('li[data-f="'+f+'"]').classList.toggle('done',on)}
  const n=boxes.filter(b=>b.checked).length;
  prog.textContent=n+' of '+boxes.length+' viewed';
  if(n){const r=document.createElement('button');r.type='button';r.textContent='Clear';r.onclick=()=>{seen={};save();paint()};prog.append(r)}
}
for(const b of boxes)b.addEventListener('change',()=>{
  if(b.checked)seen[b.dataset.f]=b.dataset.h;else delete seen[b.dataset.f];save();paint();
  if(b.checked){const next=document.getElementById(b.dataset.f).nextElementSibling;if(next&&next.tagName==='SECTION')next.scrollIntoView({block:'start'})}
});
paint();
// A click on a line's numbers opens claude.ai's comment composer on that line and
// highlights it while the composer is open (absent outside claude.ai). The page
// anchors comments itself (customAnchors), so nothing else on it opens one.
if(window.claude)claude.use('comments').then(async c=>{if(!c)return;document.body.classList.add('can-comment');
  let sel=null,ca=null,list=[];const pick=r=>{sel?.classList.remove('sel');sel=r;r?.classList.add('sel')};
  const find=a=>{try{return document.querySelector(a)}catch{return null}};
  // pins sit on the line numbers, not over the text
  const pt=el=>{const b=el?.getBoundingClientRect();return b&&b.height?{x:b.left+scrollX+12,y:b.top+scrollY+b.height/2}:null};
  const place=()=>{if(!ca)return;const m={};for(const t of list)m[t.id]=pt(find(t.anchor));ca.placed(m)};
  try{ca=await c.customAnchors({mode(){},threads(l){list=l;place()},composing(o){if(!o)pick(null)},
    reveal(id){find(list.find(t=>t.id===id)?.anchor)?.scrollIntoView({block:'center'})}})}catch{}
  new ResizeObserver(place).observe(document.body);
  const label=r=>r.closest('section').querySelector('h2 span').textContent+', '+r.querySelector('.cm').ariaLabel.replace('Comment on ','');
  const open=async r=>{if(!ca)return c.openComposer({element:r});const [a]=ca.domAnchor(r),o={label:label(r)};
    // compose over an open composer closes it first: call again to place
    const x=await ca.compose(a,pt(r),o);return x.opened?x:ca.compose(a,pt(r),o)};
  document.addEventListener('click',e=>{const r=e.target.closest('td:nth-child(-n+2)')?.closest('tr[data-comment-target]');
    if(!r)return;pick(r);r.querySelector('.cm').blur();open(r).then(o=>{if(!o?.opened)pick(null)},()=>pick(null))})});
}"""

FONTS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@100..125,400..800'
    '&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">'
)


# Doc folders first, in V-model order (devpowers:vmodel), then the rest.
RANK = ("docs/requirements", "docs/user_guide", "docs/architecture", "docs/designs")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def parse(diff: str) -> list[dict]:
    """Per file: path, whether it is new, its hunk lines, and +/- counts."""
    files: list[dict] = []
    cur: dict | None = None
    for line in diff.splitlines():
        if line.startswith("diff --git"):
            cur = {"path": line.split(" b/", 1)[1], "new": False, "lines": [], "add": 0, "del": 0}
            files.append(cur)
        elif cur is None:
            continue
        elif line.startswith("new file"):
            cur["new"] = True
        elif not line.startswith(("index ", "--- ", "+++ ", "old mode", "new mode", "deleted file")):
            cur["lines"].append(line)
            cur["add"] += line.startswith("+")
            cur["del"] += line.startswith("-")
    return sorted(files, key=lambda f: (next((i for i, r in enumerate(RANK) if f["path"].startswith(r)), len(RANK)), f["path"]))


def anchor(path: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-")


def rows(f: dict) -> str:
    out, old, new, a = [], 0, 0, anchor(f["path"])

    def row(cls: str, rid: str, o: object, n: object, text: str, label: str) -> str:
        btn = f'<button class="cm" type="button" aria-label="Comment on {label}"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1v10M1 6h10" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>'
        return f'<tr{cls} id="{a}-{rid}" data-comment-target><td>{o}{btn}</td><td>{n}</td><td data-uncommentable>{text}</td></tr>'

    for line in f["lines"]:
        if line.startswith("@@"):
            m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", line)
            assert m, line
            old, new = int(m[1]), int(m[2])
            out.append(f'<tr class="h" data-uncommentable><td colspan="3">{html.escape(line)}</td></tr>')
        elif line.startswith("\\"):
            continue
        else:
            text = html.escape(line[1:]) or "&nbsp;"
            if line.startswith("+"):
                out.append(row(' class="a"', f"n{new}", "", new, text, f"added line {new}"))
                new += 1
            elif line.startswith("-"):
                out.append(row(' class="d"', f"o{old}", old, "", text, f"removed line {old}"))
                old += 1
            else:
                out.append(row("", f"n{new}", old, new, text, f"line {new}"))
                old, new = old + 1, new + 1
    return "".join(out)


def digest(f: dict) -> str:
    """Changes when the file's diff does: a Viewed tick then no longer holds."""
    return hashlib.sha256("\n".join(f["lines"]).encode()).hexdigest()[:12]


def counts(f: dict, new_label: str) -> str:
    return f'<span class="n">{new_label if f["new"] else ""}<b class="pa">+{f["add"]}</b> <b class="pd">−{f["del"]}</b></span>'


def page(files: list[dict], pr: str, pr_title: str, pr_url: str, key: str, base: str) -> str:
    items = "".join(
        f'<li data-f="{anchor(f["path"])}"><a href="#{anchor(f["path"])}">{html.escape(f["path"])}</a> '
        f"{counts(f, 'new · ')}</li>"
        for f in files
    )
    sections = "".join(
        f'<section id="{anchor(f["path"])}"><h2><span>{html.escape(f["path"])}</span><span class="hr">'
        f"{counts(f, 'new file · ')}"
        f'<label class="vw"><input type="checkbox" data-f="{anchor(f["path"])}" data-h="{digest(f)}"> Viewed</label>'
        "</span></h2>"
        f'<div class="scroll"><table class="diff">{rows(f)}</table></div>'
        f'<a class="top" href="#files">Back to the file list</a></section>'
        for f in files
    )
    added, removed = sum(f["add"] for f in files), sum(f["del"] for f in files)
    script = SCRIPT.replace("__KEY__", repr(key))
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PR {pr} docs diff</title>
{FONTS}
<style>{STYLE}</style></head><body>
<header class="band"><h1>Docs changed in PR {pr}</h1>
<p class="lede">Only the Markdown files of <a href="{html.escape(pr_url)}">{html.escape(pr_title)}</a>, against {html.escape(base)}. Doc folders first (requirements, user guide, architecture, designs), then the rest.</p>
<p class="tot"><span>{len(files)} files</span><span class="pa">+{added}</span><span class="pd">−{removed}</span></p>
<p class="prog" id="prog" aria-live="polite"></p></header>
<main class="band" style="padding-top:0"><nav id="files" aria-label="Files"><ol>{items}</ol></nav>{sections}</main>
<script>{script}</script></body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser(description="Write an HTML page of a branch's Markdown changes.")
    ap.add_argument("--pr", required=True, help="PR number, for the title and the Viewed key")
    ap.add_argument("--pr-title", required=True)
    ap.add_argument("--pr-url", required=True)
    ap.add_argument("--base", default="origin/main", help="compared as BASE...HEAD")
    ap.add_argument("--out", default=".md-diff/index.html")
    a = ap.parse_args()
    files = parse(git("diff", f"{a.base}...HEAD", "--", "*.md"))
    key = f"pr{a.pr}-md-viewed"
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page(files, a.pr, a.pr_title, a.pr_url, key, a.base), encoding="utf-8")
    print(f"{out}: {len(files)} files")


if __name__ == "__main__":
    main()
