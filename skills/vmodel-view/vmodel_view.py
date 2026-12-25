"""List every tagged statement and older `req:` marker of a repo, with its doc and the names of its tests, as HTML or Markdown.

See SKILL.md beside this file — "How the page behaves".

    uv run --no-project --with networkx python vmodel_view.py --html --repo-url https://github.com/OWNER/REPO
    uv run --no-project --with networkx python vmodel_view.py --md

The HTML fills `template.html` via `string.Template`; the docs and markers are parsed by the vmodel-diff skill.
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
from typing import NamedTuple
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vmodel-diff"))
import networkx as nx  # noqa: E402
from vmodel_diff import BULLET, RANK, STATED, TEST_PATH, git, marks, named_ids, promise_id, statements  # noqa: E402

TEMPLATE = Path(__file__).with_name("template.html")
LAYERS = [r.removeprefix("docs/") for r in RANK]

Span = tuple[str, int, int, str]  # path, first line, last line, link text

COMMENT = re.compile(r"\s*(#|//|\*|/\*|$)")
# a file's opening lines: a marker above them speaks for the tests that follow, not for the first one
HEADER = re.compile(r"""\s*(import\b|from\b|["']{3}|["']use )""")
QUOTED = r"""\(\s*(?P<q>["'`])(?P<name>(?:\\.|(?!(?P=q)).)+)(?P=q)"""
GROUP = re.compile(r"\s*(?:class\s+Test\w*|(?:test\.)?describe[\w.]*" + QUOTED + ")")
# the second form is the `])("name", ...)` that ends a multi-line test.each
TEST = re.compile(r"\s*(?:(?:async )?def test_(?P<py>\w+)|(?:(?:test|it)\b(?!\.(?:step|use|describe))[\w.]*(?:\(.*\))?|[\])}]*\))" + QUOTED + ")")


NAMED = re.compile(r"\.(py|[cm]?[jt]sx?)$")  # the languages TEST reads


def is_code(path: str) -> bool:
    return bool(TEST_PATH.search(path) and NAMED.search(path))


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
    >>> named_tests(["# req: r/a/x", "import x", "def test_a(): ...", "def test_b(): ...", "# req: r, a, y", "def test_c(): ..."], 1)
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
        if any("/" in i for i in named_ids(line)):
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


class Promise(NamedTuple):
    tags: list[str]
    text: str
    layer: str  # the doc's folder under the docs root
    span: Span


def promises(path: str, text: str, docs_root: str) -> list[tuple[str, Promise]]:
    r"""The promises a doc states, each with its ID: a statement that ends with `<!-- req: tag 1, tag 2: description -->`.

    The text shown is the marker's description, or without one the statement as the page shows it:

    >>> promises("docs/arch/a.md", "- It runs\n  [soon](x.md). <!-- req: run, next tick: runs on the next tick -->\n- A note.", "docs")
    [('run/next-tick', Promise(tags=['run', 'next tick'], text='runs on the next tick', layer='arch', span=('docs/arch/a.md', 1, 2, 'doc L1-2')))]
    >>> [(i, p.text) for i, p in promises("docs/a/b.md", "| CPU | 10 s <!-- req: a, cpu --> |\n\n- It runs\n  [soon](x.md). <!-- req: a, c -->", "docs")]
    [('a/cpu', 'CPU 10 s'), ('a/c', 'It runs soon.')]
    """
    out = []
    lines = text.splitlines()
    for n, end, m in statements(path, text, docs_root):
        words = m[2]
        if not words:
            words = " ".join(BULLET.sub("", STATED.sub("", x), 1).strip() for x in lines[n - 1 : end])
            words = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", words)  # a link is relative to its own page
            words = " ".join(words.replace("|", " ").split())
        layer = path.removeprefix(docs_root + "/").split("/")[0]
        out.append((promise_id(m[1]), Promise(m[1].split(", "), words, layer, (path, n, end, f"doc L{n}" + (f"-{end}" if end > n else "")))))
    return out


def spans(path: str, text: str, docs_root: str) -> list[tuple[str, Span]]:
    r"""Each ID in a file with the lines to highlight: a doc's block without its last blank lines, or a test.

    >>> spans("docs/r/a.md", "<!-- req: x -->\nX.\n\n<!-- req: y -->\nY.\n", "docs")
    [('r/a/x', ('docs/r/a.md', 1, 2, 'doc L1-2')), ('r/a/y', ('docs/r/a.md', 4, 5, 'doc L4-5'))]
    >>> spans("docs/r/a.md", "- A tagged statement is a promise, not a topic. <!-- req: r, a, z -->", "docs")
    []
    >>> spans("tests/a.py", "# req: r/a/x, r/a/y\ndef test_z(): ...\n# req: r/a/x", "docs")
    [('r/a/x', ('tests/a.py', 1, 2, 'z')), ('r/a/y', ('tests/a.py', 1, 2, 'z')), ('r/a/x', ('tests/a.py', 3, 3, 'L3'))]
    >>> spans("tests/a.py", "# req: run, save\n# req: run, next tick\ndef test_z(): ...", "docs")
    [('run/save', ('tests/a.py', 1, 3, 'z')), ('run/next-tick', ('tests/a.py', 2, 3, 'z'))]

    An ID always has a slash, which tells it from a typed parameter; a page outside the docs root has no ID:

    >>> spans("src/app.ts", "(req: Request) => 1", "docs") + spans("README.md", "<!-- req: x -->", "docs")
    []
    """
    md = path.endswith(".md")
    if md and not path.startswith(docs_root + "/"):
        return []
    lines = text.splitlines()
    out: list[tuple[str, Span]] = []
    # the tagged statements are `promises`; here, only the older markers
    for n, ids in marks(path, text, docs_root, tagged=False).items():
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


def case_ids(cases: Cases, s: Span) -> list[str]:
    titles = cases.get((s[0], s[2]), [])
    if titles and not s[3].endswith(titles[0].split(" > ")[-1]):  # else a plain test, listed under its own title
        return titles
    return cases.get((s[0], "test_" + s[3].replace(" ", "_")), [])


def by_file(ss: list[Span]) -> list[tuple[str, list[Span]]]:
    return [(path, list(g)) for path, g in groupby(ss, key=lambda s: s[0])]


class View:
    """What both formats show: the promises as a tree, sections of topics, each with its doc and tests, then the tests with no topic."""

    def __init__(self, found: list[tuple[str, Span]], loose: list[Span], stated: dict[str, Promise] | None = None) -> None:
        self.docs: dict[str, list[Span]] = {}
        self.tests: dict[str, list[Span]] = {}
        self.loose = loose
        self.stated = stated or {}
        for i, s in found:
            (self.docs if s[0].endswith(".md") else self.tests).setdefault(i, []).append(s)
        # a marker outside the tests is support, not proof (devpowers:vmodel)
        self.proved = {i for i, ss in self.tests.items() if any(TEST_PATH.search(s[0]) for s in ss)}
        layers: dict[str, list[str]] = {}
        for i in sorted(self.docs):
            layers.setdefault(i.split("/")[0], []).append(i)
        order = sorted(layers, key=lambda x: (LAYERS.index(x) if x in LAYERS else len(LAYERS), x))
        self.sections = [(x.replace("_", " ").capitalize(), layers[x]) for x in order]
        if orphans := sorted(self.tests.keys() - self.docs.keys() - self.stated.keys()):
            self.sections.append(("Named by a test, missing from the docs", orphans))

        # each promise under the longest one whose tags start its own
        self.graph = nx.DiGraph()
        self.graph.add_nodes_from(self.stated)
        for i in self.stated:
            if above := [j for j in self.stated if i.startswith(j + "/")]:
                self.graph.add_edge(max(above, key=len), i)
        self.uncovered = {i: why for i in self.stated if (why := self.missing(i))}
        self.counts = {
            "promises": len(self.stated), "total": len(self.docs), "tests": len({s for ss in self.tests.values() for s in ss}),
            "untested": len(self.docs.keys() - self.proved) + len(self.uncovered), "loose": len(loose),
        }

    def missing(self, i: str) -> str:
        """Why a promise is uncovered, empty when it is covered: a last one by a test, any other by those below it."""
        below = sorted(j for j in nx.descendants(self.graph, i) - self.proved if not self.graph.out_degree(j))
        if below:
            return "below it, " + "; ".join(", ".join(self.stated[j].tags[len(self.stated[i].tags):]) for j in below)
        return "" if i in self.proved or self.graph.out_degree(i) else "no test names it"

    def coverage(self) -> str:
        return (
            f"{len(self.stated) - len(self.uncovered)} covered, {len(self.uncovered)} uncovered. "
            "A promise with others below it is covered when they all are; any other, when a test names it."
        )

    def tree(self) -> list[tuple[int, str, Promise, bool]]:
        """(depth, ID, promise, whether it lacks a parent it could have), each promise after the one above it.

        A gap travels up, never down:

        >>> p = lambda layer, *tags: Promise(list(tags), "", layer, ("", 1, 1, ""))
        >>> stated = {"a/b": p("requirements", "a", "b"), "a/b/c": p("designs", "a", "b", "c"), "a/b/d": p("designs", "a", "b", "d"), "a/z": p("designs", "a", "z"), "e/f": p("requirements", "e", "f"), "e/f/g": p("designs", "e", "f", "g")}
        >>> named = [(i, ("tests/x.py", 1, 1, "")) for i in ("a/b", "a/b/c", "e/f/g")]
        >>> view = View(named, [], stated)
        >>> [(depth, i, orphan, view.uncovered.get(i, "")) for depth, i, _, orphan in view.tree()]
        [(0, 'a/b', False, 'below it, d'), (1, 'a/b/c', False, ''), (1, 'a/b/d', False, 'no test names it'), (0, 'a/z', True, 'no test names it'), (0, 'e/f', False, ''), (1, 'e/f/g', False, '')]
        """
        out = []
        for i in sorted(self.stated, key=lambda i: i.split("/")):
            depth = len(nx.ancestors(self.graph, i))
            out.append((depth, i, self.stated[i], not depth and self.stated[i].layer not in TOP))
        return out


TOP = set(LAYERS[:2])  # the names a repo may give its top layer
MARKS = ('<span class="ok" role="img" aria-label="covered">✔</span>', '<em role="img" aria-label="uncovered">✘</em>')
LOOSE_NOTE = "No marker names a topic for these. Unit tests carry none by design."


def link(blob: str, span: Span) -> str:
    """A GitHub link that highlights the span; `plain=1` shows a doc's source instead of the rendered page.

    >>> link("https://github.com/o/r/blob/abc/", ("docs/a b.md", 3, 5, "doc L3-5"))
    '<a href="https://github.com/o/r/blob/abc/docs/a%20b.md?plain=1#L3-L5" target="_blank" rel="noopener">doc L3-5</a>'
    """
    path, a, b, label = span
    plain = "?plain=1" if path.endswith(".md") else ""
    to = f"-L{b}" if b > a else ""
    return f'<a href="{html.escape(blob + quote(path))}{plain}#L{a}{to}" target="_blank" rel="noopener">{html.escape(label)}</a>'


def page(v: View, cases: Cases, repo_url: str, ref: str, sha: str) -> str:
    blob = f"{repo_url.rstrip('/')}/blob/{sha}/"

    def items(ss: list[Span]) -> str:
        out = ""
        for s in ss:
            ids = case_ids(cases, s)
            fold = f"<details><summary>{len(ids)} case{'s' * (len(ids) > 1)}</summary><ul>{''.join(f'<li>{html.escape(c)}</li>' for c in ids)}</ul></details>"
            out += f"<li>{link(blob, s)}{fold if ids else ''}</li>"
        return f"<ul>{out}</ul>"

    def tests_of(i: str) -> str:
        return "".join(f"<h3>{html.escape(path)}</h3>{items(ss)}" for path, ss in by_file(v.tests.get(i, [])))

    def row(i: str) -> str:
        doc = " ".join(link(blob, s) for s in v.docs.get(i, [])) or "<em>no doc</em>"
        gap = "" if i in v.proved else "<em>uncovered</em>"
        tags = html.escape(i.replace("/", ","))
        return f'<article data-tags="{tags}"{" data-gap" if gap else ""}><div><code>{html.escape(i)}</code> {doc}</div><div>{tests_of(i)}{gap}</div></article>'

    body = "".join(
        f'<section><h2>{html.escape(title)} <small>{len(ids)}</small></h2>{"".join(map(row, ids))}</section>' for title, ids in v.sections
    )
    if v.stated:
        def promise(depth: int, i: str, p: Promise, orphan: bool) -> str:
            gap = v.uncovered.get(i)
            if gap:
                note = f"<em>uncovered: {gap}</em>"
            else:
                note = "" if i in v.tests else "<small>covered by the promises below</small>"
            return (
                f'<article style="--in:{depth * 22}px" data-tags="{html.escape(",".join(p.tags))}"{" data-gap" if gap else ""}>'
                f'<div><code>{MARKS[bool(gap)]} {html.escape(", ".join(p.tags))}</code>{inline(p.text)}<br>'
                f'<small>{html.escape(p.layer.replace("_", " "))}</small> {link(blob, p.span)}{" <small>· no parent promise</small>" * orphan}</div>'
                f"<div>{tests_of(i)}{note}</div></article>"
            )

        def heading(tags: list[str], rows: list[tuple[int, str, Promise, bool]]) -> str:
            layers = [p.layer for _, _, p, _ in rows]
            layer = "Requirements" if TOP & set(layers) else layers[0].replace("_", " ").capitalize()
            return html.escape(f"{layer}: {', '.join(tags)}")

        # the tree is sorted by tags, so promises that share their first two are neighbours
        body = f'<section class="grouped"><h2>Promises <small>{len(v.stated)}</small></h2><p>{v.coverage()}</p>' + "".join(
            f'<div class="group"><h3>{heading(tags, rows)} <small></small></h3>{"".join(promise(*r) for r in rows)}</div>'
            for tags, rows in ((tags, list(g)) for tags, g in groupby(v.tree(), key=lambda r: r[2].tags[:2]))
        ) + "</section>" + body
    if v.loose:
        body += f'<section><h2>Tests with no topic <small>{len(v.loose)}</small></h2><p>{LOOSE_NOTE}</p>' + "".join(
            f'<article data-n="{len(ss)}"><div><code>{html.escape(path)}</code></div><div>{items(ss)}</div></article>' for path, ss in by_file(v.loose)
        ) + "</section>"
    return string.Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        v.counts, repo=html.escape(repo_url.rstrip("/").rsplit("/", 1)[-1]), ref=html.escape(ref), sha=sha[:7],
        commit_url=html.escape(f"{repo_url.rstrip('/')}/commit/{sha}"),
        body=body or "<p>No req: markers found.</p>",
    )


def inline(text: str) -> str:
    """A promise's text as HTML, with its code and bold.

    >>> inline("**Save** keeps `<a>`")
    '<b>Save</b> keeps <samp>&lt;a&gt;</samp>'
    """
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", re.sub(r"`([^`]+)`", r"<samp>\1</samp>", html.escape(text)))


def md_text(text: str) -> str:
    r"""Text that Markdown shows as written; `$` opens math in some previews.

    >>> md_text("saved [${c.id}] as a_b <x>")
    'saved \\[\\${c.id}\\] as a\\_b \\<x\\>'
    """
    return re.sub(r"([\\`*_\[\]<>~|&$])", r"\\\1", text)


