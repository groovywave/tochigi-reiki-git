"""Command-line interface for tochigi-reiki-git."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urljoin

from .fetcher import DEFAULT_BASE_URL, PoliteFetcher, load_index_cache
from .git_ops import commit_snapshot, ensure_git_repo, stage_snapshot_files
from .markdown import render_law_markdown
from .parser import IndexEntry, ParsedLaw, parse_law_html

CATEGORY_LABELS: dict[str, str] = {
    "jorei": "条例",
    "kisoku": "規則",
    "kunrei": "訓令",
    "kitei": "規程",
    "kokuji": "告示",
    "kokoku": "公告",
    "other": "その他",
}


def _law_relpath(category: str, law_id: str) -> Path:
    return Path("laws") / category / f"{law_id}.md"


def _load_metadata(root: Path) -> dict[str, object]:
    meta_path = root / "metadata.json"
    if not meta_path.exists():
        return {}
    return json.loads(meta_path.read_text(encoding="utf-8"))


def _write_metadata(
    root: Path,
    *,
    as_of_date: str | None,
    as_of_date_jp: str | None,
    source_url: str,
    total_laws: int,
    partial: bool,
) -> None:
    payload = {
        "as_of_date": as_of_date,
        "as_of_date_jp": as_of_date_jp,
        "source_url": source_url,
        "total_laws": total_laws,
        "partial": partial,
    }
    (root / "metadata.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _write_index_markdown(root: Path, laws: list[ParsedLaw]) -> None:
    grouped: dict[str, list[ParsedLaw]] = {}
    for law in laws:
        grouped.setdefault(law.category, []).append(law)

    lines = [
        "# 栃木県例規一覧",
        "",
        f"収録件数: {len(laws)}件",
        "",
    ]
    ordered_categories = [
        c for c in ("jorei", "kisoku", "kunrei", "kitei", "kokuji", "kokoku", "other") if c in grouped
    ]
    for cat in ordered_categories:
        items = sorted(
            grouped[cat],
            key=lambda x: (x.enactment_date or "0000-00-00", x.law_id),
        )
        label = CATEGORY_LABELS.get(cat, cat)
        lines.append(f"## {label} ({len(items)}件)")
        lines.append("")
        lines.append("| 制定日 | 種別番号 | 例規名称 |")
        lines.append("| --- | --- | --- |")
        for law in items:
            rel = _law_relpath(law.category, law.law_id).as_posix()
            title_escaped = law.title.replace("|", "\\|")
            num_escaped = law.number.replace("|", "\\|")
            date_str = law.enactment_date or law.enactment_date_jp
            lines.append(f"| {date_str} | {num_escaped} | [{title_escaped}]({rel}) |")
        lines.append("")

    (root / "INDEX.md").write_text("\n".join(lines), encoding="utf-8")


def _prune_removed_laws(root: Path, kept_relpaths: set[Path]) -> int:
    laws_dir = root / "laws"
    if not laws_dir.exists():
        return 0
    removed = 0
    for md_file in sorted(laws_dir.rglob("*.md")):
        rel = md_file.relative_to(root)
        if rel not in kept_relpaths:
            md_file.unlink()
            removed += 1
    # Clean up empty category directories
    for sub in sorted(laws_dir.iterdir()):
        if sub.is_dir() and not any(sub.iterdir()):
            sub.rmdir()
    return removed


def cmd_status(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    local_meta = _load_metadata(root)
    fetcher = PoliteFetcher(
        base_url=args.base_url,
        cache_dir=root / ".cache",
        delay=args.delay,
    )
    remote_iso, remote_jp = fetcher.fetch_as_of_date()
    print(f"Remote 内容現在: {remote_jp} ({remote_iso})")
    if local_meta:
        print(
            f"Local  内容現在: {local_meta.get('as_of_date_jp')} ({local_meta.get('as_of_date')})"
        )
        up_to_date = (
            remote_iso is not None
            and local_meta.get("as_of_date") == remote_iso
            and not local_meta.get("partial", False)
        )
        print(f"Status: {'up-to-date' if up_to_date else 'update-available'}")
    else:
        print("Local  内容現在: (not synced yet)")
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    cache_dir = root / ".cache"
    fetcher = PoliteFetcher(
        base_url=args.base_url,
        cache_dir=cache_dir,
        delay=args.delay,
    )

    is_partial = bool(args.kana or args.limit)
    local_meta = _load_metadata(root)

    if not args.force and not is_partial:
        remote_iso, remote_jp = fetcher.fetch_as_of_date()
        if (
            remote_iso
            and local_meta.get("as_of_date") == remote_iso
            and not local_meta.get("partial", False)
        ):
            print(f"Already up to date (内容現在: {remote_jp} / {remote_iso}). Use --force to re-sync.")
            return 0

    kana_filter = (
        {k.strip() for k in args.kana.split(",") if k.strip()} if args.kana else None
    )
    as_of_iso, as_of_jp, entries = fetcher.fetch_index(kana_filter=kana_filter)
    if args.limit is not None:
        entries = entries[: args.limit]

    print(
        f"Syncing {len(entries)} laws (内容現在: {as_of_jp} / {as_of_iso})...",
        file=sys.stderr,
    )

    parsed_laws: list[ParsedLaw] = []
    kept_relpaths: set[Path] = set()

    for idx, entry in enumerate(entries, start=1):
        print(
            f"[{idx}/{len(entries)}] {entry.law_id} {entry.title}",
            file=sys.stderr,
        )
        html = fetcher.fetch_law_html(entry, use_cache=args.use_cache)
        law = parse_law_html(html, entry.law_id, entry.url)
        md = render_law_markdown(
            law,
            include_revise_records=args.include_revise_records,
        )
        relpath = _law_relpath(law.category, law.law_id)
        out_path = root / relpath
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        kept_relpaths.add(relpath)
        parsed_laws.append(law)

    if not is_partial and not args.no_prune:
        removed = _prune_removed_laws(root, kept_relpaths)
        if removed:
            print(f"Removed {removed} repealed/deleted laws.", file=sys.stderr)

    source_menu = urljoin(fetcher.base_url, "reiki_menu.html")
    _write_index_markdown(root, parsed_laws)
    _write_metadata(
        root,
        as_of_date=as_of_iso,
        as_of_date_jp=as_of_jp,
        source_url=source_menu,
        total_laws=len(parsed_laws),
        partial=is_partial,
    )

    if args.commit:
        ensure_git_repo(root)
        stage_snapshot_files(root, ["laws", "INDEX.md", "metadata.json"])
        commit_hash = commit_snapshot(
            root,
            as_of_date=as_of_iso,
            as_of_date_jp=as_of_jp,
            source_url=source_menu,
            total_laws=len(parsed_laws),
            use_as_of_date=not args.use_current_date,
        )
        if commit_hash:
            print(f"Committed snapshot: {commit_hash}")
        else:
            print("No changes to commit.")

    print(f"Done: {len(parsed_laws)} laws written to {root / 'laws'}")
    return 0


def cmd_convert(args: argparse.Namespace) -> int:
    """Re-render Markdown files from cached HTML without network access."""
    root = Path(args.root).resolve()
    cache_dir = root / ".cache"
    prev_meta = _load_metadata(root)
    as_of_iso, as_of_jp, entries, index_partial = load_index_cache(cache_dir)

    parsed_laws: list[ParsedLaw] = []
    kept_relpaths: set[Path] = set()
    missing = 0
    for entry in entries:
        html_path = cache_dir / "html" / f"{entry.law_id}.html"
        if not html_path.exists():
            missing += 1
            continue
        html = html_path.read_text(encoding="utf-8")
        law = parse_law_html(html, entry.law_id, entry.url)
        md = render_law_markdown(
            law,
            include_revise_records=args.include_revise_records,
        )
        relpath = _law_relpath(law.category, law.law_id)
        out_path = root / relpath
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        kept_relpaths.add(relpath)
        parsed_laws.append(law)

    is_partial = index_partial or (missing > 0) or bool(prev_meta.get("partial", False))
    _write_index_markdown(root, parsed_laws)
    _write_metadata(
        root,
        as_of_date=as_of_iso,
        as_of_date_jp=as_of_jp,
        source_url=urljoin(args.base_url, "reiki_menu.html"),
        total_laws=len(parsed_laws),
        partial=is_partial,
    )
    print(f"Converted {len(parsed_laws)} cached laws (missing cache: {missing}).")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    """Verify byte-for-byte determinism between cached HTML and generated laws/*.md."""
    root = Path(args.root).resolve()
    cache_dir = root / ".cache"
    _, _, entries, _ = load_index_cache(cache_dir)

    checked = 0
    mismatches: list[str] = []
    for entry in entries:
        html_path = cache_dir / "html" / f"{entry.law_id}.html"
        if not html_path.exists():
            continue
        html = html_path.read_text(encoding="utf-8")
        law = parse_law_html(html, entry.law_id, entry.url)
        expected = render_law_markdown(
            law,
            include_revise_records=args.include_revise_records,
        )
        relpath = _law_relpath(law.category, law.law_id)
        actual_path = root / relpath
        if not actual_path.exists():
            mismatches.append(f"MISSING: {relpath}")
            continue
        actual = actual_path.read_text(encoding="utf-8")
        if actual != expected:
            mismatches.append(f"DIFF: {relpath}")
        checked += 1

    if mismatches:
        print(f"Verification FAILED ({len(mismatches)} issues out of {checked} checked):", file=sys.stderr)
        for m in mismatches[:20]:
            print(f"  {m}", file=sys.stderr)
        return 1

    print(f"Verification PASSED: {checked} files match byte-for-byte.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--root",
        default=argparse.SUPPRESS,
        help="Target repository root directory (default: current directory)",
    )
    common.add_argument(
        "--base-url",
        default=argparse.SUPPRESS,
        help=f"Base URL of Reiki-Base site (default: {DEFAULT_BASE_URL})",
    )
    common.add_argument(
        "--delay",
        type=float,
        default=argparse.SUPPRESS,
        help="Seconds to wait between HTTP requests (default: 1.0)",
    )

    parser = argparse.ArgumentParser(
        prog="tochigi-reiki",
        description="Convert Tochigi Prefecture Reikishu (g-reiki.net) into a Git-tracked Markdown repository.",
    )
    parser.add_argument(
        "--root",
        default=".",
        help="Target repository root directory (default: current directory)",
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help=f"Base URL of Reiki-Base site (default: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Seconds to wait between HTTP requests (default: 1.0)",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser(
        "status",
        parents=[common],
        help="Check remote 内容現在 date vs local metadata.json",
    )
    p_status.set_defaults(func=cmd_status)

    p_sync = sub.add_parser(
        "sync",
        parents=[common],
        help="Fetch ordinances from g-reiki.net and render Markdown",
    )
    p_sync.add_argument("--force", action="store_true", help="Re-sync even if 内容現在 has not changed")
    p_sync.add_argument("--use-cache", action="store_true", help="Reuse cached .cache/html/*.html if present")
    p_sync.add_argument("--kana", help="Comma-separated kana keys to fetch (e.g. 'a,i') for partial testing")
    p_sync.add_argument("--limit", type=int, help="Maximum number of ordinances to fetch (for testing)")
    p_sync.add_argument("--no-prune", action="store_true", help="Do not delete removed ordinances from laws/")
    p_sync.add_argument(
        "--include-revise-records",
        action="store_true",
        help="Include Gyosei inline revise_record annotations like (令元条例22・一部改正)",
    )
    p_sync.add_argument("--commit", action="store_true", help="Stage and create a Git commit for the snapshot")
    p_sync.add_argument(
        "--use-current-date",
        action="store_true",
        help="Use current wall-clock time instead of 内容現在 date for Git commit timestamp",
    )
    p_sync.set_defaults(func=cmd_sync)

    p_convert = sub.add_parser(
        "convert",
        parents=[common],
        help="Re-render Markdown from .cache/html without network access",
    )
    p_convert.add_argument("--include-revise-records", action="store_true")
    p_convert.set_defaults(func=cmd_convert)

    p_verify = sub.add_parser(
        "verify",
        parents=[common],
        help="Verify byte-for-byte determinism against .cache/html",
    )
    p_verify.add_argument("--include-revise-records", action="store_true")
    p_verify.set_defaults(func=cmd_verify)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
