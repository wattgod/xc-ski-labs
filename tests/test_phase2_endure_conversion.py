"""Phase 2C regression tests: Endure-primary conversion, prep-kit monetization, and GA4 Consent Mode v2."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RACE_DATA_DIR = PROJECT_ROOT / "race-data"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
WORDPRESS_DIR = PROJECT_ROOT / "wordpress"

for p in (str(PROJECT_ROOT), str(SCRIPTS_DIR), str(WORDPRESS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from scripts.consent import GA4_MEASUREMENT_ID, get_consent_banner_html, get_ga4_head  # noqa: E402
from scripts.endure_offer import (  # noqa: E402
    ENDURE_PLAN_RACES,
    endure_generic_signup_url,
    endure_plan_links,
    endure_plan_url,
    is_ultra_race,
)
from scripts.generate_prep_kit import build_page as build_prep_kit_page  # noqa: E402
from scripts.generate_race_pages import (  # noqa: E402
    build_capture_js,
    build_css,
    build_hero,
    build_product_ladder,
    build_sticky_cta,
)

TODAY = date(2026, 11, 30)


def _load_race(slug: str) -> dict:
    return json.loads((RACE_DATA_DIR / f"{slug}.json").read_text(encoding="utf-8"))["race"]


def _all_races() -> list[dict]:
    return [
        json.loads(path.read_text(encoding="utf-8"))["race"]
        for path in sorted(RACE_DATA_DIR.glob("*.json"))
        if not path.name.startswith("_")
    ]


class TestDynamicEndureEligibility:
    def test_dynamic_eligibility_covers_upcoming_le_90km_races_beyond_hardcoded_ten(self):
        eligible = [r["slug"] for r in _all_races() if endure_plan_links(r, today=TODAY)]
        assert len(eligible) > 50, f"Expected >50 eligible races, got {len(eligible)}"
        # Non-hardcoded upcoming races (single and dual discipline)
        assert "3-zinnen-ski-marathon" not in ENDURE_PLAN_RACES
        zinnen = endure_plan_links(_load_race("3-zinnen-ski-marathon"), today=TODAY)
        assert len(zinnen) == 1
        qz = parse_qs(urlparse(zinnen[0]["url"]).query)
        assert qz["discipline"] == ["xc_ski"]
        assert qz["technique"] == ["classic"]
        assert qz["distance_km"] == ["62"]
        assert qz["race_date"] == ["2027-01-09"]
        assert qz["utm_source"] == ["xc-ski-labs"]
        assert qz["utm_medium"] == ["race-page"]
        assert qz["utm_campaign"] == ["endure_plan"]

        # Dual-technique race dynamically emits both classic and skate links
        assert "biela-stopa" not in ENDURE_PLAN_RACES
        biela = endure_plan_links(_load_race("biela-stopa"), today=TODAY, utm_medium="race-page", utm_content="hero")
        assert [item["technique"] for item in biela] == ["classic", "skate"]
        for item in biela:
            qb = parse_qs(urlparse(item["url"]).query)
            assert qb["utm_medium"] == ["race-page"]
            assert qb["utm_content"] == ["hero"]
            assert qb["distance_km"] == ["50"]
            assert qb["race_date"] == ["2027-02-06"]

    def test_transjurassienne_2027_uses_50km_on_both_days(self):
        race = _load_race("transjurassienne")
        links = endure_plan_links(race, today=TODAY)
        assert len(links) == 2
        for item in links:
            q = parse_qs(urlparse(item["url"]).query)
            assert q["distance_km"] == ["50"]
            assert q["race_date"] == ["2027-02-13" if item["technique"] == "classic" else "2027-02-14"]
            assert "50 km" in item["label"]

    @pytest.mark.parametrize("slug", ["gatineau-loppet", "finlandia-hiihto", "boulder-mountain-tour"])
    def test_flagship_overrides_preserved_until_phase3_date_backfill(self, slug):
        links = endure_plan_links(_load_race(slug), today=TODAY)
        assert links, f"Flagship override {slug} should still emit Endure link(s)"

    @pytest.mark.parametrize("slug", ["nordenskioldsloppet", "canadian-ski-marathon", "ski-north-ultra"])
    def test_ultras_over_90km_emit_no_endure_plan_links(self, slug):
        race = _load_race(slug)
        assert is_ultra_race(race) is True
        assert endure_plan_links(race, today=TODAY) == []
        assert endure_plan_url(race, today=TODAY) is None


class TestHeroLadderAndStickyCta:
    def test_stafettvasan_routes_each_plan_surface_to_manual_distance(self):
        race = _load_race("stafettvasan")
        assert race["vitals"]["distance_km"] == 90  # the team course
        assert endure_plan_links(race, today=TODAY) == []
        assert "distance_km" not in parse_qs(urlparse(endure_generic_signup_url(race)).query)
        for surface in (build_hero, build_product_ladder, build_sticky_cta, build_prep_kit_page):
            html = surface(race)
            assert 'href="/questionnaire/?race=stafettvasan"' in html
            assert "distance_km=90" not in html

    def test_hero_renders_endure_cta_for_eligible_le_90km_races(self):
        vasa_hero = build_hero(_load_race("vasaloppet"))
        assert 'class="gl-hero-cta"' in vasa_hero
        assert 'data-ga="endure_plan_click"' in vasa_hero
        assert 'data-surface="race-page"' in vasa_hero
        assert "utm_medium=race-page" in vasa_hero
        assert "utm_content=hero" in vasa_hero
        assert "discipline=xc_ski" in vasa_hero

        birkie_hero = build_hero(_load_race("american-birkebeiner"))
        assert birkie_hero.count('data-ga="endure_plan_click"') == 2
        assert "Classic 53 km" in birkie_hero
        assert "Skate 50 km" in birkie_hero

    def test_hero_renders_generic_endure_cta_for_undated_le_90km_race(self):
        undated = {
            "slug": "local-loppet",
            "name": "Local Loppet",
            "display_name": "Local Loppet",
            "tagline": "Fast tracks through the pines.",
            "vitals": {"distance_km": 42, "discipline": "skate", "country": "Norway"},
            "nordic_lab_rating": {"tier": 3, "overall_score": 58, "discipline": "skate"},
        }
        hero = build_hero(undated)
        assert 'class="gl-hero-cta"' in hero
        assert 'data-ga="endure_plan_click"' in hero
        assert 'data-surface="race-page"' in hero
        assert "https://endurelabs.app/sign-up?" in hero
        assert "discipline=xc_ski" in hero
        assert "race=local-loppet" in hero
        assert "utm_medium=race-page" in hero
        assert "utm_content=hero" in hero

    @pytest.mark.parametrize("slug", ["nordenskioldsloppet", "canadian-ski-marathon"])
    def test_ultras_route_hero_ladder_and_sticky_to_coaching(self, slug):
        race = _load_race(slug)
        hero = build_hero(race)
        assert 'href="/coaching/apply/"' in hero
        assert 'data-ga="hero_coaching_click"' in hero
        assert "endurelabs.app/sign-up" not in hero
        assert "/questionnaire/" not in hero

        ladder = build_product_ladder(race)
        assert 'class="gl-rung-btn apply" href="/coaching/apply/"' in ladder
        assert "/questionnaire/" not in ladder
        assert "endurelabs.app/sign-up" not in ladder

        sticky = build_sticky_cta(race)
        assert 'href="/coaching/apply/"' in sticky
        assert "/questionnaire/" not in sticky

    def test_sticky_cta_promotes_endure_and_offsets_above_consent_banner(self):
        sticky = build_sticky_cta(_load_race("vasaloppet"))
        assert "https://endurelabs.app/sign-up?" in sticky
        assert "utm_medium=sticky-bar" in sticky
        assert 'data-ga="endure_plan_click"' in sticky
        assert 'data-surface="sticky-bar"' in sticky
        assert "/questionnaire/" not in sticky

        css = build_css()
        assert "body.xl-consent-open .gl-sticky-cta" in css


class TestPrepKitMonetizationAndTracking:
    def test_prep_kit_has_endure_cta_coaching_noindex_and_ga4(self):
        html = build_prep_kit_page(_load_race("vasaloppet"))
        assert '<meta name="robots" content="noindex, follow">' in html
        assert '<body data-race-slug="vasaloppet">' in html
        assert "https://endurelabs.app/sign-up?" in html
        assert "utm_medium=prep-kit" in html
        assert 'data-ga="endure_plan_click"' in html
        assert 'data-surface="prep-kit"' in html
        assert 'href="/coaching/apply/"' in html
        assert 'class="endure-trial-offer"' in html
        assert 'href="/race/vasaloppet/"' in html
        assert get_ga4_head() in html
        assert get_consent_banner_html() in html

    def test_ultra_prep_kit_routes_to_coaching(self):
        html = build_prep_kit_page(_load_race("nordenskioldsloppet"))
        assert 'href="/coaching/apply/"' in html
        assert 'data-ga="prep_kit_coaching_click"' in html
        assert "utm_medium=prep-kit" not in html

    def test_capture_js_fires_prep_kit_unlock_before_redirect(self):
        js = build_capture_js()
        assert "gtag('event', 'prep_kit_unlock'" in js
        success_branch = js[js.index("data && data.success === true"):]
        assert success_branch.index("prep_kit_unlock") < success_branch.index("window.location.assign(kitUrl)")


class TestAnalyticsAndSuccessPage:
    def test_consent_emits_consent_mode_v2_and_delegated_ga_listener(self):
        head = get_ga4_head()
        banner = get_consent_banner_html()
        assert "gtag('consent','default'" in head
        assert f"https://www.googletagmanager.com/gtag/js?id={GA4_MEASUREMENT_ID}" in head
        assert "function gtag(){dataLayer.push(arguments)}" in head
        assert "e.target.closest('[data-ga]')" in banner
        assert "gtag('event',name,params)" in banner
        assert "xl-consent-open" in banner

    def test_training_plans_ctas_carry_data_ga_attributes(self, tmp_path):
        spec = importlib.util.spec_from_file_location(
            "tp_phase2", WORDPRESS_DIR / "generate_training_plans.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.OUTPUT_DIR = tmp_path
        mod.generate_page()
        html = (tmp_path / "training-plans" / "index.html").read_text(encoding="utf-8")
        assert html.count('data-ga="training_plan_cta"') == 4
        assert 'data-ga="endure_plan_click"' in html
        assert 'data-surface="training-plans"' in html

    def test_success_pages_embed_ga4_head_with_session_id_scrubbing_and_consent(self):
        import generate_success

        for html in (generate_success.build_page(), generate_success.build_plan_success_page()):
            assert get_ga4_head() in html
            assert get_consent_banner_html() in html
            assert "searchParams.delete('session_id')" in html
            assert "xlCheckoutSessionId" in html
