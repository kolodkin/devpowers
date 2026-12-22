"""Write one HTML page listing every topic (`req:` marker) at HEAD by layer, with its doc and the names of its tests.

See SKILL.md beside this file — "How the page behaves".

    python3 vmodel_view.py --repo-url https://github.com/OWNER/REPO --out .vmodel-view/index.html

Fills `template.html` via `string.Template`; markers are parsed by the vmodel-diff skill.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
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

Span = tuple[str, int, int, str]  # path, first line, last line, link text

MARK = re.compile(r"\breq:\s*[\w-]+/")
COMMENT = re.compile(r"\s*(#|//|\*|/\*|$)")
# a file's opening lines: a marker above them speaks for the tests that follow, not for the first one
HEADER = re.compile(r"""\s*(import\b|from\b|["']{3}|["']use )""")
QUOTED = r"""\(\s*(?P<q>["'`])(?P<name>(?:\\.|(?!(?P=q)).)+)(?P=q)"""
GROUP = re.compile(r"\s*(?:class\s+Test\w*|(?:test\.)?describe[\w.]*" + QUOTED + ")")
# the second form is the `])("name", ...)` that ends a multi-line test.each
TEST = re.compile(r"\s*(?:(?:async )?def test_(?P<py>\w+)|(?:(?:test|it)\b(?!\.(?:step|use|describe))[\w.]*(?:\(.*\))?|[\])}]*\))" + QUOTED + ")")


NAMED = re.compile(r"\.(py|[cm]?[jt]sx?)$")  # the languages TEST reads


def indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def test_name(text: str) -> str | None:
    m = TEST.match(text)
    return m and (m["py"].replace("_", " ") if m["py"] else m["name"])


def named_tests(lines: list[str], mark: int) -> list[tuple[int, str]]:
    r"""(line, name) of the tests a marker on line `mark` speaks for: one test, or all in the group, loop or file below it.

    >>> named_tests(["# req: r/a/x", "@parametrize(", "    'q', [1],", ")", "def test_it_works(q): ...", "def test_b(): ..."], 1)
    [(5, 'it works')]
    >>> named_tests(["// req: r/a/x", "describe('a run', () => {", "  test(", "    'wins', f)", "  it('ends', f)", "})", "test('b', f)"], 1)
    [(3, 'a run: wins'), (5, 'a run: ends')]
    >>> named_tests(["// req: r/a/x", "for (const c of C) {", "  test(`it's ${c}`, f)", "}", "test('b', f)"], 1)
    [(3, "it's ${c}")]
    >>> named_tests(["# req: r/a/x", "import x", "def test_a(): ...", "def test_b(): ...", "# req: r/a/y", "def test_c(): ..."], 1)
    [(3, 'a'), (4, 'b')]
    >>> named_tests(["// req: r/a/x", "func TestOther(t *testing.T) {}"], 1)
    []
    """
    # shortcut: knows pytest and Jest/Vitest/Playwright names, others show the line number; add a pattern when a repo needs it
    start = next((n for n in range(mark, len(lines)) if not COMMENT.match(lines[n])), len(lines))
    # a marker inside a deeper block, such as a string in a test, speaks for nothing outside it
    if start == len(lines) or indent(lines[start]) < indent(lines[mark - 1]) - 1:
        return []
    base, header = indent(lines[start]), HEADER.match(lines[start])
    out: list[tuple[int, str]] = []
    group = ""
    for n in range(start, len(lines)):
        line = lines[n]
        if MARK.search(line):
            break
        if not line.strip():
            continue
        if not header and (indent(line) < base or (out and indent(line) == base)):
            break
        text = "\n".join(lines[n : n + 2])  # the name can sit on the line after `test(`
        if g := GROUP.match(text):
            group = f"{g['name']}: " if g["name"] else ""
        elif name := test_name(text):
            out.append((n + 1, group + name))
            if not header and indent(line) == base:
                break
    return out


def spans(path: str, text: str, docs_root: str) -> list[tuple[str, Span]]:
    r"""Each ID in a file with the lines to highlight: a doc's block without its last blank lines, or a test.

    >>> spans("docs/r/a.md", "<!-- req: x -->\nX.\n\n<!-- req: y -->\nY.\n", "docs")
    [('r/a/x', ('docs/r/a.md', 1, 2, 'doc L1-2')), ('r/a/y', ('docs/r/a.md', 4, 5, 'doc L4-5'))]
    >>> spans("tests/a.py", "# req: r/a/x, r/a/y\ndef test_z(): ...\n# req: r/a/x", "docs")
    [('r/a/x', ('tests/a.py', 1, 2, 'z')), ('r/a/y', ('tests/a.py', 1, 2, 'z')), ('r/a/x', ('tests/a.py', 3, 3, 'L3'))]

    An ID always has a slash, which tells it from a typed parameter; a page outside the docs root has no ID:

    >>> spans("src/app.ts", "(req: Request) => 1", "docs") + spans("README.md", "<!-- req: x -->", "docs")
    []
    """
    md = path.endswith(".md")
    if md and not path.startswith(docs_root + "/"):
        return []
    lines = text.splitlines()
    out: list[tuple[str, Span]] = []
    for n, ids in marks(path, text, docs_root).items():
        ids = [i for i in ids if "/" in i]
        if not ids or not lines[n - 1].strip():
            continue
        if md:
            i = ids[0]
            first = out.pop()[1][1] if out and out[-1][0] == i else n
            out.append((i, (path, first, n, f"doc L{first}-{n}")))
            continue
        tests = named_tests(lines, n)
        # one test: from its marker to its name; several: each on its own line
        found = [(n, tests[0][0], tests[0][1])] if len(tests) == 1 else [(t, t, name) for t, name in tests] or [(n, n, f"L{n}")]
        out += [(i, (path, *f)) for i in ids for f in found]
    return out


def untagged(path: str, text: str, tagged: set[int]) -> list[Span]:
    r"""The file's tests that no marker speaks for; `tagged` holds the lines of those one does.

    >>> untagged("a.test.ts", "test('a', f)\ndescribe('run', () => {\n  it('b', f)\n})\n\ntest('c', f)", {1})
    [('a.test.ts', 3, 3, 'run: b'), ('a.test.ts', 6, 6, 'c')]
    """
    lines = text.splitlines()
    out, group, depth = [], "", 0
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        pair = "\n".join(lines[n - 1 : n + 1])
        if g := GROUP.match(pair):
            group, depth = f"{g['name']}: " if g["name"] else "", indent(line)
        elif n not in tagged and (name := test_name(pair)):
            out.append((path, n, n, (group if indent(line) > depth else "") + name))
    return out


Cases = dict[tuple[str, "int | str"], list[str]]  # (path, line or pytest function) -> cases


def collected(text: str, top: str) -> Cases:
    r"""Each test's cases, from the framework's own discovery; `top` is the repo's absolute path.

    pytest --collect-only -q:

    >>> collected("tests/a.py::T::test_x[a::b-[1]]\ntests/a.py::T::test_x[c]\ntests/a.py::test_y\n\n3 tests collected in 1s", "/r")
    {('tests/a.py', 'test_x'): ['a::b-[1]', 'c'], ('tests/a.py', 'test_y'): []}

    playwright test --list --reporter=json, where a second browser repeats the titles:

    >>> spec = '{"title": "%s", "file": "a.spec.ts", "line": 3}'
    >>> collected('{"config": {"rootDir": "/r/e2e"}, "suites": [{"suites": [{"specs": [%s, %s, %s]}]}]}' % (spec % "x [1]", spec % "x [2]", spec % "x [1]"), "/r")
    {('e2e/a.spec.ts', 3): ['x [1]', 'x [2]']}

    vitest list --json --includeTaskLocation:

    >>> collected('[{"name": "run > x", "file": "/r/web/a.test.ts", "location": {"line": 4}}]', "/r")
    {('web/a.test.ts', 4): ['run > x']}
    """
    # shortcut: same-named pytest tests in two classes of a file share their cases, key by class if that misleads
    out: Cases = {}
    if text.lstrip()[:1] in ("{", "["):
        data = json.loads(text)
        if isinstance(data, list):
            tests = [(t["file"], t["location"]["line"], t["name"]) for t in data]
        else:
            tests, suites = [], list(data["suites"])
            for suite in suites:  # grows while walked: suites nest
                suites += suite.get("suites", [])
                tests += [(os.path.join(data["config"]["rootDir"], t["file"]), t["line"], t["title"]) for t in suite.get("specs", [])]
        for file, line, title in tests:
            titles = out.setdefault((os.path.relpath(file, top), line), [])
            if title not in titles:
                titles.append(title)
        return out
    for line in text.splitlines():
        path, sep, rest = line.partition(".py::")
        if sep:
            name, param, case = rest.partition("[")
            out.setdefault((path + ".py", name.split("::")[-1]), []).extend([case[:-1]] if param else [])
    return out


def link(blob: str, span: Span) -> str:
    """A GitHub link that highlights the span; `plain=1` shows a doc's source instead of the rendered page.

    >>> link("https://github.com/o/r/blob/abc/", ("docs/a b.md", 3, 5, "doc L3-5"))
    '<a href="https://github.com/o/r/blob/abc/docs/a%20b.md?plain=1#L3-L5" target="_blank" rel="noopener">doc L3-5</a>'
    """
    path, a, b, label = span
    plain = "?plain=1" if path.endswith(".md") else ""
    to = f"-L{b}" if b > a else ""
    return f'<a href="{html.escape(blob + quote(path))}{plain}#L{a}{to}" target="_blank" rel="noopener">{html.escape(label)}</a>'


def page(found: list[tuple[str, Span]], loose: list[Span], cases: Cases, repo_url: str, ref: str, sha: str) -> str:
    blob = f"{repo_url.rstrip('/')}/blob/{sha}/"
    docs: dict[str, list[Span]] = {}
    tests: dict[str, list[Span]] = {}
    for i, s in found:
        (docs if s[0].endswith(".md") else tests).setdefault(i, []).append(s)
    proved = {i for i, ss in tests.items() if any(TEST_PATH.search(s[0]) for s in ss)}

    def item(s: Span) -> str:
        ids = cases.get((s[0], "test_" + s[3].replace(" ", "_")), [])
        titles = cases.get((s[0], s[2]), [])
        if titles and not s[3].endswith(titles[0].split(" > ")[-1]):  # else a plain test, listed under its own title
            ids = titles
        fold = f"<details><summary>{len(ids)} case{'s' * (len(ids) > 1)}</summary><ul>{''.join(f'<li>{html.escape(c)}</li>' for c in ids)}</ul></details>"
        return f"<li>{link(blob, s)}{fold if ids else ''}</li>"

    def by_file(ss: list[Span]) -> list[tuple[str, int, str]]:
        """(path, how many, their links as a list) per file."""
        files = [(path, list(g)) for path, g in groupby(ss, key=lambda s: s[0])]
        return [(path, len(g), f"<ul>{''.join(map(item, g))}</ul>") for path, g in files]

    def row(i: str) -> str:
        doc = " ".join(link(blob, s) for s in docs.get(i, [])) or "<em>no doc</em>"
        named = [f"<h3>{html.escape(path)}</h3>{ul}" for path, _, ul in by_file(tests.get(i, []))]
        if i not in proved:  # a marker outside the tests is support, not proof (devpowers:vmodel)
            named.append("<em>no test</em>")
        return f"<article><div><code>{html.escape(i)}</code> {doc}</div><div>{''.join(named)}</div></article>"

    def section(title: str, ids: list[str]) -> str:
        return f'<section><h2>{html.escape(title)} <small>{len(ids)}</small></h2>{"".join(map(row, ids))}</section>'

    layers: dict[str, list[str]] = {}
    for i in sorted(docs):
        layers.setdefault(i.split("/")[0], []).append(i)
    order = sorted(layers, key=lambda x: (LAYERS.index(x) if x in LAYERS else len(LAYERS), x))
    body = "".join(section(x.replace("_", " ").capitalize(), layers[x]) for x in order)
    if orphans := sorted(tests.keys() - docs.keys()):
        body += section("Named by a test, missing from the docs", orphans)
    if loose:
        body += f'<section><h2>Tests with no topic <small>{len(loose)}</small></h2><p>No marker names a topic for these. Unit tests carry none by design.</p>' + "".join(
            f'<article data-n="{n}"><div><code>{html.escape(path)}</code></div><div>{ul}</div></article>' for path, n, ul in by_file(loose)
        ) + "</section>"
    return string.Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        repo=html.escape(repo_url.rstrip("/").rsplit("/", 1)[-1]), ref=html.escape(ref), sha=sha[:7],
        commit_url=html.escape(f"{repo_url.rstrip('/')}/commit/{sha}"),
        total=len(docs), tests=len({s for ss in tests.values() for s in ss}), untested=len(docs.keys() - proved), loose=len(loose),
        body=body or "<p>No req: markers found.</p>",
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Write an HTML page of every topic (req: marker) and its tests, by layer.")
    ap.add_argument("--repo-url", required=True, help="https://github.com/OWNER/REPO")
    ap.add_argument("--docs-root", default="docs", help="a requirement ID is the page's path under it")
    ap.add_argument("--tests", type=Path, action="append", default=[], help="a framework's list of tests, to show parametrized cases; repeatable")
    ap.add_argument("--out", default=".vmodel-view/index.html")
    a = ap.parse_args()
    sha = git("rev-parse", "HEAD").strip()
    if not git("branch", "-r", "--contains", sha).strip():
        print(f"warning: {sha[:7]} is on no remote branch, so its links will 404 until it is pushed", file=sys.stderr)
    grep = subprocess.run(["git", "grep", "-zlI", "--full-name", "req:", sha, "--", ":/"], capture_output=True, text=True)
    if grep.returncode > 1:  # 1 is "no match"
        sys.exit(grep.stderr)
    marked = {obj.split(":", 1)[1] for obj in grep.stdout.split("\0")[:-1]}
    code = {p for p in git("ls-tree", "-rz", "--name-only", "--full-tree", sha).split("\0") if TEST_PATH.search(p) and NAMED.search(p)}
    found, loose = [], []
    for path in sorted(marked | code):
        text = subprocess.run(["git", "show", f"{sha}:{path}"], check=True, capture_output=True).stdout.decode("utf-8", "replace")
        here = spans(path, text, a.docs_root.strip("/"))
        found += here
        if path in code:
            loose += untagged(path, text, {s[2] for _, s in here})
    cases: Cases = {}
    top = git("rev-parse", "--show-toplevel").strip()
    for listing in a.tests:
        new = collected(listing.read_text(encoding="utf-8"), top)
        cases |= new
        if not new or {path for path, _ in new} - marked - code:
            print(f"warning: {listing} lists no tests, or files not at HEAD", file=sys.stderr)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page(found, loose, cases, a.repo_url, git("branch", "--show-current").strip() or sha[:7], sha), encoding="utf-8")
    print(f"{out}: {len({i for i, _ in found})} topics, {len(loose)} tests with no topic")


if __name__ == "__main__":
    main()
