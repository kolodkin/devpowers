---
name: vmodel-view
description: Use when the user wants to see every requirement of a repo, not just a branch's changes, e.g. "vmodel view", "list the requirements", "show the req markers by layer", "which requirements have no test". Lists every tagged statement of the docs as a tree, marked covered or not, and every older `req:` marker by layer, each with a link to its doc and the names of its tests, each link landing on its lines: an HTML page published as a claude.ai artifact in a cloud session, or a local `vmodel.md` in a checkout. For a branch's or PR's doc and test changes, use vmodel-diff.
---

# V-model view page

`vmodel_view.py` lists every tagged statement of the docs and every older
`req:` marker (`devpowers:vmodel`), with the tests that name it. It imports the
parsers from the `vmodel-diff` skill, so keep the two folders side by side. It
writes one of two formats:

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
     list its tests, on the files the page reads, with the project's own
     command and dependencies installed. Listing loads the test files but runs no test.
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

3. For `--html`, publish it with the claude-artifacts `publish_files` tool,
   the file `.vmodel-view/index.html` served as `index.html`: title
   `REPO vmodel view`, icon `list`. To refresh it, rebuild and pass the
   artifact's `slug` and live `base_version`, so the link stays the same.

4. Reply with the link, or the path of `vmodel.md`, and the script's one
   line: how many promises and topics, how many are uncovered, and how many
   tests have no topic. Pass on any warning it prints, such as a promise stated twice.

## How the page behaves

Promises, the tagged statements of the docs (`devpowers:vmodel`, "Statements
and tags"), open the page:

- A tree: each promise sits under the one whose tags start its own.
- Each shows its marker's short description, or without one the statement
  itself.
- **✔ / ✘:** a promise with others below it is covered when they all are; any
  other, when a test file names it. One gap marks everything above it ✘, and
  nothing below; each ✘ says why.
- **no parent promise:** it has none and is below the top layer. Fine for a
  technical rule, but check for a mistyped tag.
- In HTML, they are grouped under their first two tags, headed by the highest
  layer that states one (`Requirements: hooks, schedule`).

Older `<!-- req: slug -->` markers follow, as topics:

- One section per layer, the first folder of the ID: requirements, user
  guide, architecture, designs, then any other.
- A topic is not one requirement: the names of its tests, listed under it by
  file, are what it promises.
- **uncovered** marks a topic no test file names.

For both:

- **Doc link:** opens the Markdown source with the statement highlighted.
- **Test link:** highlights from the marker to the test's name. A marker above
  a group, a loop or a file's imports lists every test there, up to the next
  marker, each linked to its own line.
- Names come from pytest and Jest, Vitest or Playwright tests; any other test
  shows its marker's line number.
- A parametrized test is one line, `${...}` included. With `--tests`, its
  cases are listed under it, folded in the HTML.
- A marker outside a test file (by path, as in `vmodel-diff`) is linked, but
  is support, not proof.
- Two sections close the page: IDs that a test names and no doc defines, and
  **Tests with no topic**, by file. Unit tests are there by design, since they
  carry no ID; an acceptance or system test there is missing its marker.

HTML only:

- The tag filter suggests the existing tags that contain what is typed; pick
  several to keep the rows that have them all. A topic's tags are its path
  parts.
- The text search matches any text of a row; **Only uncovered** keeps the ✘
  promises and the uncovered topics.
- The header of the group or section on screen stays at the top.
- Links are fixed to the commit, so later pushes do not shift the lines; a
  private repo's need a GitHub login.

Markdown links are relative with `#L9-L25`, which VS Code reads as a
selection. Edits shift the lines: run `--md` again.
