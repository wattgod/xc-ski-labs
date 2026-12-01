#!/usr/bin/env python3
"""Build and verify data/ski-event-catalog.json from race-data/*.json.

Sourcing the /questionnaire/ catalog from race-data/ + ENDURE_SKI_EVENTS
prevents a static 2-entry file from drifting or expiring mid-season.
Only events known to the external Railway checkout server carry
`"server_catalog": true`; all other entries submit via `own_event` so the
checkout endpoint validates their verified facts directly.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
RACE_DATA_DIR = PROJECT_ROOT / "race-data"
SOURCES_PATH = PROJECT_ROOT / "data" / "race-dates-2026-27-sources.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "ski-event-catalog.json"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
from endure_offer import ENDURE_SKI_EVENTS, MANUAL_DISTANCE_RACE_SLUGS  # noqa: E402

MAX_DISTANCE_KM = 90
SKI_SEASON_MONTHS = frozenset({12, 1, 2, 3, 4})
VALID_TECHNIQUES = frozenset({"classic", "skate", "skiathlon"})
SERVER_CATALOG_EVENT_IDS = frozenset({
    "american-birkebeiner-classic",
    "american-birkebeiner-skate",
})

_MONTHS = {
    m: i
    for i, m in enumerate(
        (
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ),
        start=1,
    )
}


def _parse_exact_date(value: object) -> date | None:
    """Parse a single exact calendar date from ISO or 'YYYY: Month D'."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None
    match = re.fullmatch(r"(\d{4}):\s*([A-Z][a-z]+)\s+(\d{1,2})", raw)
    if not match or match.group(2) not in _MONTHS:
        return None
    try:
        return date(int(match.group(1)), _MONTHS[match.group(2)], int(match.group(3)))
    except ValueError:
        return None


def _valid_distance_km(value: object) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if 0 < value <= MAX_DISTANCE_KM:
        return value
    return None


def _load_sources(sources_path: Path, fallback_date: str) -> tuple[dict[str, dict[str, Any]], str]:
    if not sources_path.exists():
        return {}, fallback_date
    try:
        data = json.loads(sources_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}, fallback_date
    applied = data.get("applied") if isinstance(data.get("applied"), dict) else {}
    checked = data.get("checked")
    if isinstance(checked, str) and _parse_exact_date(checked):
        return applied, checked
    return applied, fallback_date


def _make_entry(
    *,
    event_id: str,
    name: str,
    site_slug: str,
    technique: str,
    event_date: str,
    distance_km: int | float,
    verified_on: str,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "event_id": event_id,
        "name": name,
        "site_slug": site_slug,
        "technique": technique,
        "event_date": event_date,
        "distance_km": distance_km,
        "verified_on": verified_on,
    }
    if event_id in SERVER_CATALOG_EVENT_IDS:
        entry["server_catalog"] = True
    return entry


