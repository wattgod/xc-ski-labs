"""Separate Endure subscription offer; plan and coaching purchases keep their terms."""
from datetime import date, datetime, timedelta
import re
from urllib.parse import urlencode

SIGNUP_URL = "https://endurelabs.app/sign-up?" + urlencode({
    "discipline": "xc_ski",
    "utm_source": "xc-ski-labs",
    "utm_medium": "site-footer",
    "utm_campaign": "endure_plan",
    "utm_content": "site_footer",
})

def get_endure_offer_html() -> str:
    return f'''<aside class="endure-trial-offer" aria-label="Endure training app">
<style>
.endure-trial-offer {{max-width:960px;margin:0 auto;padding:24px;box-sizing:border-box;text-align:left;color:var(--gl-white);background:var(--gl-carbon);border-top:1px solid currentColor}}
.endure-trial-offer h4 {{font:700 14px var(--gl-font-data,monospace);letter-spacing:.08em;margin:0 0 8px}}
.endure-trial-offer p {{font:16px/1.5 var(--gl-font-editorial,Georgia,serif);margin:8px 0;max-width:66ch;color:inherit}}
.endure-trial-offer nav {{display:flex;flex-wrap:wrap;gap:12px}}
.endure-trial-offer a {{display:inline-flex;align-items:center;min-height:44px;padding:0 12px;color:inherit;font:700 13px var(--gl-font-data,monospace);text-decoration:underline}}
.endure-trial-offer a:focus-visible {{outline:2px solid currentColor;outline-offset:3px}}
.endure-trial-offer .endure-trial-terms {{font-size:14px}}
</style>
<h4>ENDURE</h4>
<p>Your training, in one place.</p>
<nav aria-label="Endure"><a href="{SIGNUP_URL.replace('&', '&amp;')}" data-ga="endure_plan_click" data-surface="site-footer" data-ga-label="site_footer">Try Endure for 14 days</a><a href="https://endurelabs.app/help">Endure Help Center</a></nav>
<p class="endure-trial-terms">14 days free. Card required. Then your selected plan bills automatically unless you cancel. Cancel online before your trial ends to avoid a charge. Available to eligible new subscribers.</p>
</aside>'''


ENDURE_RACE_CTA = "Train for this race in Endure"
ENDURE_PRICE_SHORT = "$24/mo"
ENDURE_PRICE_LINE = "$24/month"
ENDURE_ANNUAL_PRICE = "$199/yr"
ENDURE_ANNUAL_EQUIV = "$16.58/mo"
ENDURE_TRIAL_NOTE = "14-day free trial \u00b7 $199/yr ($16.58/mo) or $24/mo after"
ENDURE_TERMS_SHORT = (
    "14-day free trial, then $199/yr ($16.58/mo) or $24/mo. Card required. "
    "Cancel before the trial ends to avoid a charge."
)
ENDURE_TRAINING_URL = "https://endurelabs.app/sign-up?" + urlencode({
    "discipline": "xc_ski",
    "interval": "year",
    "utm_source": "xc-ski-labs",
    "utm_medium": "training-plans",
    "utm_campaign": "endure_plan",
})
ENDURE_GOALS_URL = "https://endurelabs.app/sign-up?" + urlencode({
    "discipline": "xc_ski",
    "utm_source": "xc-ski-labs",
    "utm_medium": "goals",
    "utm_campaign": "endure_plan",
})
_MAX_DAYS_AHEAD = 730
_VALID_TECHNIQUES = frozenset({"classic", "skate", "skiathlon"})

