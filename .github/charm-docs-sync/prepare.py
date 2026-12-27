#!/usr/bin/env python3
"""Prepare upstream charm changes for the charm-docs-sync agentic workflow.

Reads charm-docs-sync.yaml, clones each enabled charm repository, and writes a
manifest of the commits between each charm's recorded `ref` and the head of its
branch. It also lists open sync PRs. When there is nothing new to document, it
writes a `noop` safe output so the agent never starts.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

CONFIG = Path(os.environ.get("CHARM_SYNC_CONFIG", "charm-docs-sync.yaml"))
OUT = Path(os.environ.get("CHARM_SYNC_DIR", "/tmp/gh-aw/charm-sync"))
LABEL = os.environ.get("CHARM_SYNC_LABEL", "charm-docs-sync")
TITLE_PREFIX = os.environ.get("CHARM_SYNC_TITLE_PREFIX", "[charm-docs-sync]")
REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "")

# Paths that never need documentation, hidden from the per-commit file lists.
NOISE_PREFIXES = (
    "tests/",
    ".github/",
    "lib/charms/",
    ".apm/",
    ".agents/",
    "spread/",
)
NOISE_FILES = {
    "uv.lock",
    "apm.yml",
    "apm.lock.yaml",
    "tox.ini",
    "pyproject.toml",
    "spread.yaml",
    "concierge-juju4.yaml",
    ".gitignore",
    "renovate.json",
}
MAX_FILES_PER_COMMIT = 20


def run(*args, cwd=None, check=True):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"{' '.join(args)} failed: {result.stderr.strip()}")
    return result


def load_yaml(text):
    try:
        import yaml  # type: ignore

        return yaml.safe_load(text)
    except ImportError:
        # GitHub-hosted Ubuntu runners ship mikefarah/yq.
        result = subprocess.run(
            ["yq", "-o=json", "."], input=text, capture_output=True, text=True, check=True
        )
        return json.loads(result.stdout)


def is_noise(path):
    return path in NOISE_FILES or path.startswith(NOISE_PREFIXES)


def commit_files(repo_dir, sha):
    names = run("git", "show", "--format=", "--name-only", sha, cwd=repo_dir).stdout.split()
    relevant = [n for n in names if not is_noise(n)]
    return relevant, len(names) - len(relevant)


def inspect_charm(name, spec):
    repo = spec["repo"]
    branch = spec.get("branch") or "main"
    ref = spec.get("ref")
    entry = {
        "name": name,
        "repo": repo,
        "branch": branch,
        "ref": ref,
        "docs": spec.get("docs") or [],
        "clone": str(OUT / "repos" / name),
        "head": None,
        "commits": [],
        "error": None,
    }
    if not ref:
        entry["error"] = "No `ref` recorded; set it to the commit the docs match."
        return entry

    clone = Path(entry["clone"])
    run(
        "git", "clone", "--quiet", "--no-tags", "--branch", branch,
        f"https://github.com/{repo}.git", str(clone),
    )
    entry["head"] = run("git", "rev-parse", "HEAD", cwd=clone).stdout.strip()

    if run("git", "cat-file", "-e", f"{ref}^{{commit}}", cwd=clone, check=False).returncode:
        entry["error"] = f"Recorded ref {ref} does not exist in {repo}."
        return entry
    if run("git", "merge-base", "--is-ancestor", ref, "HEAD", cwd=clone, check=False).returncode:
        entry["error"] = f"Recorded ref {ref} is not an ancestor of {branch}."
        return entry

    log = run(
        "git", "log", "--first-parent", "--reverse", "--date=short",
        "--format=%H%x09%ad%x09%s", f"{ref}..HEAD", cwd=clone,
    ).stdout.splitlines()
    for line in log:
        sha, date, subject = line.split("\t", 2)
        files, hidden = commit_files(clone, sha)
        entry["commits"].append({
            "sha": sha,
            "date": date,
            "subject": subject,
            "files": files[:MAX_FILES_PER_COMMIT],
            "more_files": max(0, len(files) - MAX_FILES_PER_COMMIT),
            "hidden_files": hidden,
        })
    return entry


def open_sync_prs():
    if not REPOSITORY:
        return []
    result = run(
        "gh", "pr", "list", "--repo", REPOSITORY, "--state", "open", "--label", LABEL,
        "--json", "number,title,headRefName,url,createdAt", "--limit", "50",
        check=False,
    )
    if result.returncode:
        print(f"::warning::Could not list open sync PRs: {result.stderr.strip()}")
        return []
    prs = [p for p in json.loads(result.stdout) if p["title"].startswith(TITLE_PREFIX)]
    return sorted(prs, key=lambda p: p["createdAt"], reverse=True)


def refs_in_pr(pr):
    # Read the PR's config with git rather than the API: gh-aw's integrity
    # proxy can deny file contents fetched at non-default refs.
    scratch = OUT / "pr-config"
    if not scratch.exists():
        run("git", "init", "--quiet", "--bare", str(scratch))
    fetched = run(
        "git", "fetch", "--quiet", "--depth", "1", f"https://github.com/{REPOSITORY}.git",
        f"refs/heads/{pr['headRefName']}", cwd=scratch, check=False,
    )
    if fetched.returncode:
        return {}
    result = run("git", "show", f"FETCH_HEAD:{CONFIG.as_posix()}", cwd=scratch, check=False)
    if result.returncode:
        return {}
    data = load_yaml(result.stdout) or {}
    return {name: (spec or {}).get("ref") for name, spec in (data.get("charms") or {}).items()}


def write_summary(manifest):
    lines = ["# Upstream charm changes", ""]
    for charm in manifest["charms"]:
        lines.append(f"## {charm['name']} ({charm['repo']})")
        lines.append("")
        if charm["error"]:
            lines += [f"ERROR: {charm['error']}", ""]
            continue
        lines.append(f"- Recorded ref: `{charm['ref']}`")
        lines.append(f"- Branch head: `{charm['head']}`")
        lines.append(f"- Clone: `{charm['clone']}`")
        lines.append(f"- Docs: {', '.join(f'`{d}`' for d in charm['docs'])}")
        lines.append(f"- New commits on the first-parent history: {len(charm['commits'])}")
        lines.append("")
        for c in charm["commits"]:
            lines.append(f"### `{c['sha'][:7]}` {c['date']} {c['subject']}")
            shown = ", ".join(f"`{f}`" for f in c["files"]) or "(none)"
            extra = []
            if c["more_files"]:
                extra.append(f"{c['more_files']} more")
            if c["hidden_files"]:
                extra.append(f"{c['hidden_files']} test/CI/lock files hidden")
            lines.append(f"Files: {shown}" + (f" ({'; '.join(extra)})" if extra else ""))
            lines.append("")
    if manifest["disabled"]:
        lines += ["## Disabled charms (not synced)", ""]
        lines += [f"- {name}" for name in manifest["disabled"]]
        lines.append("")
    lines += ["## Open sync PRs", ""]
    lines += [f"- #{p['number']} {p['title']} ({p['headRefName']})" for p in manifest["open_prs"]]
    if not manifest["open_prs"]:
        lines.append("- None")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n")


def noop(message):
    print(f"Skipping the agent: {message}")
    outputs = os.environ.get("GH_AW_SAFE_OUTPUTS")
    if not outputs and os.environ.get("RUNNER_TEMP"):
        # gh-aw exposes this path as a step output only; the agent harness
        # reads it before starting the engine and skips the run on a noop.
        outputs = os.path.join(os.environ["RUNNER_TEMP"], "gh-aw", "safeoutputs", "outputs.jsonl")
    if outputs:
        Path(outputs).parent.mkdir(parents=True, exist_ok=True)
        with open(outputs, "a") as fh:
            fh.write(json.dumps({"type": "noop", "message": message}) + "\n")


def main():
    config = load_yaml(CONFIG.read_text()) or {}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "repos").mkdir(exist_ok=True)

    charms, disabled = [], []
    for name, spec in (config.get("charms") or {}).items():
        if not spec.get("enabled", True):
            disabled.append(name)
            continue
        charms.append(inspect_charm(name, spec))

    manifest = {
        "config": CONFIG.as_posix(),
        "shared_docs": config.get("shared_docs") or [],
        "charms": charms,
        "disabled": disabled,
        "open_prs": open_sync_prs(),
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    write_summary(manifest)
    print((OUT / "summary.md").read_text())

    for charm in charms:
        if charm["error"]:
            print(f"::warning::{charm['name']}: {charm['error']}")

    pending = [c for c in charms if c["commits"]]
    if not pending:
        if any(c["error"] for c in charms):
            raise RuntimeError("No charm could be synced; fix the errors above in the config.")
        noop("Every enabled charm is already synced to the head of its branch.")
        return
    if manifest["open_prs"]:
        newest = manifest["open_prs"][0]
        pr_refs = refs_in_pr(newest)
        if pr_refs and all(pr_refs.get(c["name"]) == c["head"] for c in pending):
            noop(f"Open PR #{newest['number']} already covers the latest upstream commits.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print(f"::error::{exc}")
        sys.exit(1)
