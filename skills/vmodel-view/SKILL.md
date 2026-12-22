---
name: vmodel-view
description: Use when the user wants to see every requirement of a repo, not just a branch's changes, e.g. "vmodel view", "list the requirements", "show the req markers by layer", "which requirements have no test". Builds one HTML page listing the `req:` markers of each V-model layer as topics, each with a link to its doc and the names of its tests, linked to GitHub with the lines highlighted, and publishes it as a claude.ai artifact. For a branch's or PR's doc and test changes, use vmodel-diff.
---

# V-model view page

`vmodel_view.py` lists every `req:` marker (`devpowers:vmodel`) at HEAD,
grouped by layer, and fills `template.html` (both beside this file). It
imports the marker parser from the `vmodel-diff` skill, so keep the two
folders side by side.

## Steps

1. Check HEAD is pushed: the links name its commit, and 404 until GitHub has
   it. The script warns when it is on no remote branch.

2. Write the page. `.vmodel-view/` is a scratch folder: add `.vmodel-view/` to
   `.git/info/exclude` if it is not there, and never commit it.

   ```bash
   python3 vmodel_view.py --repo-url https://github.com/OWNER/REPO \
     --out .vmodel-view/index.html
   ```

   - Pass `--docs-root DIR` when the docs root is not `docs`.
   - To show parametrized cases, first have each test framework the repo uses
     list its tests, on a clean tree, with the project's own command and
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

3. Publish it with the claude-artifacts `publish_files` tool, the file
   `.vmodel-view/index.html` served as `index.html`: title
   `REPO vmodel view`, icon `list`. To refresh it, rebuild and pass the
   artifact's `slug` and live `base_version`, so the link stays the same.

4. Reply with the link and one line: how many topics and tests, how
   many topics have no test, and how many tests have no topic.

## How the page behaves

- One section per layer, the first folder of the ID: requirements, user
  guide, architecture, designs, then any other.
- **Doc link:** opens the raw Markdown with the statement highlighted, from
  its marker to the next marker or heading.
- An ID is a topic, not one requirement: the names of its tests, listed under
  it by file, are what it promises. A promise no test covers does not show.
- **Test link:** highlights from the marker to the test's name. A marker above
  a group, a loop or a file's imports lists every test there, up to the next
  marker, each linked to its own line.
- Names come from pytest and Jest, Vitest or Playwright tests; any other test
  shows its marker's line number.
- A parametrized test is one line: its name is the promise, `${...}`
  included. With `--tests`, its cases fold open under it.
- **no test** marks an ID that no test file names (by path, as in
  `vmodel-diff`). A marker in other source is still linked, but is support,
  not proof.
- Two sections close the page: IDs that a test names and no doc defines, and
  **Tests with no topic**, by file. Unit tests are there by design, since they
  carry no ID; an acceptance or system test there is missing its marker.
- The filter box matches IDs, test names, file paths and `no test`.
- Links are fixed to the commit, so later pushes do not shift the lines. A
  private repo's links need a GitHub login.
