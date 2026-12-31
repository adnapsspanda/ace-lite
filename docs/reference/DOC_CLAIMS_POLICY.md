# Claims Policy: What This Repository Must Not Say

This page fixes the wording for status and quality claims in `README.md`,
`docs/`, release notes, issues, and pull request descriptions. It exists because
earlier docs implied a stronger CI guarantee than this fork actually provides.

## CI and `main`

The `pull_request` trigger works on this fork, so a change that went through a PR
was verified by CI there. The `push` trigger declared in
`.github/workflows/ci.yml` does not run on this fork, so pushes to `main` are not
independently verified.

**Do not write:**

- "`main` is protected by GitHub CI."
- "Every push to `main` is CI-verified."
- "All GitHub Actions triggers are dead."
- "CI does not run in this repository."

**Write instead:**

- "Every change merged into `main` was verified by CI on its pull request."
- "`pull_request` workflows run on this fork; `push`-triggered workflows do not."
- "Check the run's `event` field (Actions tab or `gh run list`) before claiming a
  workflow is alive or dead."

The detailed evidence and the per-event gate rules belong in the maintainers'
CI trigger notes; this page only restates the public rule. Do not invent a
different CI story.

## Retrieval quality and benchmarks

Benchmark cases in this repository are project-specific regression signals. They
are useful for detecting a change in this engine; they are not a public
leaderboard.

**Do not write:**

- "ACE-Lite beats <other tool>."
- "State-of-the-art retrieval."
- "`plan-quick` produces a complete source plan."
- "The evidence list contains every relevant chunk."

**Write instead:**

- "On our internal benchmark cases, this change did not regress precision or
  recall."
- "`plan-quick` returns a ranked shortlist; `plan` runs the fuller pipeline."
- "Retrieval is heuristic and can miss or over-include chunks; verify before
  editing."

## Badges

Do not add a CI status badge to this README. A workflow badge is normally read
as "the default branch is green and protected," but on this fork the
`push`-triggered workflow does not run. Even when the badge is green from a
`pull_request` run, it does not mean every commit on `main` was checked. That is
the same misreading this policy exists to prevent.

If a badge is added, restrict it to a version or license badge:

- A version badge must match `pyproject.toml` and `ace-lite --version`; update it
  with the release, or do not add it.
- A license badge must match the repository's actual license file.
- Do not add "build passing", "CI", "tests", coverage, or download badges. They
  imply a verification or distribution channel this fork does not provide.

The absence of a CI badge is intentional, not an oversight.

## Versions and stability

- Do not claim a version that differs from `pyproject.toml` or
  `ace-lite --version`.
- Do not promise stable CLI flags or MCP payloads before 1.0.
- Do not describe memory or embeddings as on by default: memory defaults to
  `none` and embeddings are opt-in.

## Quick reference

| Do not write | Write instead |
| --- | --- |
| `main` is CI-protected | Changes merged to `main` were verified on their PRs |
| All CI triggers are broken | `pull_request` works; `push` does not run on this fork |
| A green CI badge means `main` is safe | A PR-run badge does not cover pushes; omit the CI badge |
| `plan-quick` is the full planner | `plan-quick` is a shortlist; use `plan` for a source plan |
| Benchmarks prove we are best | Benchmarks are internal regression signals |
| Memory is on by default | Memory is opt-in and defaults to `none` |

When a claim cannot be backed by a command, a test, or a linked run, delete the
claim instead of softening it.
