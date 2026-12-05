---
name: vmodel
description: Use when a change alters behavior, before writing its doc, test or code; when adding or changing a test; when adding or editing a doc of record; and when reviewing a change. The generic V-model method - a project's own `vmodel` skill extends it with its layers, paths and commands.
---

# V-model

Every behavior has a statement in a doc of record, and a test that names the
statement's ID (at implementation, a test beside the module). A change walks down the
docs, writing a failing test at each layer, then up the tests. When a plan
splits the work into tasks, each task follows this skill.

```
 down: statement, then a failing test          up: run the tests

 Requirements     statement ............................ acceptance test
  Architecture       statement ..................... system test
   Design               statement .............. integration test
    Implementation         docstring ....... unit test
                                    code
```

Each dotted line is one pairing: an ID above implementation, the file name at
implementation.

## Project skill

This skill is the method. A project extends it with its own skill, by
convention `.claude/skills/vmodel/SKILL.md`, which names this one
(`devpowers:vmodel`) and holds only what is particular to the project:

- the layer table: each layer's doc of record and "Proved in" location;
- where the docs live, if not the recommended layout;
- its split band, if not 500 to 1000 lines;
- which layers share tests, if any;
- entry-layer examples for step 1;
- the commands for step 4, and the checker if there is one;
- house style for docs and tests, usually by naming the skills that own it.

Load both. Where they differ, the project skill wins. With no project skill,
find where the repo keeps docs and tests, fill the layer table from that, and
tell the user the mapping before using it.

## Layers

| Doc layer | Test layer | Doc of record states | A test covers |
|---|---|---|---|
| Requirements | Acceptance | what a user or operator calls, runs, sees or configures; for an app, this can be a user guide | a journey through the public interface, end to end |
| Architecture | System | the architecture: topology, deployment modes, data model, wire contracts, security model, limits | the system through its real interfaces (HTTP, CLI, protocol), on each supported backend |
| Design | Integration | a design inside the system: how components work together | several internal modules driven together |
| Implementation | Unit | one module's logic, in its docstring or leading comment | the module, from the test file beside it, no ID |

A project may merge or drop a layer; its table says so. Docs for
contributors (testing, debugging, release) sit outside the V: no IDs, no
tests.

## Recommended docs layout

Docs are grouped by scope: the project, or a module. Every scope's pages sit
flat in `docs/`, named after the scope; a layer split out of a scope's page
takes a suffix (see "Grow the docs; split late"). A project skill may change
the layout.

```
docs/
  project.md                      project scope: cross-module statements, a link per module
  <module>.md                     the module's layers that have not split out
  <module>-req.md                 requirements, once split out
  <module>-arch.md                architecture, once split out
  <module>-design.md              design, once split out
  contributor/                    outside the V: testing, debugging, technical debt, release
<module>/
  <source files>                  Implementation: its docstring or leading comment
```

## Grow the docs; split late

Layers are kinds of statement, not files. Every scope, module or project,
grows the same way, by line count (`wc -l`):

- **Under 500 lines:** keep the file as it is.
- **500 to 1000 lines:** the user decides whether to split the file or
  reconcile it (cut repeats, condense). Give your advice in one line with the
  reason, then wait for their answer.
- **Over 1000 lines:** split.

A scope starts as one page, `<scope>.md`, holding its layers as sections. A
split moves one layer out, into `<scope>-req.md`, `<scope>-arch.md` or
`<scope>-design.md`; the layers left behind stay in `<scope>.md`. No order is
fixed: move the layer that makes the cleanest cut, usually the largest. Each
scope splits on its own, so one module may keep a single page while another
has all three layers apart. When every layer has split out, `<scope>.md`
keeps only links to them. A layer page past the band splits by topic:
`<scope>-<layer>-<topic>.md`.

A published layer, such as a user guide, splits out from the start, at any
size: a published page holds no other layer.

The project's requirements link to a module's requirements, wherever they
sit, once or several times.

**IMPORTANT: a statement that spans modules goes up a scope**, to the lowest
one that holds them all: a parent module, or the project.

A split changes the file path, so it changes IDs. Update the test markers in
the same change, as a mechanical rename. Never reword the slug itself.

## Markers

An ID is the page's path from the repo root without `.md` and without any
`docs/` folder, then a kebab-case slug: `docs/export.md` gives `export/`, and
`docs/export-req.md` gives `export-req/`. The doc defines
it on the line above the statement, writing only the slug, since the page
gives the prefix:

```md
<!-- in docs/export.md: export/csv-download -->
<!-- req: csv-download -->
A user can download the current result as CSV.
```

A test names the full ID in a comment directly above the test or group, in
the language's comment syntax; several IDs of one layer are comma-separated,
and each layer takes its own line:

```py
# req: export/csv-download
def test_csv_download():
```

