"""Write one self-contained HTML page of a branch's Markdown changes: a file
list, then each file's diff with line numbers and a Viewed checkbox (kept in
the viewer's localStorage per PR, and cleared for a file whose diff changes).
Published as a claude.ai artifact declaring `comments: {composer_only: true}`,
each line gets a + button that opens the shell's comment composer on it; a
line's id (`<file>-n<new line>`, `<file>-o<old line>` when removed) names it.

    python3 md_diff.py --pr 177 --pr-title "..." \\
        --pr-url https://github.com/OWNER/REPO/pull/177 --out .md-diff/index.html

The page shell, CSS and JS live in `template.html` beside this file, as
`string.Template` placeholders (`$pr`, `$items`, `$sections`, ...).

The same branch, base and arguments always give the same bytes."""

from __future__ import annotations

import argparse
import hashlib
import html
import re
import string
import subprocess
from pathlib import Path

TEMPLATE = Path(__file__).with_name("template.html")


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
    return string.Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        pr=html.escape(pr), pr_title=html.escape(pr_title), pr_url=html.escape(pr_url), base=html.escape(base),
        count=len(files), added=added, removed=removed, items=items, sections=sections, key=repr(key),
    )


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
