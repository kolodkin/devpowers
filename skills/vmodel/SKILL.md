---
name: vmodel
description: Use when a change alters behavior, before writing its doc, test or code; when adding or changing a test; when adding or editing a doc of record; and when reviewing a change. The generic V-model method - a project's own `vmodel` skill extends it with its layers, paths and commands.
---

# V-model

Every behavior has a statement in a doc of record, proved by a test that names
the statement's ID (at implementation, a test beside the module) or by the tests
of the statements below it (see "Which statements get a test"). A change walks
down the docs, writing the failing tests, then up the tests. When a plan
splits the work into tasks, each task follows this skill.

```
 down: statement, then a failing test          up: run the tests

 Requirements     statement ............................ acceptance test
  Architecture       statement ..................... system test
   Design               statement .............. integration test
    Implementation         docstring ....... unit test
                                    code
```

Each dotted line is one pairing: by ID above implementation, by file name at
implementation. A statement with others below it may be proved through them.

## Project skill

This skill is the method. A project extends it with its own skill, by
convention `.claude/skills/vmodel/SKILL.md`, which names this one
(`devpowers:vmodel`) and holds only what is particular to the project:

- the layer table: each layer's doc of record and "Proved in" location;
- the docs root, and its layout where it differs from "Docs layout";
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

## Docs layout

Two decisions shape the layout:

- **It grows on demand.** A topic starts as one page and splits only when it
  must. **Why:** the simplest layout that still reads well is the one people
  keep up to date; folders made ahead of need stay half empty.
- **Topic over layer.** Pages follow topics, not layers. **Why:** a reader
  comes for a topic and wants its requirement, rule and mechanism together;
  the tags already link the layers, so folders need not.

The layers stay as the table above has them; only their pages change. A
topic's requirements are one part of its docs, and
architecture and design share the other, its spec: architecture is the rule,
design is the mechanism. A topic grows through three stages, with `docs/` as the
docs root. A project skill may change the layout.

**1. One page.** Every topic starts here. Above the `## Spec` heading is
requirements; under it, spec.

```md
# Export

You can download the current result as CSV. <!-- req: export, csv -->

## Spec

Rows are streamed, never held whole. <!-- req: export, csv, streaming -->
```

**2. Two pages.** Split when the spec outgrows the page: past about 500 lines,
or when a reader of the requirements must scroll past mechanics to find them.

```
docs/export.md         requirements
docs/export_spec.md    spec
```

**3. A folder.** Split when the spec has about three parts of its own, or
passes 500 lines itself. The page named after its folder is the requirements,
for the whole topic; every other page in the folder is a spec.

```
docs/export/
  export.md            requirements
  csv.md               spec
  xls.md               spec
```

Then the same rules again: a part that grows enough gets its own folder,
`export/csv/csv.md`, with its specs beside it.

- **The numbers are hints.** The writer decides when to split; a page that
  still reads well stays whole.
- **A move changes no ID.** Tags do not depend on a page's path, so no test
  changes.
- **A published user guide starts split**: its pages are the requirements, in
  a folder of their own, since users read them.
- **Docs for contributors** live in `docs/contributor/`.
- **Implementation** is the module's docstring or leading comment.

## Statements and tags

A statement above implementation is a sentence, bullet or table row in its doc
of record. A hidden marker in it gives its tags.

```md
- You can download the current result as CSV. <!-- req: export, csv -->
```

The rendered page shows only the sentence; the marker shows in the source, in a
diff and in `vmodel-view`, which lists the statement by its sentence.

- **Each statement is a promise, not a topic**: one claim a test can pass or
  fail. "Hooks run on a schedule" names a topic; "A saved hook runs within 5
  seconds of its interval" is a promise. A marker on a heading, or on a
  paragraph that covers several behaviors, marks a topic: split it, one marker
  per claim.
- **The writer places the marker**, anywhere in the bullet, paragraph or
  table row it marks, or on a line of its own directly above. At the very
  start of a line of text, Markdown stops formatting that line.
- **The tags are the ID**: at least two, lowercase, from general to specific,
  and unique across the docs. Never reword tags a test names.
- **Add a short description only when the sentence does not work as a row of
  `vmodel-view`**: a table row, a long statement, or two markers in one
  paragraph. It follows the tags, `<!-- req: hooks, limits, cpu: 10 s of CPU -->`.
  A few words: it is a label that can drift, and the sentence is what a test
  proves.
- **A lower statement keeps its parent's tags and adds its own**, so the tags
  are the only link between layers:

  ```
  Requirements   export, csv: download the result as CSV
  Architecture   export, csv, streaming: rows are streamed
  Design         export, csv, streaming, batch: read 1,000 rows at a time
  ```

- **A statement may start at any layer.** With no parent, it stands on its
  own there; do not invent a requirement for it.
