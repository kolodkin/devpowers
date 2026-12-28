"""Write one self-contained HTML page of a branch's doc and test changes, in three views.

Req diff opens with the vmodel-view skill's tree of statements, so keep the two folders side by side.

See SKILL.md beside this file — "How the page behaves".

    python3 vmodel_diff.py --pr 177 --pr-title "..." \\
        --pr-url https://github.com/OWNER/REPO/pull/177 --out .vmodel-diff/index.html

Fills `template.html` (page shell, CSS, JS) via `string.Template`.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import re
import string
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

TEMPLATE = Path(__file__).with_name("template.html")


GUIDES = {"requirements", "user_guide"}  # a folder of requirements pages, such as a published user guide
LAYERS = GUIDES | {"specs", "architecture", "designs"}  # folders named after a layer, not a topic


# a doc's statement holds a hidden `<!-- req: tag 1, tag 2: short description -->`, the description optional
TAG = r"[a-z0-9]+(?:[ -][a-z0-9]+)*"
TAGS = rf"{TAG}(?:, {TAG})+"
MARKER = re.compile(r"<!--\s*req:(.*?)-->", re.S)
STATED = re.compile(rf"({TAGS})(?:: (.*))?")  # what a marker holds, its line breaks and spaces made one space
BULLET = re.compile(r"\s*(?:[-*+]|\d+[.)])\s")
TEST_MARK = re.compile(r"\s*(?:#|//|--|/?\*+)\s*req:")  # a test's marker, well formed or not
TAG_MARK = re.compile(TEST_MARK.pattern + rf"\s*({TAGS})\s*(?:\*/)?$")  # one that names a statement's tags as written
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|e2e|specs?)/|(^|/)test_|[._-](test|spec)\.")


def statement_id(tags: str) -> str:
    """A statement's ID in these scripts: one word, with a slash.

    >>> statement_id("run, next tick")
    'run/next-tick'
    """
    return tags.replace(", ", "/").replace(" ", "-")


def named_id(line: str) -> str | None:
    """The ID a test's comment line names: one statement, by its tags as the doc writes them.

    >>> named_id("# req: run, next tick"), named_id("(req: Request) => 1"), named_id("x = 1")
    ('run/next-tick', None, None)
    """
    return statement_id(m[1]) if (m := TAG_MARK.match(line)) else None


def stated(marker: re.Match[str]) -> re.Match[str] | None:
    """The `STATED` match of what a `MARKER` holds; None when it is malformed."""
    return STATED.fullmatch(" ".join(marker[1].split()))


def is_doc(path: str, docs_root: str) -> bool:
    return path.endswith(".md") and path.startswith(docs_root + "/")


def indent(line: str) -> int:
    return len(line) - len(line.lstrip())


FENCE = re.compile(r"\s*(`{3,}|~{3,})(.*)")
# a comment, or inline code within one block; whichever starts first wins, as in Markdown
CODE = re.compile(r"<!--.*?-->|(?<!`)(`+)(?!`)(?:(?!\n\s*(?:\n|[-*+]\s|\d+[.)]\s|\||#)).)+?(?<!`)\1(?!`)", re.S)


def prose(text: str) -> str:
    r"""A doc with its code, blocks and inline, blanked out: an example in code is no marker or heading.

    >>> prose("a `# b` c\n~~~~\n~~~\n# d\n~~~~\ne").split("\n")
    ['a       c', '    ', '   ', '   ', '    ', 'e']
    """
    out, fence = [], ""
    for line in text.splitlines():
        m = FENCE.match(line)
        if fence:
            closes = m and m[1].startswith(fence) and not m[2].strip()
            out.append(" " * len(line))
            fence = "" if closes else fence
        elif m and not (m[1][0] == "`" and "`" in m[2]):
            fence = m[1]
            out.append(" " * len(line))
        else:
            out.append(line)
    return CODE.sub(lambda m: re.sub(r"[^\n]", " ", m[0]) if m[1] else m[0], "\n".join(out))


def statements(path: str, text: str, docs_root: str) -> Iterator[tuple[int, int, re.Match[str]]]:
    r"""(first line, last line, `STATED` match) of each tagged statement of a doc.

    A statement is the bullet, paragraph or table row its marker sits in, anywhere, or the one right below a marker on
    a line of its own; an example in code is none:

    >>> at = lambda doc: [(first, last, m[1], m[2]) for first, last, m in statements("docs/r/x.md", doc, "docs")]
    >>> at("Intro.\n\n- A file <!-- req: a, b: csv\n  download -->\n  downloads.\n- Plain.\n\n| CPU | 10 s <!-- req: a, c --> |\n```\n<!-- req: a, d -->\n```")
    [(3, 5, 'a, b', 'csv download'), (8, 8, 'a, c', None)]
    >>> at("<!-- req: a, b -->\nOne. <!-- req: a, c -->\n\nOther.")
    [(1, 2, 'a, b', None), (1, 2, 'a, c', None)]
    >>> at("- A.\n<!-- req: a, b -->\n- B.\n- C\n  <!-- req: a, c -->\n- D.")
    [(3, 3, 'a, b', None), (4, 5, 'a, c', None)]
    >>> at("- A.\n  <!-- req: a, b -->\n  - Sub.\n- C.")
    [(3, 3, 'a, b', None)]
    >>> at("Write `x <!-- req: a, b -->` after `it`. <!-- req: a, c -->")
    [(1, 1, 'a, c', None)]
    """
    if not is_doc(path, docs_root):
        return
    clean = prose(text)
    lines = clean.split("\n")
    bare = MARKER.sub(lambda m: re.sub(r"[^\n]", "", m[0]), clean).split("\n")  # the lines without their markers

    def words(i: int) -> bool:  # line i (from 0) is no blank line, heading or table row
        return i < len(lines) and lines[i].strip()[:1] not in ("", "#", "|")

    def more(i: int) -> bool:  # line i carries on the block of the line above it
        return words(i) and not BULLET.match(lines[i])

    for marker in MARKER.finditer(clean):
        if not (m := stated(marker)):
            continue  # `malformed` reports it
        first = clean.count("\n", 0, marker.start()) + 1
        last = clean.count("\n", 0, marker.end()) + 1
        if not "".join(bare[first - 1 : last]).strip():  # alone on its line: with the bullet or row below, if that is as deep
            below = last
            while below < len(lines) and lines[below].strip() and not bare[below].strip():
                below += 1
            if below < len(lines) and indent(lines[below]) == indent(lines[first - 1]) and (BULLET.match(lines[below]) or lines[below].lstrip().startswith("|")):
                first = last = below + 1
        if not lines[first - 1].lstrip().startswith("|"):  # a table row is one line
            while first > 1 and more(first - 1) and words(first - 2):
                first -= 1
            while more(last):
                last += 1
        yield first, last, m


def malformed(path: str, text: str, docs_root: str) -> list[int]:
    r"""Lines of a doc or test whose `req:` marker names no statement, so nothing would report what it meant.

    >>> malformed("docs/a.md", "A. <!-- req: a, b -->\n\nB. <!-- req: csv -->\n\n`<!-- req: c -->`", "docs"), malformed("tests/test_a.py", "# req: a, b\n# req: a/b\nreq: x", "docs")
    ([3], [2])
    """
    if path.endswith(".md"):
        clean = prose(text) if is_doc(path, docs_root) else ""
        return [clean.count("\n", 0, m.start()) + 1 for m in MARKER.finditer(clean) if not stated(m)]
    if not TEST_PATH.search(path):
        return []
    return [n for n, line in enumerate(text.splitlines(), 1) if TEST_MARK.match(line) and not TAG_MARK.match(line)]


def warn_malformed(path: str, text: str, docs_root: str) -> None:
    if bad := malformed(path, text, docs_root):
        print(f"warning: {path}:{bad[0]}: req: marker ignored, its tags are not two or more in lowercase; {len(bad)} in this file", file=sys.stderr)


def place(path: str, lines: list[str], n: int, docs_root: str) -> tuple[str, str]:
    r"""(layer, topic) of the statement on line `n` of a doc, given as `prose` lines (devpowers:vmodel, "Docs layout").

    Spec is a page not named after its folder, or the lines under a Spec heading:

    >>> one = ["# Export", "A.", "## Spec", "B.", "# Other", "C."]
    >>> [place("docs/export.md", one, n, "docs") for n in (2, 4, 6)]
    [('requirements', 'export'), ('spec', 'export'), ('requirements', 'export')]
    >>> [place(p, [""], 1, "docs") for p in ("docs/hooks/hooks.md", "docs/hooks/schedule.md")]
    [('requirements', 'hooks'), ('spec', 'hooks')]
    >>> [place(p, [""], 1, "docs") for p in ("docs/user_guide/hooks.md", "docs/specs/hooks.md")]
    [('requirements', 'hooks'), ('spec', 'hooks')]

    A folder named after a layer decides for every page below it:

    >>> [place(p, [""], 1, "docs") for p in ("docs/user_guide/object/views.md", "docs/architecture/object/object.md")]
    [('requirements', 'object'), ('spec', 'object')]
    """
    *folders, page = path.removeprefix(docs_root + "/").removesuffix(".md").split("/")
    folder = folders[-1] if folders else ""
    topic = folder if folder and folder not in LAYERS else page
    under = 0  # the level of the Spec heading the line sits under
    for line in lines[: n - 1]:
        if m := re.match(r"(#+)\s+(.*)", line):
            under = len(m[1]) if m[2].strip().lower() == "spec" else under * (len(m[1]) > under)
    root = folders[0] if folders else ""
    by_folder = root not in GUIDES if root in LAYERS else folder and page != folder
    return ("spec" if under or by_folder else "requirements"), topic


def order(path: str, docs_root: str) -> tuple:
    """Sort key: the docs first, by topic, a topic's requirements before its spec; then the rest by path.

    >>> sorted(["tests/a.py", "docs/hooks/schedule.md", "docs/hooks/hooks.md", "docs/export.md"], key=lambda p: order(p, "docs"))
    ['docs/export.md', 'docs/hooks/hooks.md', 'docs/hooks/schedule.md', 'tests/a.py']
    """
    if not is_doc(path, docs_root):
        return (1, "", False, path)
    layer, topic = place(path, [], 1, docs_root)
    # shortcut: a folder inside a topic's folder sorts as its own topic, sort by folder path if that scatters a diff
    return (0, topic, layer == "spec", path)


def marks(path: str, text: str, docs_root: str) -> dict[int, list[str]]:
    r"""Line number -> requirement IDs to highlight there (devpowers:vmodel).

    A doc's statement is the block its marker sits in.
    A test file highlights only the marker line, since a test's end is per-language.

    >>> marks("docs/requirements/export.md", "- A CSV\n  downloads. <!-- req: export, csv: csv download -->\n- A note.", "docs")
    {1: ['export/csv'], 2: ['export/csv']}
    >>> marks("tests/test_x.py", "import x\n# req: export, csv\ndef test(): ...", "docs")
    {2: ['export/csv']}
    """
    out: dict[int, list[str]] = {}
    for a, b, m in statements(path, text, docs_root):
        for n in range(a, b + 1):
            out.setdefault(n, []).append(statement_id(m[1]))
    if not path.endswith(".md"):
        out |= {n: [i] for n, line in enumerate(text.splitlines(), 1) if (i := named_id(line))}
    return out


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def colors(path: str, text: str) -> list[str]:
    """Each line of `text` as syntax-coloured HTML; empty without Pygments or a lexer for `path`.

    >>> colors("notes.unknown-ext", "x")
    []
    """
    try:
        from pygments import highlight
        from pygments.formatters import HtmlFormatter
        from pygments.lexers import get_lexer_for_filename

        lexer = get_lexer_for_filename(path, stripnl=False)  # stripnl would shift the line numbers
    except (ImportError, ValueError):
        return []
    # the prefix keeps Pygments' short classes (n, a, d, h) off the page's own
    return highlight(text, lexer, HtmlFormatter(nowrap=True, classprefix="t-")).split("\n")


HEADERS = (
    "index ", "--- ", "+++ ", "old mode", "new mode", "deleted file",
    "similarity index", "dissimilarity index", "rename from", "rename to", "copy from", "copy to",
)


def parse(diff: str) -> list[dict]:
    r"""Per file: path, whether it is new, its hunk lines, and +/- counts.

    A rename's header lines are not hunk lines:

    >>> f = parse("diff --git a/docs/a.md b/docs/sub/a.md\nsimilarity index 58%\nrename from docs/a.md\n"
    ...     "rename to docs/sub/a.md\nindex 1111111..2222222 100644\n--- a/docs/a.md\n+++ b/docs/sub/a.md\n"
    ...     "@@ -1 +1 @@\n-old\n+new\n")[0]
    >>> f["lines"][0]
    '@@ -1 +1 @@'
    >>> "rename from" in rows(f)
    False
    """
    files: list[dict] = []
    cur: dict | None = None
    for line in diff.splitlines():
        if line.startswith("diff --git"):
            cur = {"path": line.split(" b/", 1)[1], "new": False, "lines": [], "add": 0, "del": 0, "marks": {}, "was": {}, "rows": set(), "hit": set(), "hl": [], "old": []}
            files.append(cur)
        elif cur is None:
            continue
        elif line.startswith("new file"):
            cur["new"] = True
        elif not line.startswith(HEADERS):
            cur["lines"].append(line)
            cur["add"] += line.startswith("+")
            cur["del"] += line.startswith("-")
    return files


def anchor(path: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-")


def rows(f: dict) -> str:
    r"""The file's diff as table rows, each naming the statements its line belongs to.

    A removed line names the base's statement, not the one now in its place:

    >>> f = parse("diff --git a/d.md b/d.md\n@@ -1,2 +1 @@\n-gone\n kept\n")[0]
    >>> f["was"], f["marks"] = {1: ["a/gone"]}, {1: ["a/kept"]}
    >>> re.findall(r'data-req="([^"]+)"', rows(f))
    ['a/gone', 'a/kept']

    A changed line affects its statement; in a test file, that of the marker above it:

    >>> f["hit"]
    {'a/gone'}
    >>> t = parse("diff --git a/tests/t.py b/tests/t.py\n@@ -1,3 +1,3 @@\n # req: a, b\n def test():\n-    x\n+    y\n")[0]
    >>> t["marks"] = t["was"] = {1: ["a/b"]}
    >>> rows(t).count('data-req="a/b"'), t["hit"]
    (3, {'a/b'})
    """
    out, old, new, a, md = [], 0, 0, anchor(f["path"]), f["path"].endswith(".md")

    def row(cls: str, rid: str, o: object, n: object, text: str, label: str) -> str:
        btn = f'<button class="cm" type="button" aria-label="Comment on {label}"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1v10M1 6h10" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>'
        # a removed line names the statement it was part of in the base, not the one now in its place
        at, line = (f["marks"], n) if n else (f["was"], o)
        ids = at.get(line, [])
        if cls and not md and not ids:
            # shortcut: a test's end is per-language, so a changed line after the last test still counts for it
            ids = next((at[k] for k in sorted(at, reverse=True) if k < line), [])
        if cls:
            f["hit"].update(ids)  # the statements this diff affects
        if n:
            f["rows"].add(n)  # the new lines the page has a row for
        req = f' data-req="{" ".join(ids)}"' if ids else ""
        return f'<tr{cls} id="{a}-{rid}"{req} data-comment-target><td>{o}{btn}</td><td>{n}</td><td data-uncommentable>{text}</td></tr>'

    for line in f["lines"]:
        if line.startswith("@@"):
            m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", line)
            assert m, line
            old, new = int(m[1]), int(m[2])
            out.append(f'<tr class="h" data-uncommentable><td colspan="3">{html.escape(line)}</td></tr>')
        elif line.startswith("\\"):
            continue
        else:
            hl, n = (f["old"], old) if line.startswith("-") else (f["hl"], new)
            text = (hl[n - 1] if 0 < n <= len(hl) else html.escape(line[1:])) or "&nbsp;"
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


# the page's own settings, for the bar's menu
SETTINGS = (
    '<select id="view" aria-label="View"><option value="req">Req diff: by requirement</option><option value="md">MD diff: every Markdown file</option><option value="non">Non-req diff: docs and tests that name none</option></select><select id="part" aria-label="Files of a requirement"><option value="md">MD only</option><option value="both">MD + tests</option><option value="test">Tests only</option></select>'
    '<label class="tg"><input type="checkbox" id="wrap" checked> Wrap lines</label>'
)


def view_module():
    """The vmodel-view skill's script, loaded on first use: it imports this one."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vmodel-view"))
    import vmodel_view

    return vmodel_view


