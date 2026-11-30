"""Separate Endure subscription offer; plan and coaching purchases keep their terms."""
from datetime import date, timedelta
from urllib.parse import urlencode

SIGNUP_URL = "https://endurelabs.app/sign-up?" + urlencode({
    "utm_source": "xc-ski-labs", "utm_medium": "referral",
    "utm_campaign": "endure_trial", "utm_content": "site_footer",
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
<nav aria-label="Endure"><a href="{SIGNUP_URL.replace('&', '&amp;')}" data-ga="endure_trial_click" data-ga-label="site_footer">Try Endure for 14 days</a><a href="https://endurelabs.app/help">Endure Help Center</a></nav>
<p class="endure-trial-terms">14 days free. Card required. Then your selected plan bills automatically unless you cancel. Cancel online before your trial ends to avoid a charge. Available to eligible new subscribers.</p>
</aside>'''


ENDURE_RACE_CTA = "Train for this race in Endure"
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
            "distance_km": 50,
            "technique": "classic",
            "label": "Train in Endure (Classic 50 km)",
        },
        {
            "event_id": "transjurassienne-skate",
            "race_name": "La Transjurassienne Skate",
            "race_date": "2027-02-14",
            "distance_km": 50,
            "technique": "skate",
            "label": "Train in Endure (Skate 50 km)",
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


def _valid_future_date(iso_text: object, today: date) -> "date | None":
    if not isinstance(iso_text, str):
        return None
    try:
        when = date.fromisoformat(iso_text)
    except ValueError:
        return None
    return when if today < when <= today + timedelta(days=_MAX_DAYS_AHEAD) else None


def endure_plan_links(
    race: dict,
    today: "date | None" = None,
    *,
    campaign: str = "endure_plan",
) -> list[dict[str, str]]:
    """Return confirmed 2027 Endure `xc_ski` sign-up links for a race page."""
    slug = race.get("slug")
    entries = ENDURE_SKI_EVENTS.get(slug) if isinstance(slug, str) else None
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
        url = "https://endurelabs.app/sign-up?" + urlencode({
            "race": event_id.strip(),
            "race_name": race_name.strip(),
            "race_date": when.isoformat(),
            "distance_km": km,
            "discipline": "xc_ski",
            "technique": technique,
            "utm_source": "xc-ski-labs",
            "utm_medium": "race-page",
            "utm_campaign": campaign,
        })
        links.append({
            "event_id": event_id.strip(),
            "technique": technique,
            "label": str(entry.get("label") or ENDURE_RACE_CTA),
            "url": url,
        })
    return links


def endure_plan_url(
    race: dict,
    today: "date | None" = None,
    *,
    technique: "str | None" = None,
    campaign: str = "endure_plan",
) -> "str | None":
    """Return a single Endure sign-up URL for a race (optionally filtered by technique)."""
    links = endure_plan_links(race, today=today, campaign=campaign)
    if technique is not None:
        links = [item for item in links if item["technique"] == technique]
    return links[0]["url"] if links else None
