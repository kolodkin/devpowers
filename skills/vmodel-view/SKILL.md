---
name: vmodel-view
description: Use when the user wants to see every requirement of a repo, not just a branch's changes, e.g. "vmodel view", "list the requirements", "show the req markers by layer", "which requirements have no test". Builds one HTML page listing the `req:` markers of each V-model layer, each linked to its doc and tests on GitHub with the lines highlighted, and publishes it as a claude.ai artifact. For a branch's or PR's doc and test changes, use vmodel-diff.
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

   Pass `--docs-root DIR` when the docs root is not `docs`.

3. Publish it with the claude-artifacts `publish_files` tool, the file
   `.vmodel-view/index.html` served as `index.html`: title
   `REPO vmodel view`, icon `list`. To refresh it, rebuild and pass the
   artifact's `slug` and live `base_version`, so the link stays the same.

4. Reply with the link and one line: how many requirements, and how many
   without a test.

## How the page behaves

- One section per layer, the first folder of the ID: requirements, user
  guide, architecture, designs, then any other.
- **Doc link:** opens the raw Markdown with the statement highlighted, from
  its marker to the next marker or heading.
- **Test links:** grouped by file, one per marker, highlighting the marker
  line only, since a test's end is per-language.
- **no test** marks an ID that no test file names (by path, as in
  `vmodel-diff`). A marker in other source is still linked, but is support,
  not proof.
- A last section lists IDs that a test names and no doc defines.
- The filter box matches IDs, file paths and `no test`.
- Links are fixed to the commit, so later pushes do not shift the lines. A
  private repo's links need a GitHub login.
