---
name: vmodel-view
description: Use when the user wants to see every requirement of a repo, not just a branch's changes, e.g. "vmodel view", "list the requirements", "show the req markers by layer", "which requirements have no test". Lists the `req:` markers of each V-model layer as topics, each with a link to its doc and the names of its tests, each link landing on its lines: an HTML page published as a claude.ai artifact in a cloud session, or a local `vmodel.md` in a checkout. For a branch's or PR's doc and test changes, use vmodel-diff.
---

# V-model view page

`vmodel_view.py` lists every tagged statement of the docs and every older
`req:` marker (`devpowers:vmodel`), with the tests that name it. It imports the marker parser from the `vmodel-diff` skill, so keep the
two folders side by side. It writes one of two formats:

| | `--html` | `--md` |
|---|---|---|
| Use in | a cloud session (`CLAUDE_CODE_REMOTE=true`) | a checkout on the user's machine |
| Delivered as | a claude.ai artifact | `vmodel.md` in the repo root |
| Reads | the pushed commit at HEAD | the working files, uncommitted ones included |
| Links open | GitHub, lines highlighted | the file in the editor, lines selected |

The user's own choice of format wins over the table.

## Steps

1. For `--html`, check HEAD is pushed: the links name its commit, and 404
   until GitHub has it. The script warns when it is on no remote branch.

2. Write the page. The output is generated and never committed: add
   `.vmodel-view/` and `vmodel.md` to `.git/info/exclude` if they are not
   there.

   ```bash
   uv run --no-project --with networkx python vmodel_view.py --html --repo-url https://github.com/OWNER/REPO
   uv run --no-project --with networkx python vmodel_view.py --md
   ```

   - No `uv`: `python3 vmodel_view.py ...`, same arguments, with `networkx`
     installed.
   - Pass `--docs-root DIR` when the docs root is not `docs`.
   - To show parametrized cases, first have each test framework the repo uses
     list its tests, on the files the page reads, with the project's own command and
     dependencies installed. Listing loads the test files but runs no test.
     Then add `--tests FILE` per list. If a list fails, build without it: only
     its cases are missing.

     ```bash
     mkdir -p .vmodel-view
     # pytest, from the repo root
     uv run pytest --collect-only -q > .vmodel-view/pytest.txt
     # Playwright
     npx playwright test --list --reporter=json > .vmodel-view/playwright.json
     # Vitest, from its package folder
     npx vitest list --json --includeTaskLocation > "$(git rev-parse --show-toplevel)/.vmodel-view/vitest.json"
     ```

     Another framework: add its name pattern to `TEST` and its list format to
     `collected`, each with a doctest, when a repo first needs it.

3. For `--html`, publish it with the claude-artifacts `publish_files` tool, the file
   `.vmodel-view/index.html` served as `index.html`: title
   `REPO vmodel view`, icon `list`. To refresh it, rebuild and pass the
   artifact's `slug` and live `base_version`, so the link stays the same.

4. Reply with the link, or the path of `vmodel.md`, and the script's one line: how many
   promises and topics, how many are uncovered, and how many tests have no
   topic. Pass on any warning it prints, such as a promise stated twice.

## How the page behaves

- One section per layer, the first folder of the ID: requirements, user
  guide, architecture, designs, then any other.
- **Doc link:** opens the Markdown source with the statement highlighted, from
  its marker to the next marker or heading.
- An older marker is a topic, not one requirement: the names of its tests, listed under
  it by file, are what it promises. A promise no test covers does not show.
- **Test link:** highlights from the marker to the test's name. A marker above
  a group, a loop or a file's imports lists every test there, up to the next
  marker, each linked to its own line.
- Names come from pytest and Jest, Vitest or Playwright tests; any other test
  shows its marker's line number.
- A parametrized test is one line: its name is the promise, `${...}`
  included. With `--tests`, its cases are listed under it, folded in the HTML.
- **uncovered** marks an ID that no test file names (by path, as in
  `vmodel-diff`). A marker in other source is still linked, but is support,
  not proof.
- Two sections close the page: IDs that a test names and no doc defines, and
  **Tests with no topic**, by file. Unit tests are there by design, since they
  carry no ID; an acceptance or system test there is missing its marker.
- **Promises:** each tagged statement of a doc, `- **tag 1, tag 2:** text`, is
  one (`devpowers:vmodel`, "Statements and tags"). They open the page as a tree:
  each sits under the promise whose tags start its own, or says **no
  parent promise** when it has none and is below the top layer: fine for a
  technical rule, but check for a mistyped tag. Older
  `<!-- req: slug -->` markers follow, as topics.
- In HTML, promises are grouped under their first two tags, headed by the
  highest layer that states one (`Requirements: hooks, schedule`); the header of the
  group or section on screen stays at the top while scrolling.
- HTML only: the tag filter suggests the existing tags that contain what is
  typed; pick several to keep the rows that have them all. An old ID's tags are
  its path parts.
- HTML only: the text search matches any text of a row;
  **Only uncovered** keeps the ✘ promises and the topics no test names.
- **✔ / ✘:** a promise with others below it is covered when they all are; any
  other, when a test names it. So one gap marks everything above it ✘, and
  nothing below. A test names a parent only when it proves the parent directly,
  as a browser journey does.
- HTML links are fixed to the commit, so later pushes do not shift the lines;
  a private repo's need a GitHub login.
- Markdown links are relative with `#L9-L25`, which VS Code reads as a
  selection. Edits shift the lines: run `--md` again.
