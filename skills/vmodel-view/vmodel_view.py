"""Write one HTML page listing every requirement marker at HEAD by layer, linked to its doc and tests.

See SKILL.md beside this file — "How the page behaves".

    python3 vmodel_view.py --repo-url https://github.com/OWNER/REPO --out .vmodel-view/index.html

Fills `template.html` via `string.Template`; markers are parsed by the vmodel-diff skill.
"""

from __future__ import annotations

import argparse
import html
import string
import subprocess
import sys
from itertools import groupby
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vmodel-diff"))
from vmodel_diff import RANK, TEST_PATH, git, marks  # noqa: E402

TEMPLATE = Path(__file__).with_name("template.html")
LAYERS = [r.removeprefix("docs/") for r in RANK]

Span = tuple[str, int, int]  # path, first line, last line


def spans(path: str, text: str, docs_root: str) -> list[tuple[str, Span]]:
    r"""Each ID in a file with the lines to highlight, blank lines at the end left out.

    >>> spans("docs/r/a.md", "<!-- req: x -->\nX.\n\n<!-- req: y -->\nY.\n", "docs")
    [('r/a/x', ('docs/r/a.md', 1, 2)), ('r/a/y', ('docs/r/a.md', 4, 5))]
    >>> spans("tests/a.py", "# req: r/a/x, r/a/y\ndef test(): ...\n# req: r/a/x", "docs")
    [('r/a/x', ('tests/a.py', 1, 1)), ('r/a/y', ('tests/a.py', 1, 1)), ('r/a/x', ('tests/a.py', 3, 3))]

    An ID always has a slash, which tells it from a typed parameter; a page outside the docs root has no ID:

    >>> spans("src/app.ts", "(req: Request) => 1", "docs") + spans("README.md", "<!-- req: x -->", "docs")
    []
    """
    if path.endswith(".md") and not path.startswith(docs_root + "/"):
        return []
    lines = text.splitlines()
    out: list[tuple[str, Span]] = []
    for n, ids in marks(path, text, docs_root).items():
        for i in ids:
            if "/" not in i or not lines[n - 1].strip():
                continue
            # only a doc's block runs over lines
            if path.endswith(".md") and out and out[-1][0] == i:
                out[-1] = (i, (path, out[-1][1][1], n))
            else:
                out.append((i, (path, n, n)))
    return out


def link(blob: str, span: Span, label: str) -> str:
    """A GitHub link that highlights the span; `plain=1` shows a doc's source instead of the rendered page.

    >>> link("https://github.com/o/r/blob/abc/", ("docs/a b.md", 3, 5), "doc ")
    '<a href="https://github.com/o/r/blob/abc/docs/a%20b.md?plain=1#L3-L5" target="_blank" rel="noopener">doc L3-5</a>'
    """
    path, a, b = span
    plain = "?plain=1" if path.endswith(".md") else ""
    to, short = (f"-L{b}", f"-{b}") if b > a else ("", "")
    return (
        f'<a href="{html.escape(blob + quote(path))}{plain}#L{a}{to}" target="_blank" rel="noopener">'
        f"{html.escape(label)}L{a}{short}</a>"
    )


def page(found: list[tuple[str, Span]], repo_url: str, ref: str, sha: str) -> str:
    blob = f"{repo_url.rstrip('/')}/blob/{sha}/"
    docs: dict[str, list[Span]] = {}
    tests: dict[str, list[Span]] = {}
    for i, s in found:
        (docs if s[0].endswith(".md") else tests).setdefault(i, []).append(s)
    proved = {i for i, ss in tests.items() if any(TEST_PATH.search(s[0]) for s in ss)}

    def row(i: str) -> str:
        doc = " ".join(link(blob, s, "doc ") for s in docs.get(i, [])) or "<em>no doc</em>"
        # one line per file: its path on the first link, then the other lines
        named = [
            "<div>" + ", ".join(link(blob, s, "" if n else f"{path} ") for n, s in enumerate(ss)) + "</div>"
            for path, ss in groupby(tests.get(i, []), key=lambda s: s[0])
        ]
        if i not in proved:  # a marker outside the tests is support, not proof (devpowers:vmodel)
            named.append("<em>no test</em>")
        return f"<li><code>{html.escape(i)}</code><span>{doc}</span><span>{' '.join(named)}</span></li>"

    def section(title: str, ids: list[str]) -> str:
        return f'<section><h2>{html.escape(title)} <small>{len(ids)}</small></h2><ul>{"".join(map(row, ids))}</ul></section>'

    layers: dict[str, list[str]] = {}
    for i in sorted(docs):
        layers.setdefault(i.split("/")[0], []).append(i)
    order = sorted(layers, key=lambda x: (LAYERS.index(x) if x in LAYERS else len(LAYERS), x))
    body = "".join(section(x.replace("_", " ").capitalize(), layers[x]) for x in order)
    if orphans := sorted(tests.keys() - docs.keys()):
        body += section("Named by a test, missing from the docs", orphans)
    return string.Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        repo=html.escape(repo_url.rstrip("/").rsplit("/", 1)[-1]), ref=html.escape(ref), sha=sha[:7],
        commit_url=html.escape(f"{repo_url.rstrip('/')}/commit/{sha}"),
        total=len(docs), untested=len(docs.keys() - proved),
        body=body or "<p>No requirement markers found.</p>",
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Write an HTML page of every requirement marker, by layer.")
    ap.add_argument("--repo-url", required=True, help="https://github.com/OWNER/REPO")
    ap.add_argument("--docs-root", default="docs", help="a requirement ID is the page's path under it")
    ap.add_argument("--out", default=".vmodel-view/index.html")
    a = ap.parse_args()
    sha = git("rev-parse", "HEAD").strip()
    if not git("branch", "-r", "--contains", sha).strip():
        print(f"warning: {sha[:7]} is on no remote branch, so its links will 404 until it is pushed", file=sys.stderr)
    grep = subprocess.run(["git", "grep", "-zlI", "--full-name", "req:", sha, "--", ":/"], capture_output=True, text=True)
    if grep.returncode > 1:  # 1 is "no match"
        sys.exit(grep.stderr)
    found = []
    for obj in grep.stdout.split("\0")[:-1]:
        text = subprocess.run(["git", "show", obj], check=True, capture_output=True).stdout.decode("utf-8", "replace")
        found += spans(obj.split(":", 1)[1], text, a.docs_root.strip("/"))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page(found, a.repo_url, git("branch", "--show-current").strip() or sha[:7], sha), encoding="utf-8")
    print(f"{out}: {len({i for i, _ in found})} requirements")


if __name__ == "__main__":
    main()