# Confirmed 2027 flagship XC ski races carrying pre-filled Endure race handoff
# links (`discipline=xc_ski`, `technique`, `distance_km`, `race_date`).
# Birkie Classic & Skate match Motoren's verified event_catalog.json event_ids;
# other events bind cleanly to Motoren's `own_event` in Endure.
ENDURE_SKI_EVENTS: dict[str, tuple[dict[str, object], ...]] = {
    "american-birkebeiner": (
        {
            "event_id": "american-birkebeiner-classic",
            "race_name": "American Birkebeiner Classic",
            "race_date": "2027-02-27",
            "distance_km": 53,
            "technique": "classic",
            "label": "Train in Endure (Classic 53 km)",
        },
        {
            "event_id": "american-birkebeiner-skate",
            "race_name": "American Birkebeiner Skate",
            "race_date": "2027-02-27",
            "distance_km": 50,
            "technique": "skate",
            "label": "Train in Endure (Skate 50 km)",
        },
    ),
    "vasaloppet": (
        {
            "event_id": "vasaloppet",
            "race_name": "Vasaloppet",
            "race_date": "2027-03-07",
            "distance_km": 90,
            "technique": "classic",
            "label": "Train in Endure (Classic 90 km)",
        },
    ),
    "marcialonga": (
        {
            "event_id": "marcialonga",
            "race_name": "Marcialonga",
            "race_date": "2027-01-31",
            "distance_km": 70,
            "technique": "classic",
            "label": "Train in Endure (Classic 70 km)",
        },
    ),
    "engadin-skimarathon": (
        {
            "event_id": "engadin-skimarathon",
            "race_name": "Engadin Skimarathon",
            "race_date": "2027-03-14",
            "distance_km": 42,
            "technique": "skate",
            "label": "Train in Endure (Skate 42 km)",
        },
    ),
    "birkebeinerrennet": (
        {
            "event_id": "birkebeinerrennet",
            "race_name": "Birkebeinerrennet",
            "race_date": "2027-03-20",
            "distance_km": 54,
            "technique": "classic",
            "label": "Train in Endure (Classic 54 km)",
        },
    ),
    "transjurassienne": (
        {
            "event_id": "transjurassienne-classic",
            "race_name": "La Transjurassienne Classic",
            "race_date": "2027-02-13",
            "distance_km": 68,
            "technique": "classic",
            "label": "Train in Endure (Classic 68 km)",
        },
        {
            "event_id": "transjurassienne-skate",
            "race_name": "La Transjurassienne Skate",
            "race_date": "2027-02-14",
            "distance_km": 68,
            "technique": "skate",
            "label": "Train in Endure (Skate 68 km)",
        },
    ),
    "gatineau-loppet": (
        {
            "event_id": "gatineau-loppet-classic",
            "race_name": "Gatineau Loppet Classic",
            "race_date": "2027-02-20",
            "distance_km": 50,
            "technique": "classic",
            "label": "Train in Endure (Classic 50 km)",
        },
        {
            "event_id": "gatineau-loppet-skate",
            "race_name": "Gatineau Loppet Skate",
            "race_date": "2027-02-21",
            "distance_km": 50,
            "technique": "skate",
            "label": "Train in Endure (Skate 50 km)",
        },
    ),
    "finlandia-hiihto": (
        {
            "event_id": "finlandia-hiihto-classic",
            "race_name": "Finlandia-hiihto Classic",
            "race_date": "2027-02-20",
            "distance_km": 62,
            "technique": "classic",
            "label": "Train in Endure (Classic 62 km)",
        },
        {
            "event_id": "finlandia-hiihto-skate",
            "race_name": "Finlandia-hiihto Skate",
            "race_date": "2027-02-21",
            "distance_km": 62,
            "technique": "skate",
            "label": "Train in Endure (Skate 62 km)",
        },
    ),
    "boulder-mountain-tour": (
        {
            "event_id": "boulder-mountain-tour",
            "race_name": "Boulder Mountain Tour",
            "race_date": "2027-02-06",
            "distance_km": 34,
            "technique": "skate",
            "label": "Train in Endure (Skate 34 km)",
        },
    ),
    "kananaskis-ski-marathon": (
        {
            "event_id": "kananaskis-ski-marathon",
            "race_name": "Kananaskis Ski Marathon",
            "race_date": "2027-01-30",
            "distance_km": 45,
            "technique": "classic",
            "label": "Train in Endure (Classic 45 km)",
        },
    ),
}

ENDURE_PLAN_RACES = frozenset(ENDURE_SKI_EVENTS)


def _format_km(value: object) -> "str | None":
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0 or value > 90:
        return None
    return f"{value:g}"


def is_ultra_race(race: dict) -> bool:
    """Return True when a race's primary distance exceeds Endure's 90 km cap."""
    vitals = race.get("vitals") if isinstance(race.get("vitals"), dict) else {}
    distance = vitals.get("distance_km")
    if isinstance(distance, bool) or not isinstance(distance, (int, float)):
        return False
    return distance > 90


