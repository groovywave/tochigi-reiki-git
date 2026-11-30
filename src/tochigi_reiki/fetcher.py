"""Polite HTTP client and local cache for Tochigi Prefecture Reikishu."""

from __future__ import annotations

import json
import ssl
import sys
import time
from dataclasses import asdict
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener, urlopen

from .parser import (
    IndexEntry,
    parse_as_of_date,
    parse_kana_index_links,
    parse_kana_page_entries,
)

DEFAULT_BASE_URL = "https://pref.tochigi.g-reiki.net/tochigi/"
DEFAULT_USER_AGENT = "tochigi-reiki-git/0.1 (+https://pref.tochigi.g-reiki.net/tochigi/reiki_menu.html)"


def _is_official(url: str) -> bool:
    parsed = urlsplit(url)
    return parsed.scheme == "https" and parsed.netloc == "pref.tochigi.g-reiki.net"


class _OfficialRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _is_official(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _official_tls_opener():
    # The official IIS endpoint can negotiate a verified TLS 1.2 connection with
    # AES256-SHA256 when its ephemeral handshake signature is incompatible with OpenSSL.
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.set_ciphers("AES256-SHA256")
    return build_opener(HTTPSHandler(context=context), _OfficialRedirects())


class PoliteFetcher:
    """Rate-limited HTTP fetcher with retry and disk caching."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        cache_dir: Path,
        delay: float = 1.0,
        timeout: float = 30.0,
        retries: int = 3,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        self.base_url = base_url if base_url.endswith("/") else f"{base_url}/"
        self.cache_dir = cache_dir
        self.html_cache_dir = cache_dir / "html"
        self.delay = max(0.0, delay)
        self.timeout = timeout
        self.retries = max(1, retries)
        self.user_agent = user_agent
        self._last_request_at = 0.0
        self._official_opener = None

    def _sleep_if_needed(self) -> None:
        if self._last_request_at > 0 and self.delay > 0:
            elapsed = time.monotonic() - self._last_request_at
            remaining = self.delay - elapsed
            if remaining > 0:
                time.sleep(remaining)

    def _open(self, request: Request):
        if not _is_official(request.full_url):
            return urlopen(request, timeout=self.timeout)
        if self._official_opener is not None:
            return self._official_opener.open(request, timeout=self.timeout)
        try:
            return urlopen(request, timeout=self.timeout)
        except URLError as exc:
            if not isinstance(exc.reason, ssl.SSLError) or getattr(exc.reason, "reason", None) != "WRONG_SIGNATURE_TYPE":
                raise
        self._sleep_if_needed()
        self._last_request_at = time.monotonic()
        opener = _official_tls_opener()
        response = opener.open(request, timeout=self.timeout)
        self._official_opener = opener
        print("[info] using verified TLS compatibility for the official source", file=sys.stderr)
        return response

    def fetch_text(self, url: str) -> str:
        last_error: Exception | None = None
        for attempt in range(1, self.retries + 1):
            self._sleep_if_needed()
            req = Request(url, headers={"User-Agent": self.user_agent})
            self._last_request_at = time.monotonic()
            try:
                with self._open(req) as resp:
                    raw = resp.read()
                    return raw.decode("utf-8", errors="replace")
            except (HTTPError, URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if isinstance(exc, HTTPError) and exc.code == 404:
                    raise
                if attempt < self.retries:
                    backoff = min(30.0, (2 ** attempt) + self.delay)
                    print(
                        f"[warn] fetch failed ({attempt}/{self.retries}) for {url}: {exc}; retrying in {backoff:.1f}s",
                        file=sys.stderr,
                    )
                    time.sleep(backoff)
        assert last_error is not None
        raise last_error

    def fetch_as_of_date(self) -> tuple[str | None, str | None]:
        menu_url = urljoin(self.base_url, "reiki_menu.html")
        html = self.fetch_text(menu_url)
        return parse_as_of_date(html)

    def fetch_index(
        self,
        *,
        kana_filter: set[str] | None = None,
    ) -> tuple[str | None, str | None, list[IndexEntry]]:
        """Fetch kana_default.html and all (or filtered) r_50_*.html index pages."""
        kana_default_url = urljoin(self.base_url, "reiki_kana/kana_default.html")
        kana_default_html = self.fetch_text(kana_default_url)
        as_of_iso, as_of_jp = parse_as_of_date(kana_default_html)

        kana_urls = parse_kana_index_links(kana_default_html, kana_default_url)
        if kana_filter:
            kana_urls = [
                u for u in kana_urls if any(u.endswith(f"r_50_{k}.html") for k in kana_filter)
            ]

        entries_by_id: dict[str, IndexEntry] = {}
        for idx, url in enumerate(kana_urls, start=1):
            print(f"[index {idx}/{len(kana_urls)}] {url}", file=sys.stderr)
            page_html = self.fetch_text(url)
            for entry in parse_kana_page_entries(page_html, url):
                entries_by_id[entry.law_id] = entry

        entries = sorted(entries_by_id.values(), key=lambda e: e.law_id)
        self._save_index_cache(
            as_of_iso,
            as_of_jp,
            entries,
            partial=bool(kana_filter),
        )
        return as_of_iso, as_of_jp, entries

    def fetch_law_html(self, entry: IndexEntry, *, use_cache: bool = False) -> str:
        cache_path = self.html_cache_dir / f"{entry.law_id}.html"
        if use_cache and cache_path.exists():
            return cache_path.read_text(encoding="utf-8")
        html = self.fetch_text(entry.url)
        self.html_cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(html, encoding="utf-8")
        return html

    def _save_index_cache(
        self,
        as_of_iso: str | None,
        as_of_jp: str | None,
        entries: list[IndexEntry],
        *,
        partial: bool = False,
    ) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "as_of_date": as_of_iso,
            "as_of_date_jp": as_of_jp,
            "partial": partial,
            "entries": [asdict(e) for e in entries],
        }
        (self.cache_dir / "index.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def load_index_cache(
    cache_dir: Path,
) -> tuple[str | None, str | None, list[IndexEntry], bool]:
    index_path = cache_dir / "index.json"
    if not index_path.exists():
        raise FileNotFoundError(f"Index cache not found: {index_path}")
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    entries = [IndexEntry(**item) for item in payload.get("entries", [])]
    return (
        payload.get("as_of_date"),
        payload.get("as_of_date_jp"),
        entries,
        bool(payload.get("partial", False)),
    )
