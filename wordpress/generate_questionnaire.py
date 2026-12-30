#!/usr/bin/env python3
"""Generate the XC Ski Labs Endure Labs race-plan handoff page at /questionnaire/.

As of 2026-12-01, Endure Labs ($24/mo, 14-day free trial) is the primary
training-plan offer across XC Ski Labs. Any bookmarked or inbound link to
/questionnaire/ (including /questionnaire/?race=<slug>) routes skiers into
Endure Labs with their race facts pre-filled, while existing 4-week custom
plan subscribers keep managing or cancelling their plans at /plan/manage.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
RACE_INDEX = PROJECT_ROOT / "web" / "race-index.json"
TOKENS_CSS = PROJECT_ROOT / "tokens" / "tokens.css"
EVENT_CATALOG = PROJECT_ROOT / "data" / "ski-event-catalog.json"

sys.path.insert(0, str(SCRIPT_DIR))
import plan_offer  # noqa: E402
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
from consent import get_consent_banner_html, get_ga4_head  # noqa: E402
from endure_offer import (  # noqa: E402
    ENDURE_ANNUAL_PRICE,
    ENDURE_PRICE_SHORT,
    ENDURE_TERMS_SHORT,
    ENDURE_TRAINING_URL,
    get_endure_offer_html,
)


def esc(text: Any) -> str:
    if text is None or text == "":
        return ""
    return html.escape(str(text), quote=True)


def _safe_json_for_script(obj: Any, **kwargs: Any) -> str:
    return json.dumps(obj, **kwargs).replace("</", "<\\/")


def load_tokens_css() -> str:
    return TOKENS_CSS.read_text(encoding="utf-8").strip()


_MONTHS = {m: i for i, m in enumerate(
    ("January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"), start=1)}


def _index_date(ds: Any, today: date) -> str | None:
    """ISO date from the index's ``ds`` ("2027: February 27"), only for a
    single day that is still ahead."""
    m = re.fullmatch(r"(\d{4}): ([A-Z][a-z]+) (\d{1,2})", str(ds or "").strip())
    if not m or m.group(2) not in _MONTHS:
        return None
    try:
        d = date(int(m.group(1)), _MONTHS[m.group(2)], int(m.group(3)))
    except ValueError:
        return None
    return d.isoformat() if d >= today else None


def race_prefill(race: dict[str, Any], today: date) -> dict[str, Any]:
    """What a race page link can prefill for Endure Labs handoff."""
    out: dict[str, Any] = {"n": str(race.get("dn") or race.get("n"))}
    when = _index_date(race.get("ds"), today)
    if when:
        out["dt"] = when
    km = race.get("d")
    options = race.get("do") or []
    if (isinstance(km, (int, float)) and not isinstance(km, bool)
            and 0 < km <= plan_offer.MAX_DISTANCE_KM and len(options) <= 1):
        out["km"] = km
    if race.get("di") in ("classic", "skate"):
        out["te"] = race["di"]
    return out


def load_race_slug_map(index_path: Path = RACE_INDEX,
                       today: date | None = None) -> dict[str, dict[str, Any]]:
    """Slug to prefill data (``race_prefill``) from web/race-index.json."""
    if not index_path.exists():
        return {}
    today = today or date.today()
    data = json.loads(index_path.read_text(encoding="utf-8"))
    slug_map: dict[str, dict[str, Any]] = {}
    for race in data.get("races", []):
        slug = race.get("s")
        name = race.get("dn") or race.get("n")
        if slug and name:
            slug_map[str(slug)] = race_prefill(race, today)
    return dict(sorted(slug_map.items()))


def load_event_catalog(catalog_path: Path = EVENT_CATALOG) -> dict[str, Any]:
    """Load ski event catalog if present (optional metadata for prefill)."""
    if not catalog_path.exists():
        return {"events": []}
    return json.loads(catalog_path.read_text(encoding="utf-8"))


def build_css() -> str:
    return f"""
{load_tokens_css()}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  background: var(--gl-paper);
  color: var(--gl-carbon);
  font-family: var(--gl-font-editorial);
  line-height: 1.6;
}}
a {{ color: inherit; }}
.gl-skip-link {{
  position: absolute; left: -9999px;
}}
.gl-skip-link:focus {{
  left: 16px; top: 16px; z-index: 9999;
  background: var(--gl-carbon); color: var(--gl-white); padding: 10px 16px;
}}
.gl-nav {{
  position: sticky; top: 0; z-index: 1000;
  background: var(--gl-carbon); color: var(--gl-white);
}}
.gl-nav-inner {{
  max-width: var(--gl-measure); margin: 0 auto; padding: 0 20px;
  min-height: 56px; display: flex; align-items: center; justify-content: space-between;
  gap: 16px; flex-wrap: wrap;
}}
.gl-nav-logo {{
  display: inline-flex; align-items: center; gap: 10px;
  font-family: var(--gl-font-display); font-weight: 900; font-style: italic;
  text-transform: uppercase; text-decoration: none; color: var(--gl-white);
}}
.gl-nav-logo em {{ color: var(--gl-klister); }}
.gl-nav-links {{ display: flex; gap: 16px; flex-wrap: wrap; }}
.gl-nav-links a {{
  min-height: 44px; display: inline-flex; align-items: center;
  font-family: var(--gl-font-data); font-size: .72rem; font-weight: 700;
  letter-spacing: .16em; text-transform: uppercase; text-decoration: none;
  color: var(--gl-white);
}}
.gl-nav-links a:hover {{ color: var(--gl-klister); }}
.gl-page {{
  max-width: 780px; margin: 0 auto; padding: 48px 20px 72px;
}}
.gl-kicker {{
  font-family: var(--gl-font-data); font-size: .72rem; font-weight: 700;
  letter-spacing: .2em; text-transform: uppercase; color: var(--gl-swix-red);
  margin-bottom: 10px;
}}
.gl-page-header h1 {{
  margin: 0 0 14px; font-family: var(--gl-font-display); font-size: clamp(2.2rem, 5vw, 3.4rem);
  line-height: 1.02; text-transform: uppercase;
}}
.gl-offer {{
  margin: 28px 0; padding: 28px; background: var(--gl-white);
  border: 3px solid var(--gl-carbon);
}}
.gl-offer-price {{
  margin: 0 0 8px; font-family: var(--gl-font-data); font-size: 1.25rem;
  font-weight: 700; text-transform: uppercase; letter-spacing: .06em;
  color: var(--gl-swix-red);
}}
.gl-field {{ margin: 18px 0; }}
.gl-field label {{
  display: block; margin-bottom: 6px; font-family: var(--gl-font-data);
  font-size: .76rem; font-weight: 700; letter-spacing: .1em; text-transform: uppercase;
}}
.gl-field select {{
  width: 100%; min-height: 44px; padding: 0 12px; border: 2px solid var(--gl-carbon);
  background: var(--gl-white); color: var(--gl-carbon); font-family: var(--gl-font-data);
  font-size: .85rem;
}}
.gl-cta-btn {{
  display: inline-flex; align-items: center; justify-content: center;
  min-height: 48px; padding: 12px 26px; margin-top: 12px;
  background: var(--gl-swix-red); color: var(--gl-white);
  border: 2px solid var(--gl-carbon); font-family: var(--gl-font-data);
  font-size: .82rem; font-weight: 700; letter-spacing: .14em;
  text-transform: uppercase; text-decoration: none;
}}
.gl-cta-btn:hover {{ background: var(--gl-carbon); }}
.gl-fine {{
  margin-top: 16px; font-size: .88rem; color: var(--gl-muted);
}}
.gl-existing {{
  margin-top: 28px; padding-top: 20px; border-top: 2px solid var(--gl-hairline);
  font-size: .92rem;
}}
.gl-footer {{
  background: var(--gl-carbon); color: var(--gl-white); padding: 28px 20px;
  text-align: center; font-family: var(--gl-font-data); font-size: .76rem;
}}
.gl-footer a {{ color: var(--gl-klister); text-decoration: none; }}
"""


def build_nav() -> str:
    return """<nav class="gl-nav">
  <div class="gl-nav-inner">
    <a href="/" class="gl-nav-logo" aria-label="XC Ski Labs"><img src="/xc-logo.svg" alt="" width="28" height="28"><span>XC SKI <em>LABS</em></span></a><a href="https://endurelabs.app/" class="gl-powered-by">Powered by Endurelabs</a>
    <div class="gl-nav-links">
      <a href="/search/">Races</a>
      <a href="/guide/">Guide</a>
      <a href="/course/">Course</a>
      <a href="/training-plans/">Plans</a>
      <a href="/coaching/">Coaching</a>
      <a href="/about/">About</a>
    </div>
  </div>
