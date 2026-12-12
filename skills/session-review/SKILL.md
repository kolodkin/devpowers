---
name: session-review
description: Full review pass over the current branch — runs code-review, simplify, ponytail-review, vmodel, shortify and vmodel-diff in order. Use when the user asks for "session-review" or a full review of their change.
---

# session-review

Run every one of these skills, in order. Do not skip a step that is installed, even if it looks unneeded for this change; skip only one that is not installed, and say so; for `ponytail:ponytail-review`, link [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) to install it.

Scope: the current branch's diff against the default branch (e.g. `git diff origin/main...HEAD`) plus uncommitted changes. Pass any arguments the user gave to each one.

1. `code-review`
2. `simplify`
3. `ponytail:ponytail-review`
4. `devpowers:vmodel` — its "Reviewing a change" section
5. `devpowers:shortify`
6. `devpowers:vmodel-diff` — last, so its page shows the docs and tests after every fix

Apply each skill's fixes before the next. Report only at the end: each step's outcome, what was fixed, what was deferred and why, and the vmodel-diff link.
