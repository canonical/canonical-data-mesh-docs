---
name: Charm docs sync
description: >-
  Weekly check of the charm repositories these docs cover. Opens one PR that updates
  the docs for user-facing charm changes and moves the refs in charm-docs-sync.yaml,
  closing any older sync PR it supersedes.
on:
  schedule: weekly on monday
  workflow_dispatch:
  # TEMPORARY test trigger: revert this commit before merging.
  pull_request:
    branches: [main]
    types: [opened, synchronize, reopened]
  activation-context: current
permissions:
  contents: read
  pull-requests: read
  copilot-requests: write
engine:
  id: copilot
  model: sonnet
strict: true
timeout-minutes: 45
network:
  allowed: []
tools:
  github:
    mode: gh-proxy
    toolsets: [repos, pull_requests]
    min-integrity: approved
    allowed-repos:
      - canonical/canonical-data-mesh-docs
      - canonical/superset-k8s-operator
      - canonical/datahub-k8s-operator
      - canonical/datahub-mcp-k8s-operator
      - canonical/airbyte-k8s-operator
      - canonical/trino-k8s-operator
      - canonical/ranger-k8s-operator
  bash: [git, gh, python3, cat, ls, find, grep, head, tail, wc, jq, sed, sort, uniq, diff]
skills:
  - canonical/copilot-collections/skills/documentation-verify@main
  - canonical/copilot-collections/skills/documentation-style@main
  - canonical/copilot-collections/skills/documentation-diataxis@main
  - canonical/copilot-collections/skills/documentation-structure@main
steps:
  - name: Prepare upstream charm changes
    run: python3 .github/charm-docs-sync/prepare.py
    env:
      GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}
safe-outputs:
  create-pull-request:
    title-prefix: "[charm-docs-sync] "
    labels: [charm-docs-sync, documentation]
    base-branch: docs-update-agent # TEMPORARY: test PRs target this branch; revert to main before merging.
    allowed-files:
      - "docs/**"
      - charm-docs-sync.yaml
    fallback-as-issue: false
  close-pull-request:
    target: "*"
    required-labels: [charm-docs-sync]
    required-title-prefix: "[charm-docs-sync] "
    max: 10
---

# Sync the docs with upstream charm changes

This repository holds the Canonical Data Mesh documentation. Each charm it documents
has an entry in `charm-docs-sync.yaml` whose `ref` is the latest upstream commit that
the docs fully reflect. Your job is to review what changed upstream since each `ref`,
update the docs where users are affected, move each `ref` forward, and open one PR.

## Inputs

A setup step already did the deterministic work:

- `/tmp/gh-aw/charm-sync/summary.md`: per charm, the recorded `ref`, the branch
  `head`, the docs paths it maps to, and every new first-parent commit with its
  non-test files.
- `/tmp/gh-aw/charm-sync/manifest.json`: the same data as JSON, plus `shared_docs`
  (solution-level pages) and `open_prs` (open sync PRs, newest first).
- `/tmp/gh-aw/charm-sync/repos/<charm>/`: a full clone of each enabled charm. Use
  `git -C <clone> show <sha>`, `git -C <clone> diff <ref> <head> -- <path>` and
  `git -C <clone> show <head>:<path>` to inspect changes. There is no network access
  from the shell; for upstream PR descriptions, use `gh pr view <number> --repo <repo>`.

Only charms listed in the manifest are in scope. Charms under `disabled` have draft
docs: never edit their pages or their entries in `charm-docs-sync.yaml`.

## Rules for the docs

Read `docs/contribute/index.md` first and follow it. In particular:

- Configuration options, actions, and integration endpoints are never duplicated in
  these docs; they are published on each charm's Charmhub page. A change that only
  adds or renames an option needs no edit unless an existing page names it, or the
  option enables a workflow that a how-to should explain.
- MyST Markdown, Diátaxis placement, sentence-case headings, imperative mood, no `$`
  prompts in code blocks, `<UPPERCASE>` placeholders.
