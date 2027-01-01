# Claims Policy: What This Repository Must Not Say

This page fixes the wording for status and quality claims in `README.md`,
`docs/`, release notes, issues, and pull request descriptions. It exists because
earlier docs implied a stronger guarantee than the recorded CI runs provide.

## CI and `main`

`pull_request` workflows run on every PR, and `push` runs on `main` are live as
well. `.github/ci-carrier.yml` declares `phase: steady`, and the quality gate
accepts a merge only when three hard conditions hold: `main`'s tree equals the
green PR head tree, the most recently merged PR has a `pull_request` OK run, and
the `push` run for `main`'s tip succeeded. `bench` and `release-freeze-gates`
remain skipped on ordinary PRs (`workflow_dispatch`, or `run-benchmarks` label
for release-freeze-gates).

**Do not write:**

- "`main` is protected by GitHub CI."
- "Every push to `main` is CI-verified."
- "All GitHub Actions triggers are dead."
- "CI does not run in this repository."
- "`quality` only runs when a label is added."

**Write instead:**

- "`pull_request` and `push` runs are live; the steady gate checks main tree,
  merged-PR PR run, and the main-tip push run."
- "Check the run's `event` field (Actions tab or `gh run list`) before claiming a
  workflow is alive or dead."
- "State which jobs actually ran: `bench` and `release-freeze-gates` are skipped
  on ordinary PRs."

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
as "the default branch is green and every gate passed," but `bench` and
`release-freeze-gates` do not run on ordinary PRs — let alone every commit on
`main`. That is the same misreading this policy exists to prevent.

If a badge is added, restrict it to a version or license badge:

- A version badge must match `pyproject.toml` and `ace-lite --version`; update it
  with the release, or do not add it.
- A license badge must match the repository's actual license file.
- Do not add "build passing", "CI", "tests", coverage, or download badges. They
  imply a verification or distribution channel this repository does not provide.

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
| `main` is CI-protected | The steady gate checks main tree, merged-PR PR run, and main-tip push run |
| `quality` needs a label to run | `quality` runs on every PR; `bench` and `release-freeze-gates` are skipped on ordinary PRs |
| A green CI badge means `main` is safe | Skipped jobs and badge scope do not cover every gate; omit the CI badge |
| `plan-quick` is the full planner | `plan-quick` is a shortlist; use `plan` for a source plan |
| Benchmarks prove we are best | Benchmarks are internal regression signals |
| Memory is on by default | Memory is opt-in and defaults to `none` |

When a claim cannot be backed by a command, a test, or a linked run, delete the
claim instead of softening it.