def page(files: list[dict], label: str, title: str, url: str, key: str, base: str, ref: str, sha: str, docs_root: str, listings: list[Path]) -> str:
    repo = re.split("/(?:pull|compare)/", url)[0]
    blob = f"{repo}/blob/{ref}/"
    body = {f["path"]: rows(f) for f in files}  # fills f["rows"]
    vv = view_module()
    # covered or not is the whole repo's answer; the tree shows the statements the diff affects: a changed line of its doc or of a test of it
    v, cases = vv.survey(git("rev-parse", "--show-toplevel").strip(), sha, docs_root, listings)
    changed = {f["path"]: f for f in files}

    def kinds(i: str) -> str:
        hit = lambda path: path in changed and i in changed[path]["hit"]
        return " data-md" * (i in v.stated and hit(v.stated[i].span[0])) + " data-test" * any(hit(s[0]) for s in v.tests.get(i, []))

    def to(span: tuple[str, int, int, str]) -> str:
        """A link to the span's first row in this page's diff, or to GitHub when the diff has none."""
        path, first, last, text = span
        n = next((n for n in range(first, last + 1) if path in changed and n in changed[path]["rows"]), None)
        return f'<a href="#{anchor(path)}-n{n}">{html.escape(text)}</a>' if n else vv.link(f"{repo}/blob/{sha}/", span)

    shown = {i: k for i in v.stated.keys() | v.tests.keys() if (k := kinds(i))}  # the kinds of file the diff changes an ID in
    tree = vv.tree_html(v, cases, to, shown) or "<p>The diff changes no statement.</p>"
    items = "".join(
        f'<li data-f="{anchor(f["path"])}"><a href="#{anchor(f["path"])}">{html.escape(f["path"])}</a> '
        f"{counts(f, 'new · ')}</li>"
        for f in files
    )
    vw = lambda f: f'<label class="vw"><input type="checkbox" data-f="{anchor(f["path"])}" data-h="{digest(f)}"> Viewed</label>'
    sections = "".join(
        f'<section id="{anchor(f["path"])}" data-md="{int(f["path"].endswith(".md"))}" data-reqs="{" ".join(sorted({i for ids in f["marks"].values() for i in ids}))}"'
        f' data-add="{f["add"]}" data-del="{f["del"]}"><h2><span>{html.escape(f["path"])}</span><span class="hr">'
        f"{counts(f, 'new file · ')}"
        f"{vw(f)}</span></h2>"
        f'<div class="scroll"><table class="diff">{body[f["path"]]}</table></div>'
        f'<div class="ft"><span><a class="top" href="#top">Back to the top</a> · '
        f'<a class="top" href="{html.escape(blob + f["path"])}" target="_blank" rel="noopener">github</a></span>{vw(f)}</div></section>'
        for f in files
    )
    return string.Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        vv.shared(), bar=vv.bar(f"V-model diff · {html.escape(label)}", SETTINGS), pr=html.escape(label), pr_title=html.escape(title), pr_url=html.escape(url), base=html.escape(base),
        tree=tree, statements=len(shown.keys() & v.stated.keys()), untested=len(shown.keys() & v.uncovered.keys()),
        items=items, sections=sections, key=repr(key),
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Write an HTML page of a branch's doc and test changes.")
    ap.add_argument("--pr", help="PR number, for the title and the Viewed key; the branch name without one")
    ap.add_argument("--pr-title", help="defaults to the branch name")
    ap.add_argument("--pr-url", required=True, help="the PR, or without one the branch's /compare/ URL")
    ap.add_argument("--base", default="origin/main", help="compared as BASE...HEAD")
    ap.add_argument("--docs-root", type=lambda d: d.strip("/"), default="docs", help="the folder whose docs state the requirements")
    ap.add_argument("--tests", type=Path, action="append", default=[], help="a framework's list of tests, to show parametrized cases; repeatable")
    ap.add_argument("--out", default=".vmodel-diff/index.html")
    a = ap.parse_args()
    files = []
    fork = git("merge-base", a.base, "HEAD").strip()
    for f in sorted(parse(git("diff", f"{a.base}...HEAD")), key=lambda f: order(f["path"], a.docs_root)):
        # shortcut: a deleted file has no HEAD text, so it lands in Non-req; read the base side if that matters
        head = subprocess.run(["git", "show", f"HEAD:{f['path']}"], capture_output=True, text=True).stdout
        f["marks"] = marks(f["path"], head, a.docs_root)
        if f["path"].endswith(".md") or f["marks"] or TEST_PATH.search(f["path"]):
            files.append(f)
            # shortcut: a renamed file has no base text at its new path, so its removed lines stay plain and name no statement
            old = subprocess.run(["git", "show", f"{fork}:{f['path']}"], capture_output=True, text=True).stdout
            f["was"] = marks(f["path"], old, a.docs_root)
            if not f["path"].endswith(".md"):
                f["hl"], f["old"] = colors(f["path"], head), colors(f["path"], old)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # a detached HEAD has no branch: link the commit instead
    sha = git("rev-parse", "HEAD").strip()
    ref = git("branch", "--show-current").strip() or sha
    label, key = (f"PR {a.pr}", f"pr{a.pr}") if a.pr else (ref, ref)
    text = page(files, label, a.pr_title or ref, a.pr_url, f"{key}-md-viewed", a.base, ref, sha, a.docs_root, a.tests)
    out.write_text(text, encoding="utf-8")
    print(f"{out}: {len(files)} files")


if __name__ == "__main__":
    main()
