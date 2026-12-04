#!/usr/bin/env python3
"""Re-check prep kit sources: fetch each source page and confirm every fact's value
is still on it.

    python scripts/verify_kit_sources.py              # every kit in prep-kit-data/
    python scripts/verify_kit_sources.py --slug vasaloppet

Exit 1 if any source is unreachable or any value is missing. Network only; never
run from pytest. Stdlib only (requirements.txt does not list requests).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import argparse
import html
import http.client
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prep_kit_data import KIT_DIR, load_kits  # noqa: E402

TIMEOUT_SECONDS = 20
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.7,sv;q=0.5,no;q=0.5,fi;q=0.5,de;q=0.5",
}
PLAIN_USER_AGENT = "xc-ski-labs-source-check/1.0 (+https://xcskilabs.com)"
_HIDDEN = re.compile(r"<(script|style|noscript|template)\b.*?</\1\s*>", re.S | re.I)
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def page_text(markup: str) -> str:
    """Visible text of an HTML page, tags stripped, whitespace collapsed."""
    text = _HIDDEN.sub(" ", markup)
    text = _COMMENT.sub(" ", text)
    text = _TAG.sub(" ", text)
    return _SPACE.sub(" ", html.unescape(text).replace("\xa0", " ")).strip()


def _norm(text: str) -> str:
    return _SPACE.sub(" ", text.replace("\xa0", " ")).strip().casefold()


def _squash(text: str) -> str:
    """Text with every space removed, so markup that splits a sentence cannot hide it."""
    # Table rows are quoted with " | " between cells; the page has no such character there.
    return _SPACE.sub("", _norm(text)).replace("|", "")


def fetch(url: str) -> str:
    """Return the page's HTML. Raises on any HTTP or network error."""
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError(f"not an https url: {url}")
    # The scheme is pinned to https above; kit source urls are validated against the organizer's domain.
    def _get(headers: dict) -> str:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, errors="replace")

    try:
        return _get(HEADERS)
    except urllib.error.HTTPError:
        raise  # the server answered; a refusal is final
    except (OSError, http.client.HTTPException):
        # Some servers drop a connection that claims to be a browser. Ask once more as ourselves.
        return _get({"User-Agent": PLAIN_USER_AGENT, "Accept": HEADERS["Accept"]})


def check_kit(kit: dict, fetcher: Callable[[str], str] = fetch) -> list[dict]:
    """One row per fact: slug, fact, source, status (OK / MISSING / QUOTE / UNREACHABLE), value, note."""
    def _load(source: dict) -> tuple[int, tuple[str | None, str]]:
        try:
            return source["id"], (_norm(page_text(fetcher(source["url"]))), "")
        except (OSError, http.client.HTTPException, ValueError) as exc:
            reason = getattr(exc, "code", None) or getattr(exc, "reason", None) or exc
            return source["id"], (None, str(reason)[:60])

    # Sources are fetched side by side: a kit has ten or more pages and the run covers every kit.
    with ThreadPoolExecutor(max_workers=8) as pool:
        pages: dict[int, tuple[str | None, str]] = dict(pool.map(_load, kit.get("sources", [])))
    rows = []
    for fact in kit.get("facts", []):
        text, note = pages.get(fact.get("source"), (None, "no such source"))
        if text is None:
            status = "UNREACHABLE"
        else:
            if _norm(str(fact.get("value", ""))) not in text:
                status = "MISSING"
            elif _squash(str(fact.get("quote", ""))) not in _squash(text):
                # The value is on the page but the quoted sentence is not there as written.
                status, note = "QUOTE", "value found, quote not found as written"
            else:
                status = "OK"
        rows.append({
            "slug": kit.get("slug", "?"), "fact": fact.get("id", "?"),
            "source": fact.get("source"), "status": status,
            "value": str(fact.get("value", "")), "note": note,
        })
    # A source no fact uses still has to load.
    used = {f.get("source") for f in kit.get("facts", [])}
    for sid, (text, note) in pages.items():
        if sid not in used and text is None:
            rows.append({"slug": kit.get("slug", "?"), "fact": "-", "source": sid,
                         "status": "UNREACHABLE", "value": "", "note": note})
    return rows


def print_table(rows: list[dict]) -> None:
    header = ("slug", "fact", "src", "status", "value")
    table = [header] + [
        (r["slug"], str(r["fact"]), str(r["source"]), r["status"],
         (r["value"][:40] + (f"  ({r['note']})" if r["note"] else "")))
        for r in rows
    ]
    widths = [max(len(row[i]) for row in table) for i in range(len(header) - 1)]
    for row in table:
        print("  ".join(cell.ljust(w) for cell, w in zip(row, widths)) + "  " + row[-1])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--slug", help="check one kit only")
    args = parser.parse_args(argv)

    kits = load_kits(KIT_DIR)
    if args.slug:
        if args.slug not in kits:
            print(f"no kit prep-kit-data/{args.slug}.json")
            return 1
        kits = {args.slug: kits[args.slug]}
    if not kits:
        print("no kits in prep-kit-data/")
        return 0

    # Kits are on different organizers' sites, so they are checked side by side.
    with ThreadPoolExecutor(max_workers=6) as pool:
        rows = [row for kit_rows in pool.map(check_kit, kits.values()) for row in kit_rows]
    print_table(rows)
    bad = [r for r in rows if r["status"] != "OK"]
    print(f"\n{len(kits)} kit(s), {len(rows)} check(s), {len(bad)} failing")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