- Match the tone, structure and level of detail of the surrounding pages. Prefer
  updating an existing page over adding a new one. If you add a page, add it to the
  relevant `index.md` toctree.
- State only what the charm code, README, Terraform modules or tests show. Never
  invent commands, channels, revisions or option values.

## Working in the shell

- Before you edit or commit anything, create the PR branch from the current checkout:
  `git checkout -b charm-docs-sync/${{ github.run_id }}`. Never commit on the branch
  that was checked out for you: `create_pull_request` diffs your branch against it, so
  commits made there are lost.
- Commit only files under `docs/` and `charm-docs-sync.yaml`, then pass
  `charm-docs-sync/${{ github.run_id }}` as the `branch` of `create_pull_request`.
- Use `git -C <dir>` instead of `cd <dir> && ...`. Only the commands in the bash
  allowlist run; there is no `pip`, `rm`, `make` or network access, so don't try to
  build the docs or install packages. CI builds and lints the PR.

## Steps

1. For each charm with new commits, classify every commit:
   - **User-facing**: new or changed features, deployment steps, channels, tracks,
     bases or supported Juju versions, integrations and their behaviour, Terraform
     modules, observability (dashboards, panels, alert rules, metrics, logs), security
     behaviour, upgrade steps, renamed or removed functionality, and fixes that
     invalidate something the docs currently say.
   - **No docs impact**: tests, CI, linting, refactors, vendored library bumps,
     dependency or CVE bumps that don't change supported versions, and APM or
     agent tooling.
2. For each user-facing commit, find the pages it affects (start with the charm's
   `docs` paths, then `shared_docs`) and check whether the docs already reflect it;
   people sometimes update the docs by hand. Edit only what is missing, stale or
   wrong.
3. If you edited any page, review your own changes before opening the PR, using
   `git diff` to scope each review to the pages you touched:
   - `documentation-verify`: check every claim you added or changed against the
     charm source. The source of truth is the charm clones under
     `/tmp/gh-aw/charm-sync/repos/`, not this repository.
   - `documentation-style`: check your wording against the Canonical style guide.
     The MyST syntax guide can't be fetched (no network); follow the existing pages.
   - `documentation-diataxis` and `documentation-structure`: only when you added a
     page or moved content between sections.

   Fix what these reviews find in the lines you changed. Don't restyle text you
   didn't otherwise need to touch. Put anything you couldn't resolve under
   **Needs human review** in the PR body.
4. In `charm-docs-sync.yaml`, set `ref` to the manifest `head` for every charm that
   has no `error`. Don't change anything else in that file. Leave a charm's `ref`
   unchanged if it has an `error`.
5. Commit your changes on `charm-docs-sync/${{ github.run_id }}`, then call
   `create_pull_request` once with that `branch`, even when no page needed an edit, so
   the refs still move forward. Use the title `Sync docs with charm changes up to <YYYY-MM-DD>`
   (today's date) and a body with:
   - A table with one row per charm: old ref, new ref (short SHAs) and a compare link
     `https://github.com/<repo>/compare/<old>...<new>`.
   - **Docs changes**: for each edited page, what changed and the upstream commit or
     PR that caused it.
   - **Reviewed with no docs impact**: one line per commit or group of commits.
   - **Needs human review**: anything you were unsure about, any charm `error` from
     the manifest, and user-facing changes you could not document with confidence.
   - If `open_prs` is not empty: `Supersedes #<number>` for each one.
   - The repository PR checklist at the end:
     ```
     - [ ] Have you updated `CHANGELOG.md` with relevant non-documentation file changes?
     - [x] Have you updated the documentation for this change?
     ```
6. For every PR in `open_prs`, call `close_pull_request` with that `pull_request_number`,
   with `depends-on` set to the `output_id` returned by `create_pull_request`, and the
   comment: "Superseded by a newer charm docs sync, which covers these upstream
   changes and any newer ones:
   ${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}".
   This way an older PR is only closed once its replacement exists.

If you cannot finish (for example, every charm has an `error`), call `noop` with the
reason instead of opening a PR.
