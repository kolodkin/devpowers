"""List every tagged statement of a repo's docs, with the names of its tests, as HTML or Markdown.

See SKILL.md beside this file — "How the page behaves".

    python3 vmodel_view.py --html --repo-url https://github.com/OWNER/REPO
    python3 vmodel_view.py --md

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
from typing import Callable, Iterable, Iterator, NamedTuple
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vmodel-diff"))
from vmodel_diff import BULLET, MARKER, TEST_PATH, git, indent, named_id, place, prose, statement_id, statements, warn_malformed  # noqa: E402

TEMPLATE = Path(__file__).with_name("template.html")

Span = tuple[str, int, int, str]  # path, first line, last line, link text

COMMENT = re.compile(r"\s*(#|//|\*|/\*|$)")
# a file's opening lines: a marker above them speaks for the tests that follow, not for the first one
HEADER = re.compile(r"""\s*(import\b|from\b|["']{3}|["']use |(?:const|let|var)\b.*\brequire\()""")
QUOTED = r"""\(\s*(?P<q>["'`])(?P<name>(?:\\.|(?!(?P=q)).)+)(?P=q)"""
GROUP = re.compile(r"\s*(?:class\s+Test\w*|(?:test\.)?describe\b[\w.]*(?:\(.*\))?" + QUOTED + ")")
TEST = re.compile(r"\s*(?:(?:async )?def test_(?P<py>\w+)|(?:(?:Deno\.test|test|it)\b(?!\.(?:step|use|describe))[\w.]*(?:\(.*\))?)" + QUOTED + ")")
# a call such as `test.each([` whose name comes on the line that closes it, `])("name", ...)`
OPEN = re.compile(r"\s*(?:(?P<group>(?:test\.)?describe)|test|it)\b(?!\.(?:step|use))[\w.]*[(`<]")
CLOSE = re.compile(r"\s*[\])}`]+" + QUOTED)
NAMED = re.compile(r"\.(py|[cm]?[jt]sx?)$")  # the languages TEST reads


def is_code(path: str) -> bool:
    return bool(TEST_PATH.search(path) and NAMED.search(path))


def test_name(text: str) -> str | None:
    m = TEST.match(text)
    return m and (m["py"].replace("_", " ") if m["py"] else m["name"])


def code_lines(lines: list[str]) -> Iterator[tuple[int, str]]:
    r"""(line number, line) of the lines that hold code: no blank ones, no inside of a multi-line string.

    >>> q = '"' * 3
    >>> [n for n, _ in code_lines([f"x = {q}", "text", q, "", f"y = '{q}'", "z = 1"])]
    [1, 5, 6]
    """
    # shortcut: knows Python's triple double quotes only, add template strings if text at column 0 in one cuts a group short
    inside = False
    for n, line in enumerate(lines, 1):
        if not inside and line.strip():
            yield n, line
        if not inside:
            line = re.sub(r"'(?:\\.|[^'\\])*'", "", line)  # `'"""'` opens nothing
        inside ^= line.count('"' * 3) % 2 == 1


def tests_in(lines: list[str]) -> Iterator[tuple[int, str]]:
    r"""(line, name) of each test, the name after that of its innermost `describe`.

    >>> list(tests_in(["describe('o', () => {", "  describe('i', () => {", "    it('x', f)", "  })", "  it('y', f)", "})", "test('z', f)"]))
    [(3, 'i: x'), (5, 'o: y'), (7, 'z')]
    >>> list(tests_in(["describe.each([", "  [1],", "])('g %s', () => {", "  it('x', f)", "})", "test.each([", "  [1],", "])('t %s', f)"]))
    [(4, 'g %s: x'), (8, 't %s')]
    """
    groups: list[tuple[int, str]] = []
    opened: tuple[int, bool] | None = None  # a call whose name is still to come: its indent, whether a group
    for n, line in code_lines(lines):
        at = indent(line)
        while groups and at <= groups[-1][0]:
            groups.pop()
        pair = "\n".join(lines[n - 1 : n + 1])  # the name can sit on the line after `test(`
        group = name = None
        if opened and at == opened[0] and (m := CLOSE.match(line)):
            group, name = (m["name"], None) if opened[1] else (None, m["name"])
        elif m := GROUP.match(pair):
            group = m["name"] or ""
        elif not (name := test_name(pair)) and (m := OPEN.match(line)):
            opened = at, bool(m["group"])
            continue
        if opened and at <= opened[0]:
            opened = None
        if group is not None:
            groups.append((at, group))
        elif name:
            yield n, (f"{groups[-1][1]}: " if groups and groups[-1][1] else "") + name


def named_tests(lines: list[str], mark: int, tests: list[tuple[int, str]]) -> list[tuple[int, str]]:
    r"""(line, name) of the tests a marker on line `mark` speaks for: one test, or all in the group, loop or file below it.

    `tests` is the whole file's, from `tests_in`:

    >>> named = lambda lines, mark: named_tests(lines, mark, list(tests_in(lines)))
    >>> named(["# req: r, a", "@parametrize(", "    'q', [1],", ")", "def test_it_works(q): ...", "def test_b(): ..."], 1)
    [(5, 'it works')]
    >>> named(["// req: r, a", "describe('a run', () => {", "  test(", "    'wins', f)", "  it('ends', f)", "})", "test('b', f)"], 1)
    [(3, 'a run: wins'), (5, 'a run: ends')]
    >>> named(["// req: r, a", "for (const c of C) {", "  test(`it's ${c}`, f)", "}", "test('b', f)"], 1)
    [(3, "it's ${c}")]
    >>> named(["# req: r, a", "import x", "def test_a(): ...", "def test_b(): ...", "# req: r, a, y", "def test_c(): ..."], 1)
    [(3, 'a'), (4, 'b')]
    >>> named(["// req: r, a", 'Deno.test("saves a token", async () => {', "});", 'Deno.test.ignore("b", f);'], 1)
    [(2, 'saves a token')]
    >>> named(["// req: r, a", "const { test } = require('t')", "test('a', f)", "test('b', f)"], 1)
    [(3, 'a'), (4, 'b')]
    >>> named(["# req: r, a", "class TestX:", "    def test_a():", '        x = ""' + '"', "text", '""' + '"', "    def test_b(): ..."], 1)
    [(3, 'a'), (7, 'b')]

    A test whose name the script cannot read is not mistaken for the next one:

    >>> named(["// req: r, a", "test(TITLE, f)", "", "test('b', f)"], 1)
    []
    >>> named(["// req: r, a", "func TestOther(t *testing.T) {}"], 1)
    []
    """
    # shortcut: knows pytest, Deno.test and Jest/Vitest/Playwright names, others show the line number; add a pattern when a repo needs it
    start = next((n for n in range(mark, len(lines)) if not COMMENT.match(lines[n])), len(lines))
    # a marker inside a deeper block, such as a string in a test, speaks for nothing outside it
    if start == len(lines) or indent(lines[start]) < indent(lines[mark - 1]) - 1:
        return []
    rest = lines[start:]
    base, header = indent(rest[0]), HEADER.match(rest[0])
    end, begun = len(rest), False
    for n, line in code_lines(rest):
        opens = not header and indent(line) == base and not re.match(r"\s*[\])}`@]", line) and not COMMENT.match(line)
        if named_id(line) or (not header and indent(line) < base) or (opens and begun):
            end = n - 1
            break
        begun |= opens
    return [(n, name) for n, name in tests if start < n <= start + end]


class Statement(NamedTuple):
    tags: list[str]
    text: str
    layer: str  # requirements or spec
    span: Span
    topic: str = ""


def stated_in(path: str, text: str, docs_root: str) -> list[tuple[str, Statement]]:
    r"""The statements of a doc, each with its ID: text marked `<!-- req: tag 1, tag 2: description -->`.

    The text shown is the marker's description, or without one the statement as the page shows it:

    >>> stated_in("docs/arch/a.md", "- It runs\n  [soon](x.md). <!-- req: run, next tick: runs on the next tick -->\n- A note.", "docs")
    [('run/next-tick', Statement(tags=['run', 'next tick'], text='runs on the next tick', layer='spec', span=('docs/arch/a.md', 1, 2, 'doc L1-2'), topic='arch'))]
    >>> [(i, p.text) for i, p in stated_in("docs/a/b.md", "| CPU | 10 s <!-- req: a, cpu --> |\n\n- It runs\n  [soon](x.md). <!-- req: a, c -->", "docs")]
    [('a/cpu', 'CPU 10 s'), ('a/c', 'It runs soon.')]
    >>> [p.text for _, p in stated_in("docs/a.md", "**Save** keeps 10. Then - it stops. <!-- req: a, b -->", "docs")]
    ['**Save** keeps 10. Then - it stops.']
    >>> [p.layer for _, p in stated_in("docs/a.md", "# A\n## Spec\n```\n# install\n```\nB. <!-- req: a, b -->", "docs")]
    ['spec']
    """
    out = []
    lines, clean = text.splitlines(), prose(text).split("\n")
    for n, end, m in statements(path, text, docs_root):
        words = m[2]
        if not words:
            words = "\n".join(lines[n - 1 : end])
            words = MARKER.sub("", words[b.end() :] if (b := BULLET.match(words)) else words)
            words = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", words)  # a link is relative to its own page
            words = " ".join(words.replace("|", " ").split())
        layer, topic = place(path, clean, n, docs_root)
        out.append((statement_id(m[1]), Statement(m[1].split(", "), words, layer, (path, n, end, f"doc L{n}" + (f"-{end}" if end > n else "")), topic)))
    return out


def spans(path: str, text: str) -> list[tuple[str, Span]]:
    r"""Each ID a code file names, with the lines to highlight: from the marker to its test, or each test of its group.

    >>> spans("tests/a.py", "# req: run, save\n# req: run, next tick\ndef test_z(): ...\n# req: run, save")
    [('run/save', ('tests/a.py', 1, 3, 'z')), ('run/next-tick', ('tests/a.py', 2, 3, 'z')), ('run/save', ('tests/a.py', 4, 4, 'L4'))]
    >>> spans("src/app.ts", "(req: Request) => 1") + spans("docs/a.md", "<!-- req: a, b -->")
    []
    """
    if path.endswith(".md"):
        return []
    lines = text.splitlines()
    named = list(tests_in(lines))
    out: list[tuple[str, Span]] = []
    for n, line in enumerate(lines, 1):
        if not (i := named_id(line)):
            continue
        tests = named_tests(lines, n, named)
        # one test: from its marker to its name; several: each on its own line
        found = [(n, tests[0][0], tests[0][1])] if len(tests) == 1 else [(t, t, name) for t, name in tests] or [(n, n, f"L{n}")]
        out += [(i, (path, *f)) for f in found]
    return out


def untagged(path: str, text: str, tagged: set[int]) -> list[Span]:
    r"""The file's tests that no marker speaks for; `tagged` holds the lines of those one does.

    >>> untagged("a.test.ts", "test('a', f)\ndescribe('run', () => {\n  it('b', f)\n})\n\ntest('c', f)", {1})
    [('a.test.ts', 3, 3, 'run: b'), ('a.test.ts', 6, 6, 'c')]
    """
    return [(path, n, n, name) for n, name in tests_in(text.splitlines()) if n not in tagged]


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
    if len(titles) > 1 or titles and not s[3].endswith(titles[0].split(" > ")[-1]):  # else a plain test, listed under its own title
        return titles
    return cases.get((s[0], "test_" + s[3].replace(" ", "_")), [])


def by_file(ss: list[Span]) -> list[tuple[str, list[Span]]]:
    return [(path, list(g)) for path, g in groupby(ss, key=lambda s: s[0])]


class View:
    """What both formats show: the statements as a tree, each with its doc and tests, then the tests with no statement."""

    def __init__(self, found: list[tuple[str, Span]], loose: list[Span], stated: dict[str, Statement]) -> None:
        self.tests: dict[str, list[Span]] = {}
        self.loose = loose
        self.stated = stated
        for i, s in found:
            self.tests.setdefault(i, []).append(s)
        # a marker outside the tests is support, not proof (devpowers:vmodel)
        self.proved = {i for i, ss in self.tests.items() if any(TEST_PATH.search(s[0]) for s in ss)}
        self.orphans = sorted(self.tests.keys() - self.stated.keys())  # named by a test, stated by no doc

        # a statement is above every one whose tags start with its own
        self.above = {i: [up for n, c in enumerate(i) if c == "/" and (up := i[:n]) in self.stated] for i in self.stated}
        self.below: dict[str, list[str]] = {i: [] for i in self.stated}
        for i, ups in self.above.items():
            for up in ups:
                self.below[up].append(i)
        self.uncovered = {i: why for i in self.stated if (why := self.missing(i))}
        self.counts = {
            "statements": len(self.stated), "tests": len({(s[0], s[2]) for ss in self.tests.values() for s in ss if TEST_PATH.search(s[0])}),
            "untested": len(self.uncovered), "loose": len(loose),
        }

    def missing(self, i: str) -> str:
        """Why a statement is uncovered, empty when it is covered: a last one by a test, any other by those below it."""
        below = sorted(j for j in self.below[i] if j not in self.proved and not self.below[j])
        if below:
            return "below it, " + "; ".join(", ".join(self.stated[j].tags[len(self.stated[i].tags):]) for j in below)
        return "" if i in self.proved or self.below[i] else "no test names it"

    def coverage(self, ids: Iterable[str] | None = None) -> str:
        """The count line of the statements `ids`, all of them without it."""
        gaps = [i in self.uncovered for i in (self.stated if ids is None else ids)]
        return (
            f"{len(gaps) - sum(gaps)} covered, {sum(gaps)} uncovered. "
            "A statement with others below it is covered when they all are; any other, when a test names it."
        )

    def tree(self) -> list[tuple[int, str, Statement, bool]]:
        """(depth, ID, statement, whether it lacks a parent it could have), each statement after the one above it.

        A gap travels up, never down:

        >>> p = lambda layer, *tags: Statement(list(tags), "", layer, ("", 1, 1, ""))
        >>> stated = {"a/b": p("requirements", "a", "b"), "a/b/c": p("spec", "a", "b", "c"), "a/b/d": p("spec", "a", "b", "d"), "a/z": p("spec", "a", "z"), "e/f": p("requirements", "e", "f"), "e/f/g": p("spec", "e", "f", "g")}
        >>> named = [(i, ("tests/x.py", 1, 1, "")) for i in ("a/b", "a/b/c", "e/f/g")]
        >>> view = View(named, [], stated)
        >>> [(depth, i, orphan, view.uncovered.get(i, "")) for depth, i, _, orphan in view.tree()]
        [(0, 'a/b', False, 'below it, d'), (1, 'a/b/c', False, ''), (1, 'a/b/d', False, 'no test names it'), (0, 'a/z', True, 'no test names it'), (0, 'e/f', False, ''), (1, 'e/f/g', False, '')]
        """
        out = []
        for i in sorted(self.stated, key=lambda i: i.split("/")):
            depth = len(self.above[i])
            out.append((depth, i, self.stated[i], not depth and self.stated[i].layer != "requirements"))
        return out


MARKS = ('<span class="ok" role="img" aria-label="covered">✔</span>', '<em role="img" aria-label="uncovered">✘</em>')
ORPHANS = "Named by a test, missing from the docs"
LOOSE_NOTE = "These name no statement. Unit tests carry none by design."


def link(blob: str, span: Span) -> str:
    """A GitHub link that highlights the span; `plain=1` shows a doc's source instead of the rendered page.

    >>> link("https://github.com/o/r/blob/abc/", ("docs/a b.md", 3, 5, "doc L3-5"))
    '<a href="https://github.com/o/r/blob/abc/docs/a%20b.md?plain=1#L3-L5" target="_blank" rel="noopener">doc L3-5</a>'
    """
    path, a, b, label = span
    plain = "?plain=1" if path.endswith(".md") else ""
    to = f"-L{b}" if b > a else ""
    return f'<a href="{html.escape(blob + quote(path))}{plain}#L{a}{to}" target="_blank" rel="noopener">{html.escape(label)}</a>'


FILTERS = (
    '<div><input id="tag" type="search" autocomplete="off" aria-label="Search tags" placeholder="Search tags"><div id="chips" aria-live="polite"></div><div id="tags" role="group" aria-label="Tags to pick"></div></div>\n'
    '<div><input id="q" type="search" aria-label="Search text" placeholder="Search text: statement, test or file name"></div>'
    '<label class="tg"><input id="gap" type="checkbox"> Only uncovered</label><label class="tg"><input id="fold" type="checkbox"> Collapsed</label>'
)


SIZES = "".join(f'<option value="{n}"{" selected" * (n == 13)}>Text {n} px</option>' for n in (10, 11, 12, 13, 14, 16, 18))


def bar(title: str, more: str = "") -> str:
    """The sticky bar of both pages: the title, and a Settings menu of `more`, the tree's filters and settings, and the text size."""
    return (
        f'<div class="bar" role="toolbar" aria-label="Display"><b>{title}</b>'
        '<button id="dispb" type="button" aria-expanded="false">Settings</button>'
        f'<div id="disp">{more}<div class="filters">{FILTERS}</div><select id="fs" aria-label="Text size">{SIZES}</select></div></div>'
    )


def shared() -> dict[str, str]:
    """What the vmodel-diff page takes as it is: the tree's CSS and JS, for its template to place."""
    return {"tree_css": TEMPLATE.with_name("tree.css").read_text(encoding="utf-8"), "tree_js": TEMPLATE.with_name("tree.js").read_text(encoding="utf-8")}


def tree_html(v: View, cases: Cases, to: Callable[[Span], str], shown: dict[str, str] | None = None) -> str:
    """The statements and their tests as HTML, for this page and the vmodel-diff one.

    `to` links a span. `shown` keeps only its IDs, each with more attributes for its row, and leaves out the tests
    with no statement.
    """
    flags = (shown or {}).get
    keep = [r for r in v.tree() if shown is None or r[1] in shown]
    orphans = [i for i in v.orphans if shown is None or i in shown]

    def items(ss: list[Span]) -> str:
        out = ""
        for s in ss:
            ids = case_ids(cases, s)
            fold = f"<details><summary>{len(ids)} case{'s' * (len(ids) > 1)}</summary><ul>{''.join(f'<li>{html.escape(c)}</li>' for c in ids)}</ul></details>"
            out += f"<li>{to(s)}{fold if ids else ''}</li>"
        return f"<ul>{out}</ul>"

    def tests_of(i: str) -> str:
        return "".join(f"<h3>{html.escape(path)}</h3>{items(ss)}" for path, ss in by_file(v.tests.get(i, [])))

    body = ""
    if keep:
        def statement(depth: int, i: str, p: Statement, orphan: bool) -> str:
            gap = v.uncovered.get(i)
            if gap:
                note = f"<em>uncovered: {gap}</em>"
            else:
                note = "" if i in v.tests else "<small>covered by the statements below</small>"
            return (
                f'<article style="--in:{depth * 22}px" data-id="{html.escape(i)}" data-tags="{html.escape(",".join(p.tags))}"{" data-gap" if gap else ""}{flags(i, "")}>'
                f'<div><code>{MARKS[bool(gap)]} {html.escape(", ".join(p.tags))}</code>{inline(p.text)}<br>'
                f'<small>{p.layer}</small> {to(p.span)}{" <small>· no parent statement</small>" * orphan}</div>'
                f"<div>{tests_of(i)}{note}</div></article>"
            )

        def heading(tags: list[str], rows: list[tuple[int, str, Statement, bool]]) -> str:
            # the topic of the page that states the group's requirement
            topic = min((p for _, _, p, _ in rows), key=lambda p: p.layer != "requirements").topic.replace("_", " ")
            return html.escape(f"{topic.capitalize()}: {', '.join(tags)}")

        # the tree is sorted by tags, so statements that share their first two are neighbours
        body = f'<section class="grouped"><h2>Statements <small>{len(keep)}</small></h2><p>{v.coverage(r[1] for r in keep)}</p>' + "".join(
            f'<div class="group"><h3>{heading(tags, rows)} <small></small></h3>{"".join(statement(*r) for r in rows)}</div>'
            for tags, rows in ((tags, list(g)) for tags, g in groupby(keep, key=lambda r: r[2].tags[:2]))
        ) + "</section>"
    if orphans:
        body += f'<section><h2>{ORPHANS} <small>{len(orphans)}</small></h2>' + "".join(
            f'<article data-id="{html.escape(i)}" data-tags="{html.escape(i.replace("/", ","))}"{flags(i, "")}><div><code>{html.escape(i.replace("/", ", "))}</code></div><div>{tests_of(i)}</div></article>'
            for i in orphans
        ) + "</section>"
    if v.loose and shown is None:
        body += f'<section><h2>Tests with no statement <small>{len(v.loose)}</small></h2><p>{LOOSE_NOTE}</p>' + "".join(
            f'<article data-n="{len(ss)}"><div><code>{html.escape(path)}</code></div><div>{items(ss)}</div></article>' for path, ss in by_file(v.loose)
        ) + "</section>"
    return body


def page(v: View, cases: Cases, repo_url: str, ref: str, sha: str) -> str:
    url = repo_url.rstrip("/")
    blob, repo = f"{url}/blob/{sha}/", html.escape(url.rsplit("/", 1)[-1])
    return string.Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        v.counts | shared(), bar=bar(f"V-model view · {repo}"), repo=repo, ref=html.escape(ref), sha=sha[:7],
        commit_url=html.escape(f"{url}/commit/{sha}"),
        body=tree_html(v, cases, lambda s: link(blob, s)) or "<p>No req: markers found.</p>",
    )


def inline(text: str) -> str:
    """A statement's text as HTML, with its code, bold and italics.

    >>> inline("**Save** keeps `<a>`, *Approve* `/a/*` or `*.b`, 2 * 3 * 4")
    '<b>Save</b> keeps <samp>&lt;a&gt;</samp>, <i>Approve</i> <samp>/a/*</samp> or <samp>*.b</samp>, 2 * 3 * 4'
    """
    text = re.sub(r"`([^`]+)`", r"<samp>\1</samp>", html.escape(text))
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return re.sub(r"(?<![\w*])\*([^\s*<](?:[^*<]*[^\s*<])?)\*(?![\w*])", r"<i>\1</i>", text)  # no `<`: never across a code's end


def md_text(text: str) -> str:
    r"""Text that Markdown shows as written; `$` opens math in some previews.

    >>> md_text("saved [${c.id}] as a_b <x>")
    'saved \\[\\${c.id}\\] as a\\_b \\<x\\>'
    """
    return re.sub(r"([\\`*_\[\]<>~|&$])", r"\\\1", text)


def markdown(v: View, cases: Cases, repo: str, up: str) -> str:
    r"""The same view as Markdown; `up` leads from its folder to the repo root, so the links are relative.

    >>> stated = {"a/b": Statement(["a", "b"], "It works.", "requirements", ("docs/requirements/a.md", 1, 1, "doc L1"))}
    >>> v = View([("a/b", ("tests/a.py", 4, 5, "it works")), ("a/x", ("tests/a.py", 7, 7, "L7"))], [("tests/a.py", 9, 9, "z")], stated)
    >>> print(markdown(v, {("tests/a.py", "test_it_works"): ["q[1]"]}, "app", ""))
    # V-model view of app
    <BLANKLINE>
    1 statements and 2 tests: 0 uncovered, and 1 tests with no statement.
    <BLANKLINE>
    ## Statements (1)
    <BLANKLINE>
    1 covered, 0 uncovered. A statement with others below it is covered when they all are; any other, when a test names it.
    <BLANKLINE>
    - ✔ **a, b:** It works. [doc L1](docs/requirements/a.md#L1) _requirements_
      - `tests/a.py`
        - [it works](tests/a.py#L4-L5)
          - q\[1\]
    <BLANKLINE>
    ## Named by a test, missing from the docs (1)
    <BLANKLINE>
    - `a, x`
      - `tests/a.py`
        - [L7](tests/a.py#L7)
    <BLANKLINE>
    ## Tests with no statement (1)
    <BLANKLINE>
    These name no statement. Unit tests carry none by design.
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
        f"{n['statements']} statements and {n['tests']} tests: {n['untested']} uncovered, and {n['loose']} tests with no statement.", "",
    ]
    if v.stated:
        out += [f"## Statements ({len(v.stated)})", "", v.coverage(), ""]
        for depth, i, p, orphan in v.tree():
            pad = "  " * depth
            out.append(f"{pad}- {'✘' if i in v.uncovered else '✔'} **{', '.join(p.tags)}:** {p.text} {to(p.span)} _{p.layer}_" + " · no parent statement" * orphan + (f" **uncovered: {v.uncovered[i]}**" if i in v.uncovered else ""))
            out += items(v.tests.get(i, []), pad + "  ")
        out.append("")
    if v.orphans:
        out += [f"## {ORPHANS} ({len(v.orphans)})", ""]
        for i in v.orphans:
            out += [f"- `{i.replace('/', ', ')}`", *items(v.tests[i], "  ")]
        out.append("")
    if v.loose:
        out += [f"## Tests with no statement ({len(v.loose)})", "", LOOSE_NOTE, "", *items(v.loose), ""]
    return "\n".join(out)


def blobs(top: str, names: list[str]) -> list[bytes | None]:
    r"""The bytes of each `REV:PATH`, None where git has none, read by one git process.

    >>> blobs(".", ["HEAD:no/such/file"])
    [None]
    """
    if not names:
        return []
    # shortcut: a path with a newline in it breaks the batch's line protocol, pass -z when a repo has one
    raw = subprocess.run(["git", "-C", top, "cat-file", "--batch"], input="\n".join(names).encode() + b"\n", check=True, capture_output=True).stdout
    out, at = [], 0
    for _ in names:
        end = raw.index(b"\n", at)
        head = raw[at:end].split()
        if head[-1] == b"missing":
            out.append(None)
            at = end + 1
        else:  # "<oid> <type> <size>", the bytes, a newline
            size = int(head[-1])
            out.append(raw[end + 1 : end + 1 + size])
            at = end + 2 + size
    return out


def read_repo(top: str, sha: str | None) -> dict[str, str]:
    """Text of each file with a marker or readable tests: at commit `sha`, or as on disk, new files included."""
    where = ["-e", "req:", sha] if sha else ["--untracked", "-e", "req:"]
    grep = subprocess.run(["git", "-C", top, "grep", "-zlI", *where], capture_output=True, text=True)
    if grep.returncode > 1:  # 1 is "no match"
        sys.exit(grep.stderr)
    marked = {name.removeprefix(f"{sha}:") for name in grep.stdout.split("\0")[:-1]}
    listing = ["ls-tree", "-rz", "--name-only", sha] if sha else ["ls-files", "-coz", "--exclude-standard"]
    named = {p for p in git("-C", top, *listing).split("\0") if is_code(p)}
    paths = sorted(marked | named)
    if sha:
        data = blobs(top, [f"{sha}:{p}" for p in paths])
    else:  # git still lists a file deleted on disk
        data = [f.read_bytes() if (f := Path(top, p)).is_file() else None for p in paths]
    return {p: d.decode("utf-8", "replace") for p, d in zip(paths, data) if d is not None}


def survey(top: str, sha: str | None, docs_root: str, listings: list[Path]) -> tuple[View, Cases]:
    """The repo's view and its tests' cases, with a warning for each marker or list that is off."""
    files = read_repo(top, sha)
    found, loose = [], []
    stated: dict[str, Statement] = {}
    for path, text in files.items():
        warn_malformed(path, text, docs_root)
        for i, p in stated_in(path, text, docs_root):
            if i in stated:  # the same tags, or tags that differ only by a space and a hyphen
                was = stated[i].span
                print(f"warning: {i} is stated twice, at {was[0]}:{was[1]} and {path}:{p.span[1]}; the page shows the second", file=sys.stderr)
            stated[i] = p
        here = spans(path, text)
        found += here
        if is_code(path):
            loose += untagged(path, text, {s[2] for _, s in here})
    cases: Cases = {}
    for listing in listings:
        new = collected(listing.read_text(encoding="utf-8"), top)
        cases |= new
        if not new or {path for path, _ in new} - files.keys():
            print(f"warning: {listing} lists no tests, or files not in the repo", file=sys.stderr)
    return View(found, loose, stated), cases


def main() -> None:
    ap = argparse.ArgumentParser(description="List every tagged statement with its tests.")
    kind = ap.add_mutually_exclusive_group(required=True)
    kind.add_argument("--html", action="store_true", help="a page of the pushed commit, linked to GitHub; needs --repo-url")
    kind.add_argument("--md", action="store_true", help="a Markdown file of the working files, linked to them")
    ap.add_argument("--repo-url", help="https://github.com/OWNER/REPO")
    ap.add_argument("--docs-root", type=lambda d: d.strip("/"), default="docs", help="the folder whose docs hold the statements")
    ap.add_argument("--tests", type=Path, action="append", default=[], help="a framework's list of tests, to show parametrized cases; repeatable")
    ap.add_argument("--out", type=Path, help="default: .vmodel-view/index.html, or vmodel.md in the repo root")
    a = ap.parse_args()
    if a.html and not a.repo_url:
        ap.error("--html needs --repo-url")
    top = git("rev-parse", "--show-toplevel").strip()
    sha = git("rev-parse", "HEAD").strip() if a.html else None
    if sha and not git("branch", "-r", "--contains", sha).strip():
        print(f"warning: {sha[:7]} is on no remote branch, so its links will 404 until it is pushed", file=sys.stderr)
    mine = Path(top, "vmodel.md")
    if a.md and not a.out and mine.is_file() and not mine.read_text(encoding="utf-8", errors="replace").startswith("# V-model view of"):
        ap.error("vmodel.md exists and this script did not write it; pass --out to name another file")
    view, cases = survey(top, sha, a.docs_root, a.tests)
    out = a.out or (Path(".vmodel-view/index.html") if sha else Path(top, "vmodel.md"))
    if sha:
        text = page(view, cases, a.repo_url, git("branch", "--show-current").strip() or sha[:7], sha)
    else:
        up = os.path.relpath(top, out.resolve().parent)
        text = markdown(view, cases, Path(top).name, "" if up == "." else up + "/")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    n = view.counts
    print(f"{out}: {n['statements']} statements, {n['untested']} uncovered, {n['loose']} tests with no statement")


if __name__ == "__main__":
    main()