def markdown(v: View, cases: Cases, repo: str, up: str) -> str:
    r"""The same view as Markdown; `up` leads from its folder to the repo root, so the links are relative.

    >>> v = View([("r/a/x", ("docs/r/a.md", 1, 2, "doc L1-2")), ("r/a/x", ("tests/a.py", 4, 5, "it works"))], [("tests/a.py", 9, 9, "z")])
    >>> print(markdown(v, {("tests/a.py", "test_it_works"): ["q[1]"]}, "app", ""))
    # V-model view of app
    <BLANKLINE>
    0 promises, 1 topics and 1 tests: 0 uncovered, and 1 tests with no topic.
    <BLANKLINE>
    ## R (1)
    <BLANKLINE>
    ### `r/a/x`
    <BLANKLINE>
    [doc L1-2](docs/r/a.md#L1-L2)
    <BLANKLINE>
    - `tests/a.py`
      - [it works](tests/a.py#L4-L5)
        - q\[1\]
    <BLANKLINE>
    ## Tests with no topic (1)
    <BLANKLINE>
    No marker names a topic for these. Unit tests carry none by design.
    <BLANKLINE>
    - `tests/a.py`
      - [z](tests/a.py#L9)
    <BLANKLINE>
    """

    def to(s: Span) -> str:
        path, a, b, label = s
        return f"[{md_text(label)}]({quote(up + path)}#L{a}{f'-L{b}' if b > a else ''})"

    def items(ss: list[Span], pad: str = "") -> list[str]:
        out = []
        for path, group in by_file(ss):
            out.append(f"{pad}- `{path}`")
            for s in group:
                out += [f"{pad}  - {to(s)}", *(f"{pad}    - {md_text(c)}" for c in case_ids(cases, s))]
        return out

    n = v.counts
    out = [
        f"# V-model view of {md_text(repo)}", "",
        f"{n['promises']} promises, {n['total']} topics and {n['tests']} tests: {n['untested']} uncovered, and {n['loose']} tests with no topic.", "",
    ]
    if v.stated:
        out += [f"## Promises ({len(v.stated)})", "", v.coverage(), ""]
        for depth, i, p, orphan in v.tree():
            pad = "  " * depth
            out.append(f"{pad}- {'✘' if i in v.uncovered else '✔'} **{', '.join(p.tags)}:** {p.text} {to(p.span)} _{md_text(p.layer)}_" + " · no parent promise" * orphan + (f" **uncovered: {v.uncovered[i]}**" if i in v.uncovered else ""))
            out += items(v.tests.get(i, []), pad + "  ")
        out.append("")
    for title, ids in v.sections:
        out += [f"## {title} ({len(ids)})", ""]
        for i in ids:
            out += [f"### `{i}`", "", " ".join(map(to, v.docs.get(i, []))) or "**no doc**", ""]
            out += items(v.tests.get(i, [])) + ["- **uncovered**"] * (i not in v.proved) + [""]
    if v.loose:
        out += [f"## Tests with no topic ({len(v.loose)})", "", LOOSE_NOTE, "", *items(v.loose), ""]
    return "\n".join(out)


