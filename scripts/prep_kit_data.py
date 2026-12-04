#!/usr/bin/env python3
"""Load and validate race-specific prep kit data (prep-kit-data/{slug}.json).

Every race fact in a kit must trace to a page on the organizer's own site (or a
named partner site), with the exact words quoted. Rules and file format:
prep-kit-data/README.md. JSON Schema: prep-kit-data/_schema.json.

    python scripts/prep_kit_data.py          # validate every kit, exit 1 on any error
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
KIT_DIR = ROOT / "prep-kit-data"
RACE_DATA_DIR = ROOT / "race-data"

SECTIONS = ("course", "pacing", "waves", "fueling", "wax", "training_hours")
NUMBER_EXEMPT_SECTIONS = {"training_hours"}
COACHING_NUMBERS_SECTION = "fueling"
DIGIT_RUN = re.compile(r"\d+(?:[.,:]\d+)*")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
YEAR = re.compile(r"^\d{4}$")

TOP_KEYS = {"slug", "edition", "checked", "partner_domains", "sources", "facts", "sections"}
REQUIRED_TOP_KEYS = TOP_KEYS - {"partner_domains"}
PARTNER_KEYS = {"domain", "reason"}
SOURCE_KEYS = {"id", "url", "title", "fetched"}
FACT_KEYS = {"id", "statement", "value", "source", "quote"}
SECTION_KEYS = {"items", "not_published"}
ITEM_KEYS = {"heading", "text", "facts", "coaching_numbers"}

# Public suffixes with two labels that this database's race sites use (plus common
# neighbours). Kept small on purpose: no new dependency for a full suffix list.
TWO_PART_SUFFIXES = {
    "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk",
    "com.au", "net.au", "org.au", "co.nz", "org.nz",
    "co.jp", "ne.jp", "or.jp", "co.kr",
    "gv.at", "co.at", "or.at",
    "com.ua", "com.pl", "com.br", "com.ar", "com.cn", "com.tr", "co.za",
}


def registrable_domain(url_or_host: str) -> str:
    """Return the registrable domain: 'results.vasaloppet.se' -> 'vasaloppet.se'.

    Takes a URL or a bare host. Last two labels, or three when the last two are a
    known two-part suffix such as co.uk.
    """
    text = (url_or_host or "").strip().lower()
    host = urlparse(text).hostname if "://" in text else text.split("/")[0].split(":")[0]
    labels = [p for p in (host or "").strip(".").split(".") if p]
    if len(labels) >= 3 and ".".join(labels[-2:]) in TWO_PART_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def load_kits(kit_dir: Path = KIT_DIR) -> dict[str, dict]:
    """Return {file slug: kit} for every prep-kit-data/*.json not starting with '_'."""
    kits = {}
    for path in sorted(Path(kit_dir).glob("*.json")):
        if path.name.startswith("_"):
            continue
        kits[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    return kits


def load_race_profile(slug: str, race_dir: Path = RACE_DATA_DIR) -> dict | None:
    path = Path(race_dir) / f"{slug}.json"
    if not slug or slug.startswith("_") or not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _nonempty_str(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_iso_date(value) -> bool:
    if not isinstance(value, str) or not ISO_DATE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _underscore_keys(node, path: str = "") -> list[str]:
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            here = f"{path}.{key}" if path else str(key)
            if str(key).startswith("_"):
                found.append(here)
            found.extend(_underscore_keys(value, here))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            found.extend(_underscore_keys(value, f"{path}[{i}]"))
    return found


def _unknown_keys(obj: dict, allowed: set, where: str) -> list[str]:
    return [f"{where}: unknown key '{k}'" for k in sorted(set(obj) - allowed) if not str(k).startswith("_")]



_THOUSANDS = re.compile(r"(?<=\d)[., \u00a0\u202f'](?=\d{3}(?!\d))")


def _number_in(number: str, haystack: str) -> bool:
    """True when the number is in the text as written, or in the other common notation.

    Organizers write 13,5 km, 1.500 m and 8 000; kit prose writes 13.5, 1,500 and 8,000.
    """
    if number in haystack:
        return True
    if number.replace(",", ".") in haystack or number.replace(".", ",") in haystack:
        return True
    clock = re.fullmatch(r"(\d{1,2}):(\d{2})", number)
    if clock:
        hour, minute = clock.groups()
        forms = [f"{hour}.{minute}", f"{hour}h{minute}", f"{hour} h {minute}", f"{hour}:{minute}"]
        forms += [f"{h}{sep}{minute}" for h in (hour, f"{int(hour):02d}") for sep in (":", ".", ",", "h")]
        if minute == "00":
            forms += [f"{hour}h", f"{hour} h", f"{hour} Uhr", f"{int(hour) % 12 or 12} am", f"{int(hour) % 12 or 12} pm",
                      f"{int(hour) % 12 or 12}am", f"{int(hour) % 12 or 12}pm"]
        low = haystack.lower()
        if any(re.search(rf"(?<!\d){re.escape(form.lower())}(?!\d)", low) for form in forms):
            return True
    return _THOUSANDS.sub("", number) in _THOUSANDS.sub("", haystack) and (
        "," in number or "." in number
    )

def validate_kit(kit: dict, race_profile: dict | None, file_slug: str | None = None) -> list[str]:
    """Return every rule the kit breaks (empty list = valid).

    race_profile is the race-data JSON for the kit's slug (None if there is none).
    file_slug is the kit's filename stem; when given, the kit's slug must equal it.
    """
    if not isinstance(kit, dict):
        return ["kit is not a JSON object"]
    errors: list[str] = []

    # g. no underscore-prefixed keys anywhere
    errors += [f"underscore-prefixed key: {p}" for p in _underscore_keys(kit)]
    errors += _unknown_keys(kit, TOP_KEYS, "kit")
    errors += [f"missing top-level key '{k}'" for k in sorted(REQUIRED_TOP_KEYS - set(kit))]

    # a. slug, race profile, sections
    slug = kit.get("slug")
    if not _nonempty_str(slug):
        errors.append("slug must be a non-empty string")
    elif file_slug is not None and slug != file_slug:
        errors.append(f"slug '{slug}' does not match filename '{file_slug}.json'")
    race = (race_profile or {}).get("race", race_profile) if race_profile else None
    if not race:
        errors.append(f"no race profile race-data/{slug}.json")
    elif race.get("slug") != slug:
        errors.append(f"slug '{slug}' does not match race profile slug '{race.get('slug')}'")

    # f. dates and edition
    edition = kit.get("edition")
    if not (isinstance(edition, str) and YEAR.match(edition)):
        errors.append(f"edition must be a 4-digit year string, got {edition!r}")
    if not _is_iso_date(kit.get("checked")):
        errors.append(f"checked must be an ISO date (YYYY-MM-DD), got {kit.get('checked')!r}")

    # b. partner domains and sources
    partners = kit.get("partner_domains", [])
    partner_domains = set()
    if not isinstance(partners, list):
        errors.append("partner_domains must be a list")
        partners = []
    for i, partner in enumerate(partners):
        where = f"partner_domains[{i}]"
        if not isinstance(partner, dict):
            errors.append(f"{where}: must be an object")
            continue
        errors += _unknown_keys(partner, PARTNER_KEYS, where)
        if not _nonempty_str(partner.get("domain")):
            errors.append(f"{where}: domain must be a non-empty string")
        else:
            partner_domains.add(registrable_domain(partner["domain"]))
        if not _nonempty_str(partner.get("reason")):
            errors.append(f"{where}: reason must be a non-empty string")

    website = (race or {}).get("vitals", {}).get("website") if race else None
    official = registrable_domain(website) if _nonempty_str(website) else ""
    if race and not official:
        errors.append("race profile has no vitals.website to match sources against")

    sources = kit.get("sources", [])
    if not isinstance(sources, list) or not sources:
        errors.append("sources must be a non-empty list")
        sources = sources if isinstance(sources, list) else []
    source_ids = set()
    for i, source in enumerate(sources):
        where = f"sources[{i}]"
        if not isinstance(source, dict):
            errors.append(f"{where}: must be an object")
            continue
        errors += _unknown_keys(source, SOURCE_KEYS, where)
        sid = source.get("id")
        if not isinstance(sid, int) or isinstance(sid, bool):
            errors.append(f"{where}: id must be an integer, got {sid!r}")
        elif sid in source_ids:
            errors.append(f"{where}: duplicate source id {sid}")
        else:
            source_ids.add(sid)
        url = source.get("url")
        if not (isinstance(url, str) and url.startswith("https://") and urlparse(url).hostname):
            errors.append(f"{where}: url must be an https URL, got {url!r}")
        else:
            domain = registrable_domain(url)
            if domain != official and domain not in partner_domains:
                errors.append(
                    f"{where}: {domain} is neither the race site ({official or 'none'}) "
                    "nor listed in partner_domains"
                )
        if not _nonempty_str(source.get("title")):
            errors.append(f"{where}: title must be a non-empty string")
        if not _is_iso_date(source.get("fetched")):
            errors.append(f"{where}: fetched must be an ISO date (YYYY-MM-DD), got {source.get('fetched')!r}")

    # c. facts
    facts = kit.get("facts", [])
    if not isinstance(facts, list):
        errors.append("facts must be a list")
        facts = []
    facts_by_id: dict[str, dict] = {}
    for i, fact in enumerate(facts):
        where = f"facts[{i}]"
        if not isinstance(fact, dict):
            errors.append(f"{where}: must be an object")
            continue
        errors += _unknown_keys(fact, FACT_KEYS, where)
        fid = fact.get("id")
        if not _nonempty_str(fid):
            errors.append(f"{where}: id must be a non-empty string")
        elif fid in facts_by_id:
            errors.append(f"{where}: duplicate fact id '{fid}'")
        else:
            facts_by_id[fid] = fact
            where = f"fact {fid}"
        src = fact.get("source")
        if not (isinstance(src, int) and not isinstance(src, bool) and src in source_ids):
            errors.append(f"{where}: source {src!r} is not a source id")
        if not _nonempty_str(fact.get("statement")):
            errors.append(f"{where}: statement must be a non-empty string")
        quote, value = fact.get("quote"), fact.get("value")
        if not _nonempty_str(quote):
            errors.append(f"{where}: quote must be a non-empty string")
        if not _nonempty_str(value):
            errors.append(f"{where}: value must be a non-empty string")
        if _nonempty_str(quote) and _nonempty_str(value) and value not in quote:
            errors.append(f"{where}: value {value!r} is not in its quote")

    # a/d/e. sections and items
    sections = kit.get("sections", {})
    if not isinstance(sections, dict):
        errors.append("sections must be an object")
        sections = {}
    errors += [f"sections: unknown section '{k}'" for k in sorted(set(sections) - set(SECTIONS))
               if not str(k).startswith("_")]
    for name in SECTIONS:
        section = sections.get(name)
        if not isinstance(section, dict):
            errors.append(f"sections.{name}: missing")
            continue
        errors += _unknown_keys(section, SECTION_KEYS, f"sections.{name}")
        items = section.get("items", [])
        if not isinstance(items, list):
            errors.append(f"sections.{name}.items must be a list")
            items = []
        not_published = section.get("not_published")
        if not_published is not None and not isinstance(not_published, str):
            errors.append(f"sections.{name}.not_published must be a string")
        if not items and not _nonempty_str(not_published):
            errors.append(f"sections.{name}: needs at least one item or a not_published sentence")
        for i, item in enumerate(items):
            errors += _validate_item(item, f"sections.{name}.items[{i}]", name, facts_by_id)
    return errors


def _validate_item(item, where: str, section: str, facts_by_id: dict[str, dict]) -> list[str]:
    if not isinstance(item, dict):
        return [f"{where}: must be an object"]
    errors = _unknown_keys(item, ITEM_KEYS, where)
    for key in ("heading", "text"):
        if not _nonempty_str(item.get(key)):
            errors.append(f"{where}: {key} must be a non-empty string")
    fact_ids = item.get("facts")
    if not isinstance(fact_ids, list):
        errors.append(f"{where}: facts must be a list of fact ids (may be empty)")
        fact_ids = []
    referenced = []
    for fid in fact_ids:
        if isinstance(fid, str) and fid in facts_by_id:
            referenced.append(facts_by_id[fid])
        else:
            errors.append(f"{where}: fact id {fid!r} does not exist")

    coaching = item.get("coaching_numbers")
    if coaching is not None:
        if section != COACHING_NUMBERS_SECTION:
            errors.append(f"{where}: coaching_numbers is only allowed in {COACHING_NUMBERS_SECTION}")
        elif not isinstance(coaching, bool):
            errors.append(f"{where}: coaching_numbers must be true or false")

    exempt = section in NUMBER_EXEMPT_SECTIONS or (
        section == COACHING_NUMBERS_SECTION and coaching is True
    )
    if not exempt:
        haystacks = [str(f.get(k, "")) for f in referenced for k in ("value", "quote")]
        for key in ("heading", "text"):
            if not isinstance(item.get(key), str):
                continue
            for number in DIGIT_RUN.findall(item[key]):
                if not any(_number_in(number, h) for h in haystacks):
                    errors.append(f"{where}: number {number!r} in {key} is not in any of its facts")
    return errors


def validate_all(kit_dir: Path = KIT_DIR, race_dir: Path = RACE_DATA_DIR) -> dict[str, list[str]]:
    """Return {file slug: errors} for every kit in kit_dir."""
    return {
        stem: validate_kit(kit, load_race_profile(stem, race_dir), file_slug=stem)
        for stem, kit in load_kits(kit_dir).items()
    }


def main() -> int:
    results = validate_all()
    bad = 0
    for stem, errors in results.items():
        for error in errors:
            print(f"{stem}: {error}")
        bad += bool(errors)
    print(f"{len(results)} kit(s), {bad} with errors")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