- **The layer is never part of the tags.** The page tells requirements from
  spec (see "Docs layout"); in a spec, a rule is architecture and a mechanism
  is design.
- **Tags do not follow the page's headings.** Headings order the prose; moving
  or renaming one changes no ID.
- **The statement reads whole without its marker**: a full sentence a reader
  of the rendered page understands. Prose without a marker explains: context,
  the why, an example.
- **Guideline: if a test could prove a sentence, consider giving it a
  marker.** Without one, it never shows up as unproved. The writer decides;
  unmarked prose is never an error.

A test names the statement in a comment directly above the test or group, in
the language's comment syntax: `req:` and the tags exactly as the doc writes
them, one statement a line:

```py
# req: export, csv
def test_csv_download():
```

The statement comes from the doc, not from the test: write it first. A `req:` line
outside the layer's "Proved in" location is support, not proof.

## Which statements get a test

**Test the last statement of each branch. Test a parent only when the whole is
more than its parts.** A parent is a statement whose tags start those of others;
the last of a branch has none below it.

- **The last of a branch must have a test**, at whatever layer it sits. A
  requirement that nothing spells out further needs its own acceptance test.
- **A parent's own test is a judgment, not a rule.** Write one when every part
  could pass and the whole still fail, such as parts wired together wrongly: one
  journey is enough. Skip it when it would repeat the tests below: "a script is
  limited" is just its CPU, memory and time limits.
- **A parent is proved when everything below it is.** If it promises more than
  the statements below add up to, state the missing part; do not rely on the
  parent.
- **A test names a parent's ID only when it proves the parent directly.**

A project's checker may ask for more, such as a test for every ID; then follow
the checker.

## Tests on two layers

A test has one layer, unless the project skill names a pair of layers that
share tests. A shared test lives in the higher layer's location and names
both IDs. When such a test already walks the lower statement, add that
statement's tags on a `req:` line of their own; do not write a second test for it.

Two layers is the limit: a test naming IDs from three layers is doing too
much — split it.

A unit test names no ID.

## Steps

1. **Name the entry layer: the highest one the change touches.** Anything a
   user calls, runs, sees or configures (a command, a screen, an error, a
   default, a public API signature): requirements. Topology, a data model, a
   wire contract, the security model: architecture. How internal components
   work together: design. Logic inside one module: implementation.
2. **Go down, one layer at a time, from the entry to implementation.** At
   each layer above implementation:
   - write or edit the statement in its doc of record;
   - if it settles a non-trivial choice (one solution or technology over
     another), add or update its why (see "Where a decision goes");
   - give it tags, starting with its parent's if it has one, or keep its
     existing ones. How fine a statement is, is a judgment: write one per
     behavior a reader would call a separate promise. Test an edge case of one
     behavior under the same ID, or at a lower layer;
   - if the statement is the last of its branch, or a parent worth its own test
     (see "Which statements get a test"), write a test that names the ID and
     fails now. A changed number or default is a changed statement: its test
     asserts the new value. The failing test may be an existing one whose
     assertion changes.

   At implementation: edit the module's docstring or leading comment and the
   test beside the module; no ID, no `req:` line.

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

The statement a change edits gets its tags in that change, and any test that
proves it directly names them. A new page or test file is tagged in the change
that adds it. A project with a checker may go further and fail any untagged page or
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
3. **Links, both ways.** Every statement above implementation has tags, and
   every last one of a branch a test that names it; every ID a test names
   exists in a doc. A parent with no test of its own is not a finding, unless
   its parts could pass while the whole fails.
4. **Promises.** Each marker marks one claim a test can pass or fail, not a
   topic: no marker on a heading or on a paragraph of several behaviors.

Also suggest, never require, a marker for plain prose in the diff that a
test could prove (see "Statements and tags").

Fix what fails: move a statement or test to its layer, cut the repeat and
keep the higher one, add the missing ID or test, fix the
`req:` line that names nothing, or split a topic into one marker per claim.

## Where a decision goes

A design decision (why this solution or technology) carries no ID: it explains
a statement, and no test proves it. It sits beside what it explains, on that
page, at that page's layer: a Why heading at whatever level the page's
structure calls for, or an inline **Why:** paragraph. A choice that spans
several pages sits on the page that states its rule; the others link to it.

## Writing a doc

A page describes current behavior, in the present tense: no history, no
proposals. Copy the shape of the nearest page, and
end with the `shortify` checklist on the pages you touched.

**IMPORTANT: one fact, one layer.** State a fact once, at the highest layer
it belongs to: what a user can observe goes in Requirements. Lower layers
carry its tags and add only their own detail: the rule in Architecture, the
mechanism in Design. A sentence repeated across layers is a bug.

## Writing a test

Put a test in the lowest layer that can observe the behavior, and start from
the nearest existing test file: it shows the call shapes and fixtures.