def build_ski_event_catalog(
    race_data_dir: Path = RACE_DATA_DIR,
    sources_path: Path = SOURCES_PATH,
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Build the verified upcoming <= 90 km ski event catalog from race-data/."""
    ref_date = reference_date or date.today()
    applied_sources, fallback_verified_on = _load_sources(sources_path, ref_date.isoformat())

    events: list[dict[str, Any]] = []
    for path in sorted(race_data_dir.glob("*.json")):
        if path.name == "_schema.json":
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        race = data.get("race")
        if not isinstance(race, dict):
            continue
        slug = str(race.get("slug") or path.stem).strip()
        if not slug or slug in MANUAL_DISTANCE_RACE_SLUGS:
            continue
        name = str(race.get("display_name") or race.get("name") or "").strip()
        if not name:
            continue

        source_row = applied_sources.get(slug) if isinstance(applied_sources.get(slug), dict) else {}
        verified_on = str(source_row.get("verified_on") or fallback_verified_on)

        if slug in ENDURE_SKI_EVENTS:
            for override in ENDURE_SKI_EVENTS[slug]:
                when = _parse_exact_date(override.get("race_date"))
                km = _valid_distance_km(override.get("distance_km"))
                technique = str(override.get("technique") or "").strip().lower()
                event_id = str(override.get("event_id") or "").strip()
                if (
                    not when
                    or when < ref_date
                    or when.month not in SKI_SEASON_MONTHS
                    or km is None
                    or technique not in VALID_TECHNIQUES
                    or not event_id
                ):
                    continue
                events.append(
                    _make_entry(
                        event_id=event_id,
                        name=name,
                        site_slug=slug,
                        technique=technique,
                        event_date=when.isoformat(),
                        distance_km=km,
                        verified_on=verified_on,
                    )
                )
            continue

        vitals = race.get("vitals") if isinstance(race.get("vitals"), dict) else {}
        when = _parse_exact_date(vitals.get("date_specific"))
        km = _valid_distance_km(vitals.get("distance_km"))
        if not when or when < ref_date or when.month not in SKI_SEASON_MONTHS or km is None:
            continue

        rating = race.get("nordic_lab_rating") if isinstance(race.get("nordic_lab_rating"), dict) else {}
        discipline = str(vitals.get("discipline") or rating.get("discipline") or "").strip().lower()
        if discipline == "both":
            for tech in ("classic", "skate"):
                events.append(
                    _make_entry(
                        event_id=f"{slug}-{tech}",
                        name=name,
                        site_slug=slug,
                        technique=tech,
                        event_date=when.isoformat(),
                        distance_km=km,
                        verified_on=verified_on,
                    )
                )
        elif discipline in VALID_TECHNIQUES:
            events.append(
                _make_entry(
                    event_id=slug,
                    name=name,
                    site_slug=slug,
                    technique=discipline,
                    event_date=when.isoformat(),
                    distance_km=km,
                    verified_on=verified_on,
                )
            )

    events.sort(key=lambda e: (e["name"].casefold(), e["event_id"]))
    return {
        "note": (
            "Generated by scripts/sync_race_catalog.py from race-data/*.json and "
            "scripts/endure_offer.py::ENDURE_SKI_EVENTS. Server-catalog entries "
            "(american-birkebeiner-classic, american-birkebeiner-skate) submit "
            "event_id to the checkout server and automatically fall back to "
            "own_event on event_facts_stale/event_unknown; all other entries "
            "submit own_event directly."
        ),
        "generated_on": ref_date.isoformat(),
        "events": events,
    }


def _resolve_check_reference_date(output_path: Path, explicit_ref: date | None) -> date:
    if explicit_ref is not None:
        return explicit_ref
    if output_path.exists():
        try:
            existing = json.loads(output_path.read_text(encoding="utf-8"))
            parsed = _parse_exact_date(existing.get("generated_on"))
            if parsed is not None:
                return parsed
        except (OSError, json.JSONDecodeError):
            pass
    return date.today()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build or check data/ski-event-catalog.json")
    parser.add_argument("--race-data-dir", type=Path, default=RACE_DATA_DIR)
    parser.add_argument("--sources", type=Path, default=SOURCES_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--reference-date",
        default=None,
        help="ISO date (YYYY-MM-DD) for filtering upcoming events",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify output file is in sync without modifying it",
    )
    args = parser.parse_args(argv)

    explicit_ref = date.fromisoformat(args.reference_date) if args.reference_date else None
    if args.check:
        if not args.output.exists():
            print(f"ERROR: {args.output} does not exist — run scripts/sync_race_catalog.py", file=sys.stderr)
            return 1
        ref_date = _resolve_check_reference_date(args.output, explicit_ref)
        expected = build_ski_event_catalog(
            race_data_dir=args.race_data_dir,
            sources_path=args.sources,
            reference_date=ref_date,
        )
        actual = json.loads(args.output.read_text(encoding="utf-8"))
        if actual != expected:
            print(
                f"ERROR: {args.output} is out of sync with race-data/ "
                f"(expected {len(expected['events'])} events, found {len(actual.get('events', []))}). "
                "Run: python scripts/sync_race_catalog.py",
                file=sys.stderr,
            )
            return 1
        print(f"Catalog OK: {len(actual['events'])} events in {args.output}")
        return 0

    catalog = build_ski_event_catalog(
        race_data_dir=args.race_data_dir,
        sources_path=args.sources,
        reference_date=explicit_ref,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(catalog['events'])} events to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
