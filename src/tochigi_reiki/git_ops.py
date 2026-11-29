"""Git repository operations for Tochigi Prefecture Reikishu snapshots."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DiffStats:
    added: int
    modified: int
    deleted: int


def _run_git(
    repo_dir: Path,
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        ["git", *args],
        cwd=str(repo_dir),
        env=merged_env,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=check,
    )


def ensure_git_repo(repo_dir: Path) -> bool:
    """Ensure repo_dir is a git repository. Returns True if newly initialized."""
    check = _run_git(repo_dir, ["rev-parse", "--is-inside-work-tree"], check=False)
    if check.returncode == 0 and check.stdout.strip() == "true":
        return False
    _run_git(repo_dir, ["init", "-b", "main"])
    return True


def stage_snapshot_files(repo_dir: Path, paths: list[str]) -> None:
    existing = [p for p in paths if (repo_dir / p).exists()]
    # Use -A for tracked deletions as well
    if existing:
        _run_git(repo_dir, ["add", "-A", "--", *existing])


def get_staged_law_diff_stats(repo_dir: Path) -> DiffStats:
    res = _run_git(
        repo_dir,
        ["diff", "--cached", "--name-status", "--", "laws"],
        check=False,
    )
    added = modified = deleted = 0
    for line in res.stdout.splitlines():
        if not line.strip():
            continue
        status = line.split("\t", 1)[0]
        if status.startswith("A"):
            added += 1
        elif status.startswith("D"):
            deleted += 1
        else:
            modified += 1
    return DiffStats(added=added, modified=modified, deleted=deleted)


def has_staged_changes(repo_dir: Path) -> bool:
    res = _run_git(repo_dir, ["diff", "--cached", "--quiet"], check=False)
    return res.returncode != 0


def commit_snapshot(
    repo_dir: Path,
    *,
    as_of_date: str | None,
    as_of_date_jp: str | None,
    source_url: str,
    total_laws: int,
    use_as_of_date: bool = True,
) -> str | None:
    """Create a structured Git commit for the current staged snapshot.

    Returns the short commit hash, or None if there were no staged changes.
    """
    if not has_staged_changes(repo_dir):
        return None

    stats = get_staged_law_diff_stats(repo_dir)
    date_label = (
        f"{as_of_date} / {as_of_date_jp}"
        if (as_of_date and as_of_date_jp)
        else (as_of_date or as_of_date_jp or "snapshot")
    )

    lines = [
        f"Update Tochigi Reikishu ({date_label})",
        "",
        f"Added: {stats.added}, Modified: {stats.modified}, Deleted: {stats.deleted}",
        "",
    ]
    if as_of_date:
        lines.append(f"As-Of: {as_of_date}")
    if as_of_date_jp:
        lines.append(f"As-Of-Jp: {as_of_date_jp}")
    lines.append(f"Source: {source_url}")
    lines.append(f"Total-Laws: {total_laws}")
    message = "\n".join(lines) + "\n"

    env: dict[str, str] = {}
    if use_as_of_date and as_of_date:
        ts = f"{as_of_date}T00:00:00+09:00"
        env["GIT_AUTHOR_DATE"] = ts
        env["GIT_COMMITTER_DATE"] = ts

    _run_git(repo_dir, ["commit", "-m", message], env=env)
    rev = _run_git(repo_dir, ["rev-parse", "--short", "HEAD"])
    return rev.stdout.strip()
