"""Validate the checked-in corpus and generate static data for GitHub Pages."""
import difflib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/data"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8")


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def parse(raw):
    _, header, body = raw.split("---\n", 2)
    fields = {}
    for key in ("id", "title", "source_url"):
        value = re.search(rf"^{key}: (.+)$", header, re.M).group(1)
        fields[key] = json.loads(value) if value.startswith('"') else value
    return fields, body.lstrip("\n")


def history():
    entries = {}
    for row in git("log", "--first-parent", "--format=@%H %cs", "--name-only",
                   "--diff-merges=first-parent", "--", "laws").splitlines():
        if row.startswith("@"):
            sha, date = row[1:].split()
        elif re.fullmatch(r"laws/[a-z]+/[A-Za-z0-9]+\.md", row):
            entries.setdefault(row, []).append([sha, date])
    for path, versions in entries.items():
        changes = []
        old = []
        for sha, date in reversed(versions):
            tree = git("ls-tree", sha, "--", path)
            new = parse(git("show", f"{sha}:{path}"))[1].splitlines() if tree else []
            matcher = difflib.SequenceMatcher(None, old, new)
            rows = [[i + 1, j + 1, old[i:k], new[j:l]]
                    for code, i, k, j, l in matcher.get_opcodes() if code != "equal"]
            changes.append({"sha": sha, "date": date, "rows": rows})
            old = new
        write(OUT / "history" / f"{Path(path).stem}.json", list(reversed(changes)))
    return [{"id": Path(path).stem, "path": path, "revisions": len(v)}
            for path, v in sorted(entries.items())]


def main():
    meta = json.loads((ROOT / "metadata.json").read_text(encoding="utf-8"))
    laws = []
    for path in sorted((ROOT / "laws").rglob("*.md")):
        fields, body = parse(path.read_text(encoding="utf-8"))
        url = urlsplit(fields["source_url"])
        if (fields["id"] != path.stem or not fields["title"] or not body
                or url.netloc != "pref.tochigi.g-reiki.net" or url.scheme != "https"):
            raise ValueError(f"Invalid entry: {path}")
        laws.append(dict(id=fields["id"], title=fields["title"], url=fields["source_url"],
                         path=path.relative_to(ROOT).as_posix(), text=body))
    expected = meta["total_laws"]
    if meta.get("partial") or len(laws) != expected or len({law["id"] for law in laws}) != expected or not laws:
        raise SystemExit(f"Invalid corpus: {len(laws)} / {expected}")
    write(OUT / "laws.json", dict(as_of_date=meta["as_of_date"], expected=expected, laws=laws))
    write(OUT / "history.json", history())
    print(f"Built {len(laws)} laws")


if __name__ == "__main__":
    main()