def _parse_date_specific(value: object) -> "str | None":
    """Parse an ISO start date from a race profile's vitals.date_specific string."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            pass
    match = re.match(
        r"^(?P<year>\d{4})\s*:\s*(?P<month>January|February|March|April|May|June|"
        r"July|August|September|October|November|December)\s+(?P<day>\d{1,2})(?:\b|[-(])",
        raw,
    )
    if not match:
        return None
    try:
        parsed = datetime.strptime(
            f"{match.group('year')} {match.group('month')} {match.group('day')}",
            "%Y %B %d",
        )
    except ValueError:
        return None
    return parsed.date().isoformat()


def _valid_future_date(iso_text: object, today: date) -> "date | None":
    if not isinstance(iso_text, str):
        return None
    try:
        when = date.fromisoformat(iso_text)
    except ValueError:
        return None
    return when if today < when <= today + timedelta(days=_MAX_DAYS_AHEAD) else None


def _dynamic_entries_for_race(race: dict) -> tuple[dict[str, object], ...]:
    """Derive Endure handoff entries dynamically from a race profile dict."""
    slug = race.get("slug")
    if not isinstance(slug, str) or not slug.strip():
        return ()
    slug = slug.strip()
    name = (race.get("display_name") or race.get("name") or "").strip()
    if not name:
        return ()
    vitals = race.get("vitals") if isinstance(race.get("vitals"), dict) else {}
    iso_date = _parse_date_specific(vitals.get("date_specific"))
    km = _format_km(vitals.get("distance_km"))
    if not (iso_date and km):
        return ()
    distance_val = vitals.get("distance_km")
    discipline = str(
        vitals.get("discipline")
        or (race.get("nordic_lab_rating") or {}).get("discipline")
        or ""
    ).strip().lower()
    if discipline == "both":
        return (
            {
                "event_id": f"{slug}-classic",
                "race_name": f"{name} Classic",
                "race_date": iso_date,
                "distance_km": distance_val,
                "technique": "classic",
                "label": f"Train in Endure (Classic {km} km)",
            },
            {
                "event_id": f"{slug}-skate",
                "race_name": f"{name} Skate",
                "race_date": iso_date,
                "distance_km": distance_val,
                "technique": "skate",
                "label": f"Train in Endure (Skate {km} km)",
            },
        )
    if discipline in _VALID_TECHNIQUES:
        tech_title = discipline.capitalize()
        return (
            {
                "event_id": slug,
                "race_name": name,
                "race_date": iso_date,
                "distance_km": distance_val,
                "technique": discipline,
                "label": f"Train in Endure ({tech_title} {km} km)",
            },
        )
    return ()


def endure_plan_links(
    race: dict,
    today: "date | None" = None,
    *,
    utm_medium: str = "race-page",
    campaign: str = "endure_plan",
    utm_content: "str | None" = None,
) -> list[dict[str, str]]:
    """Return pre-filled Endure `xc_ski` sign-up links for an eligible race.

    Flagship overrides in ``ENDURE_SKI_EVENTS`` take precedence (carrying
    verified event_ids, split-day dates, and 2027 dates for races not yet
    backfilled in race-data). All other active races with a valid upcoming date
    (> today) and distance_km <= 90 are derived dynamically from the profile.
    """
    slug = race.get("slug")
    entries = ENDURE_SKI_EVENTS.get(slug) if isinstance(slug, str) else None
    if not entries:
        entries = _dynamic_entries_for_race(race)
    if not entries:
        return []
    ref_day = today or date.today()
    links: list[dict[str, str]] = []
    for entry in entries:
        when = _valid_future_date(entry.get("race_date"), ref_day)
        km = _format_km(entry.get("distance_km"))
        technique = entry.get("technique")
        event_id = entry.get("event_id")
        race_name = entry.get("race_name")
        if not (
            when
            and km
            and technique in _VALID_TECHNIQUES
            and isinstance(event_id, str)
            and event_id.strip()
            and isinstance(race_name, str)
            and race_name.strip()
        ):
            continue
        query_params = {
            "race": event_id.strip(),
            "race_name": race_name.strip(),
            "race_date": when.isoformat(),
            "distance_km": km,
            "discipline": "xc_ski",
            "technique": technique,
            "utm_source": "xc-ski-labs",
            "utm_medium": utm_medium,
            "utm_campaign": campaign,
        }
        if utm_content:
            query_params["utm_content"] = utm_content
        url = "https://endurelabs.app/sign-up?" + urlencode(query_params)
        links.append({
            "event_id": event_id.strip(),
            "technique": technique,
            "label": str(entry.get("label") or ENDURE_RACE_CTA),
            "url": url,
        })
    return links


def endure_generic_signup_url(
    race: dict,
    *,
    utm_medium: str = "race-page",
    campaign: str = "endure_plan",
    utm_content: "str | None" = None,
) -> str:
    """Return a frictionless Endure xc_ski sign-up link for undated <= 90 km races."""
    params: dict[str, str] = {"discipline": "xc_ski"}
    slug = race.get("slug")
    if isinstance(slug, str) and slug.strip():
        params["race"] = slug.strip()
    name = race.get("display_name") or race.get("name")
    if isinstance(name, str) and name.strip():
        params["race_name"] = name.strip()
    vitals = race.get("vitals") if isinstance(race.get("vitals"), dict) else {}
    km = _format_km(vitals.get("distance_km"))
    if km:
        params["distance_km"] = km
    disc = str(vitals.get("discipline") or "").strip().lower()
    if disc in _VALID_TECHNIQUES:
        params["technique"] = disc
    params["utm_source"] = "xc-ski-labs"
    params["utm_medium"] = utm_medium
    params["utm_campaign"] = campaign
    if utm_content:
        params["utm_content"] = utm_content
    return "https://endurelabs.app/sign-up?" + urlencode(params)


def endure_plan_url(
    race: dict,
    today: "date | None" = None,
    *,
    technique: "str | None" = None,
    utm_medium: str = "race-page",
    campaign: str = "endure_plan",
    utm_content: "str | None" = None,
) -> "str | None":
    """Return a single Endure sign-up URL for a race (optionally filtered by technique)."""
    links = endure_plan_links(
        race,
        today=today,
        utm_medium=utm_medium,
        campaign=campaign,
        utm_content=utm_content,
    )
    if technique is not None:
        links = [item for item in links if item["technique"] == technique]
    return links[0]["url"] if links else None
