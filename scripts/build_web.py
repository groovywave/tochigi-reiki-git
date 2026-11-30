"""Build static public corpus; never modify source laws."""
import json
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1]
meta = json.loads((root / "metadata.json").read_text(encoding="utf-8"))
laws = []
for p in sorted((root / "laws").rglob("*.md")):
    raw = p.read_text(encoding="utf-8")
    def field(key):
        m = re.search(r"^" + key + r":\s*(.+)$", raw, re.M)
        return m.group(1).strip().strip('"').strip("'") if m else ""
    laws.append(dict(path=p.relative_to(root).as_posix(), title=field("title") or p.stem, url=field("source_url"), text=raw))
expected = meta["total_laws"]
if meta.get("partial") or len(laws) != expected or not laws:
    raise SystemExit(f"Incomplete corpus: {len(laws)} / {expected}")
out = root / "docs/data/laws.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(dict(as_of_date=meta["as_of_date"], expected=expected, laws=laws), ensure_ascii=False), encoding="utf-8")
print(f"Built {len(laws)} laws")
