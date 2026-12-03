"""Tests for XC Ski Labs -> Endure `xc_ski` race handoff links."""
import json
import sys
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
RACE_DATA = ROOT / "race-data"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from scripts.endure_offer import (
    ENDURE_PLAN_RACES,
    ENDURE_SKI_EVENTS,
    endure_plan_links,
    endure_plan_url,
)
from scripts.generate_race_pages import build_product_ladder
from wordpress import plan_offer

TODAY = date(2026, 11, 30)


def _load_race(slug: str) -> dict:
    return json.loads((RACE_DATA / f"{slug}.json").read_text())["race"]


def test_all_configured_races_exist_and_emit_valid_xc_ski_links():
    assert len(ENDURE_PLAN_RACES) == 9
    total_links = 0
    for slug in sorted(ENDURE_PLAN_RACES):
        race = _load_race(slug)
        links = endure_plan_links(race, today=TODAY)
        assert len(links) == len(ENDURE_SKI_EVENTS[slug]), f"{slug} missing expected Endure links"
        for item in links:
            total_links += 1
            parsed = urlparse(item["url"])
            assert parsed.scheme == "https"
            assert parsed.netloc == "endurelabs.app"
            assert parsed.path == "/sign-up"
            q = parse_qs(parsed.query)
            assert q["discipline"] == ["xc_ski"]
            assert q["technique"][0] in ("classic", "skate", "skiathlon")
            assert q["utm_source"] == ["xc-ski-labs"]
            assert q["utm_medium"] == ["race-page"]
            assert q["utm_campaign"] == ["endure_plan"]
            km = float(q["distance_km"][0])
            assert 0 < km <= 90
            when = date.fromisoformat(q["race_date"][0])
            assert TODAY < when
    assert total_links == 13

    # cookie-race absorbed kananaskis-ski-marathon and derives its link dynamically
    cookie_links = endure_plan_links(_load_race("cookie-race"), today=TODAY)
    assert len(cookie_links) == 1
    qc = parse_qs(urlparse(cookie_links[0]["url"]).query)
    assert qc["race"] == ["cookie-race"]
    assert qc["race_date"] == ["2027-02-27"]
    assert qc["distance_km"] == ["45"]
    assert qc["technique"] == ["classic"]


def test_birkie_classic_and_skate_match_motoren_catalog_ids():
    birkie = _load_race("american-birkebeiner")
    classic_url = endure_plan_url(birkie, today=TODAY, technique="classic")
    skate_url = endure_plan_url(birkie, today=TODAY, technique="skate")
    assert classic_url and skate_url

    qc = parse_qs(urlparse(classic_url).query)
    assert qc["race"] == ["american-birkebeiner-classic"]
    assert qc["race_date"] == ["2027-02-27"]
    assert qc["distance_km"] == ["53"]
    assert qc["technique"] == ["classic"]

    qs = parse_qs(urlparse(skate_url).query)
    assert qs["race"] == ["american-birkebeiner-skate"]
    assert qs["race_date"] == ["2027-02-27"]
    assert qs["distance_km"] == ["50"]
    assert qs["technique"] == ["skate"]


def test_unconfigured_or_past_races_emit_no_links():
    assert endure_plan_links({"slug": "unknown-loppet"}, today=TODAY) == []
    assert endure_plan_url({"slug": "unknown-loppet"}, today=TODAY) is None
    birkie = _load_race("american-birkebeiner")
    assert endure_plan_links(birkie, today=date(2027, 2, 27)) == []
    assert endure_plan_links(birkie, today=date(2027, 3, 1)) == []


def test_product_ladder_promotes_endure_primary_and_routes_ultras_to_coaching():
    birkie_html = build_product_ladder(_load_race("american-birkebeiner"))
    assert "$24/MO" in birkie_html
    assert "$49.99" not in birkie_html
    assert 'href="/questionnaire/' not in birkie_html
    assert 'href="/coaching/apply/"' in birkie_html
    assert birkie_html.count('data-cta="endure_plan"') == 2
    assert "american-birkebeiner-classic" in birkie_html
    assert "american-birkebeiner-skate" in birkie_html
    assert "discipline=xc_ski" in birkie_html
    assert birkie_html.index("Endure Labs") < birkie_html.index("1:1 coaching")

    vasa_html = build_product_ladder(_load_race("vasaloppet"))
    assert vasa_html.count('data-cta="endure_plan"') == 1
    assert "distance_km=90" in vasa_html
    assert "technique=classic" in vasa_html

    # Undated <= 90 km race gets a frictionless generic Endure sign-up CTA
    other_html = build_product_ladder({"slug": "unlisted-loppet", "name": "Unlisted Loppet"})
    assert 'data-cta="endure_plan"' in other_html
    assert "https://endurelabs.app/sign-up?" in other_html
    assert "$24/MO" in other_html
    assert "$49.99" not in other_html

    # > 90 km ultra routes primary rung to 1:1 Coaching instead of Endure or /questionnaire/
    ultra_html = build_product_ladder(_load_race("nordenskioldsloppet"))
    assert 'data-cta="endure_plan"' not in ultra_html
    assert "/questionnaire/" not in ultra_html
    assert 'class="gl-rung-btn apply" href="/coaching/apply/"' in ultra_html