</nav>"""


TOKEN_SCRUB_JS = """(function(){
    try {
      var u = new URL(location.href);
      var t = u.searchParams.get('t') || new URLSearchParams(u.hash.slice(1)).get('t');
      var hasToken = u.searchParams.has('t') || new URLSearchParams(u.hash.slice(1)).has('t');
      var valid = !!(t && /^[A-Za-z0-9_-]{16,80}$/.test(t));
      if (valid) try { sessionStorage.setItem('xc_goal_prefill_token', t); } catch (e) {}
      if (hasToken) {
        u.searchParams.delete('t');
        if (new URLSearchParams(u.hash.slice(1)).has('t')) u.hash = '';
        history.replaceState(valid ? { goalToken: t } : history.state, '', u.pathname + u.search + u.hash);
      }
    } catch (e) {}
  })();"""


HANDOFF_JS = r"""(function() {
  var cfgEl = document.getElementById('xc-endure-handoff');
  var sel = document.getElementById('race_select');
  var cta = document.getElementById('endure-cta');
  var status = document.getElementById('race-selected-note');
  if (!cfgEl || !sel || !cta) return;
  var cfg = JSON.parse(cfgEl.textContent || '{}');
  var races = cfg.races || {};

  function buildUrl(slug) {
    var params = new URLSearchParams();
    params.set('discipline', 'xc_ski');
    if (slug && races[slug]) {
      var r = races[slug];
      params.set('race', slug);
      if (r.n) params.set('race_name', r.n);
      if (r.dt) params.set('race_date', r.dt);
      if (r.km) params.set('distance_km', String(r.km));
      if (r.te) params.set('technique', r.te);
    }
    params.set('utm_source', 'xc-ski-labs');
    params.set('utm_medium', 'questionnaire');
    params.set('utm_campaign', 'endure_plan');
    return 'https://endurelabs.app/sign-up?' + params.toString();
  }

  function sync() {
    var slug = sel.value || '';
    cta.href = buildUrl(slug);
    if (slug && races[slug]) {
      cta.textContent = 'Train for ' + races[slug].n + ' in Endure';
      if (status) status.textContent = 'Selected race: ' + races[slug].n + ' — your race facts carry straight into Endure Labs.';
    } else {
      cta.textContent = 'Start Free 14-Day Trial in Endure';
      if (status) status.textContent = 'Pick a race above or enter any classic, skate, or skiathlon race inside Endure Labs.';
    }
  }

  var initial = new URLSearchParams(window.location.search).get('race') || '';
  if (initial && races[initial]) {
    sel.value = initial;
  }
  sync();
  sel.addEventListener('change', sync);
})();"""


def render_page(slug_map: dict[str, dict[str, Any]], catalog: dict[str, Any] | None = None) -> str:
    options_html = ['<option value="">Any XC ski race (enter inside Endure Labs)</option>']
    for slug, info in slug_map.items():
        options_html.append(f'<option value="{esc(slug)}">{esc(info["n"])}</option>')
    cfg = _safe_json_for_script({"races": slug_map}, separators=(",", ":"))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Start Your XC Ski Training Plan in Endure Labs | XC Ski Labs</title>
  <meta name="description" content="Build your adaptive XC ski training plan in Endure Labs. 14-day free trial, no card required. {esc(ENDURE_PRICE_SHORT)} (or {esc(ENDURE_ANNUAL_PRICE)}) if you choose a plan.">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="https://xcskilabs.com/questionnaire/">
  <script>{TOKEN_SCRUB_JS}</script>
  {get_ga4_head()}
  <style>{build_css()}</style>
</head>
<body>
<a href="#questionnaire" class="gl-skip-link">Skip to main content</a>
{build_nav()}
<main class="gl-page" id="questionnaire">
  <header class="gl-page-header">
    <div class="gl-kicker">Endure Labs &times; XC Ski Labs</div>
    <h1>Start your ski plan in Endure Labs.</h1>
    <p>Adaptive XC ski plans built around your target race, your real weekly hours, and when you&rsquo;re on snow &mdash; adjusted day to day as you respond to the work.</p>
  </header>
  <section class="gl-offer" aria-label="Endure Labs plan">
    <p class="gl-offer-price">{esc(ENDURE_PRICE_SHORT)} &middot; 14-day free trial (or {esc(ENDURE_ANNUAL_PRICE)})</p>
    <div class="gl-field">
      <label for="race_select">Target race (optional)</label>
      <select id="race_select" name="race_select">
        {''.join(options_html)}
      </select>
    </div>
    <p id="race-selected-note" class="gl-fine">Pick a race above or enter any classic, skate, or skiathlon race inside Endure Labs.</p>
    <a id="endure-cta" class="gl-cta-btn" href="{esc(ENDURE_TRAINING_URL)}" data-cta="endure_plan" data-ga="endure_plan_click" data-surface="questionnaire" data-ga-label="questionnaire_handoff">Start Free 14-Day Trial in Endure</a>
    <p class="gl-fine">{esc(ENDURE_TERMS_SHORT)}</p>
    <div class="gl-existing">
      <strong>Existing 4-week custom plan subscriber?</strong> Manage or cancel your existing plan at <a href="/plan/manage">xcskilabs.com/plan/manage</a>. Want 1:1 coaching for a race over 90 km? <a href="/coaching/apply/">Apply for coaching</a>.
    </div>
  </section>
</main>
<footer class="gl-footer">
  <a href="/training-plans/">Training Plans</a> &middot;
  <a href="/privacy/">Privacy</a> &middot;
  <a href="/terms/">Terms</a>
  {get_endure_offer_html()}
</footer>
{get_consent_banner_html()}
<script type="application/json" id="xc-endure-handoff">{cfg}</script>
<script>{HANDOFF_JS}</script>
</body>
</html>
"""


def generate_page(output_dir: Path = OUTPUT_DIR, race_index: Path = RACE_INDEX,
                  catalog_path: Path = EVENT_CATALOG) -> Path:
    page = render_page(load_race_slug_map(race_index), load_event_catalog(catalog_path))
    out_path = output_dir / "questionnaire" / "index.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page, encoding="utf-8")
    print(f"Generated: {out_path}")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the XC Ski Labs Endure handoff page")
    parser.add_argument("--output-dir", default=str(OUTPUT_DIR))
    parser.add_argument("--race-index", default=str(RACE_INDEX))
    parser.add_argument("--event-catalog", default=str(EVENT_CATALOG))
    args = parser.parse_args()
    generate_page(Path(args.output_dir), Path(args.race_index), Path(args.event_catalog))


if __name__ == "__main__":
    main()