The marker's keyword names the statement's layer, so layers can share a
page with no layer headings: `req:` for a requirement, `arch:` for
architecture (a rule), `design:` for design (a mechanism). The test's tag
uses the same keyword as the statement's marker:

```md
<!-- arch: csv-utf8 -->
Every export is UTF-8 with a header row.
```

```py
# arch: export/csv-utf8
def test_csv_is_utf8():
```

Never reword a slug a test names. A marker outside the layer's "Proved in"
location is support, not proof.

## Tests on two layers

A test has one layer, unless the project skill names a pair of layers that
share tests. A shared test lives in the higher layer's location and names
both IDs. When such a test already walks the lower statement, add that
statement's ID to its marker; do not write a second test for it.

Two layers is the limit: a test naming IDs from three layers is doing too
much — split it.

A unit test names no ID.

## Steps

1. **Name the entry layer: the highest one the change touches.** Anything a
   user calls, runs, sees or configures (a command, a screen, an error, a
   default, a public API signature): requirements. Topology, a data model, a wire
   contract, the security model: architecture. How internal components
   work together: design. Logic inside one module: implementation.
2. **Go down, one layer at a time, from the entry to implementation.** At
   each layer above implementation:
   - write or edit the statement in its doc of record;
   - if it settles a non-trivial choice (one solution or technology over
     another), add or update its why (see "Where a decision goes");
   - give it an ID, or keep its existing one. How fine an ID is, is a
     judgment: give one per behavior a reader would call a separate promise.
     Test an edge case of one behavior under the same ID, or at a lower
     layer;
   - write a test that names the ID and fails now. A changed number or
     default is a changed statement: its test asserts the new value. The
     failing test may be an existing one whose assertion changes.

   At implementation: edit the module's docstring or leading comment and the
   test beside the module; no ID, no marker.

   For a layer the change does not alter, write one line: `Skipping <layer>:
   <why>.`
3. **Build.** Write the code that makes the tests pass.
4. **Go up.** Run every layer's tests, lowest first: the touched test files
   as a quick check, then each full suite, including the top layer's when
   untouched, since a change below can break a journey. Then the project's
   checker, if it has one. Independent suites run side by side.
5. **A failure goes back down the V to where it started.** Read the failing
   test's paired statement first: is the statement wrong, or the code? A
   failure seen at one layer often starts lower. The layer where it starts is
   the one whose statement and test were missing, so walk step 2 at that
   layer:
   - state the behavior there;
   - write the test at that layer that fails for the cause, and see it fail;
   - fix the code there, then go up again from that layer.

   A test that passes on retry ("flaky") still has a cause; never retry or skip
   it away.

## Tagging grows with changes

The statement a change edits gets its ID in that change, and so does the test
that proves it. A new page or test file gets its ID in the change that adds
it. A project with a checker may go further and fail any untagged page or
test file; its skill says so.

## Not covered

A pure refactor, a comment, or a docs wording fix that changes no behavior
skips the steps above; the doc and test rules still apply.

## Reviewing a change

Audit the docs and tests the diff touches; do not walk the steps again.
Check four things:

1. **Layers.** Each statement sits at the layer whose doc of record fits it
   (see "Layers"), and each test sits in its layer's "Proved in" location.
2. **Dedup.** One fact, one layer: no statement repeated across or within
   layers, and no two tests proving the same ID the same way.
3. **Links, both ways.** Every statement above implementation has an ID and
   a test that names it; every ID a test names exists in a doc.
4. **Scope and size.** No statement that spans modules in a module's file,
   no file over 1000 lines, and a user decision on any file of 500 to 1000
   lines (see "Grow the docs; split late").

Fix what fails: move a statement or test to its layer, cut the repeat and
link up to the kept one, add the missing ID or test, fix the dangling
marker, move a statement up a scope, or split the file.

## Where a decision goes

A design decision (why this solution or technology) carries no ID: it explains
a statement, and no test proves it. It sits beside what it explains, on that
page, at that page's layer: a Why heading at whatever level the page's
structure calls for, or an inline **Why:** paragraph. A choice that spans
several pages sits on the page that states its rule; the others link to it.

## Writing a doc

A statement belongs to one layer, named by its marker's keyword. Write in the present tense, describing current
behavior: no history, no proposals. Copy the shape of the nearest page, and
end with the `shortify` checklist on the pages you touched.

**IMPORTANT: one fact, one layer.** State a fact once, at the highest layer
it belongs to: what a user can observe goes in Requirements. Lower layers link up to
it and add only their own detail: the rule in Architecture, the mechanism in
Design. A sentence repeated across layers is a bug.

## Writing a test

Put a test in the lowest layer that can observe the behavior, and start from
the nearest existing test file: it shows the call shapes and fixtures.