def read_repo(top: str, sha: str | None) -> dict[str, str]:
    """Text of each file with a marker or readable tests: at commit `sha`, or as on disk, new files included."""
    find = ["-e", "req:"]
    where = [*find, sha] if sha else ["--untracked", *find]
    grep = subprocess.run(["git", "-C", top, "grep", "-zlI", *where], capture_output=True, text=True)
    if grep.returncode > 1:  # 1 is "no match"
        sys.exit(grep.stderr)
    marked = {name.removeprefix(f"{sha}:") for name in grep.stdout.split("\0")[:-1]}
    listing = ["ls-tree", "-rz", "--name-only", sha] if sha else ["ls-files", "-coz", "--exclude-standard"]
    named = {p for p in git("-C", top, *listing).split("\0") if is_code(p)}
    out = {}
    for path in sorted(marked | named):
        if sha:
            data = subprocess.run(["git", "show", f"{sha}:{path}"], check=True, capture_output=True).stdout
        elif (file := Path(top, path)).is_file():  # git still lists a file deleted on disk
            data = file.read_bytes()
        else:
            continue
        out[path] = data.decode("utf-8", "replace")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="List every tagged statement and req: marker with its tests.")
    kind = ap.add_mutually_exclusive_group(required=True)
    kind.add_argument("--html", action="store_true", help="a page of the pushed commit, linked to GitHub; needs --repo-url")
    kind.add_argument("--md", action="store_true", help="a Markdown file of the working files, linked to them")
    ap.add_argument("--repo-url", help="https://github.com/OWNER/REPO")
    ap.add_argument("--docs-root", default="docs", help="a requirement ID is the page's path under it")
    ap.add_argument("--tests", type=Path, action="append", default=[], help="a framework's list of tests, to show parametrized cases; repeatable")
    ap.add_argument("--out", type=Path, help="default: .vmodel-view/index.html, or vmodel.md in the repo root")
    a = ap.parse_args()
    if a.html and not a.repo_url:
        ap.error("--html needs --repo-url")
    top = git("rev-parse", "--show-toplevel").strip()
    sha = git("rev-parse", "HEAD").strip() if a.html else None
    if sha and not git("branch", "-r", "--contains", sha).strip():
        print(f"warning: {sha[:7]} is on no remote branch, so its links will 404 until it is pushed", file=sys.stderr)
    files = read_repo(top, sha)
    docs_root = a.docs_root.strip("/")
    found, loose = [], []
    stated: dict[str, Promise] = {}
    for path, text in files.items():
        for i, p in promises(path, text, docs_root):
            if i in stated:  # the same tags, or tags that differ only by a space and a hyphen
                was = stated[i].span
                print(f"warning: {i} is stated twice, at {was[0]}:{was[1]} and {path}:{p.span[1]}; the page shows the second", file=sys.stderr)
            stated[i] = p
        here = spans(path, text, docs_root)
        found += here
        if is_code(path):
            loose += untagged(path, text, {s[2] for _, s in here})
    cases: Cases = {}
    for listing in a.tests:
        new = collected(listing.read_text(encoding="utf-8"), top)
        cases |= new
        if not new or {path for path, _ in new} - files.keys():
            print(f"warning: {listing} lists no tests, or files not in the repo", file=sys.stderr)
    view = View(found, loose, stated)
    out = a.out or (Path(".vmodel-view/index.html") if sha else Path(top, "vmodel.md"))
    if sha:
        text = page(view, cases, a.repo_url, git("branch", "--show-current").strip() or sha[:7], sha)
    else:
        up = os.path.relpath(top, out.resolve().parent)
        text = markdown(view, cases, Path(top).name, "" if up == "." else up + "/")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    n = view.counts
    print(f"{out}: {n['promises']} promises, {n['total']} topics, {n['untested']} uncovered, {n['loose']} tests with no topic")


if __name__ == "__main__":
    main()
