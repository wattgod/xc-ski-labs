"""Tests for XC Ski Labs Endure Labs $24/mo pivot and existing subscriber terms.

As of 2026-12-01, Endure Labs ($24/mo, 14-day free trial, or $199/yr) is the
primary training-plan CTA across XC Ski Labs. Existing $49.99 4-week custom-plan
subscribers remain supported via /plan/manage and /terms/.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "wordpress"))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import generate_questionnaire as gq  # noqa: E402
import generate_training_plans as gtp  # noqa: E402
import plan_offer  # noqa: E402

BANNED = re.compile(
    r"\b(?:Matt|Matti|Claude|Codex|GPT|AI|coach-built|your coach|ask the coach)\b",
    re.I,
)


class TestPaymentPlan:
    @pytest.mark.parametrize("weeks,count,total,first", [
        (1, 1, 1250, 1250),
        (4, 1, 4999, 4999),
        (5, 2, 6249, 4999),
        (16, 4, 19996, 4999),
    ])
    def test_blocks_and_short_last_block(self, weeks, count, total, first):
        plan = plan_offer.payment_plan(weeks)
        assert plan["payment_count"] == count
        assert plan["total_cents"] == total
        assert plan["first_payment_cents"] == first

    def test_rejects_non_weeks(self):
        with pytest.raises(ValueError):
            plan_offer.payment_plan(0)

    def test_money(self):
        assert plan_offer.money(4999) == "$49.99"
        assert plan_offer.money(1250) == "$12.50"


class TestEndureTrainingPlansPage:
    @pytest.fixture(scope="class")
    def training_plans_html(self, tmp_path_factory):
        out = tmp_path_factory.mktemp("tp")
        gtp.OUTPUT_DIR = out
        gtp.generate_page()
        return (out / "training-plans" / "index.html").read_text(encoding="utf-8")

    def test_headline_list_and_fine_print(self, training_plans_html):
        text = plan_offer.visible_text(training_plans_html)
        assert gtp.ENDURE_HEADLINE in text
        for line in gtp.ENDURE_INCLUDED:
            assert line in text, line
        assert "$199/yr" in text
        assert "$16.58/mo" in text
        assert "$24/mo" in text
        assert "interval=year" in training_plans_html
        assert "Coach-Reviewed Hybrid" in text
        assert "$49.99 / four weeks" in text
        assert training_plans_html.index('id="price"') < training_plans_html.index('id="hybrid"')
        assert "/plan/manage" in training_plans_html

    def test_no_retired_offer_or_banned_words(self, training_plans_html):
        assert plan_offer.stale_offer_phrases(training_plans_html) == []
        assert "buy.stripe.com" not in training_plans_html
        text = plan_offer.visible_text(training_plans_html)
        assert not BANNED.search(text), BANNED.search(text)

    def test_jsonld_price(self, training_plans_html):
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>',
                      training_plans_html, re.S)
        assert m
        offer = json.loads(m.group(1).replace("<\\/", "</"))["offers"]
        assert offer["price"] == "24.00"
        assert offer["priceSpecification"]["billingDuration"] == 1
        assert offer["priceSpecification"]["unitCode"] == "MON"
        assert offer["url"].startswith("https://endurelabs.app/sign-up?")


class TestEndureQuestionnaireHandoff:
    def test_renders_endure_handoff_without_49_99_checkout(self):
        html = gq.render_page(gq.load_race_slug_map())
        assert "https://endurelabs.app/sign-up?" in html
        assert "$24/mo" in html
        assert "$49.99" not in html
        assert "/plan/manage" in html
        assert plan_offer.stale_offer_phrases(html) == []

    def test_race_prefill_single_values(self):
        row = {"n": "Vasaloppet", "ds": "2027: March 7", "d": 90, "di": "classic"}
        assert gq.race_prefill(row, date(2026, 12, 1)) == {
            "n": "Vasaloppet", "dt": "2027-03-07", "km": 90, "te": "classic",
        }


class TestSuccessAndTerms:
    def test_plan_success_page(self):
        import generate_success
        html = generate_success.build_plan_success_page()
        text = plan_offer.visible_text(html)
        assert "https://xcskilabs.com/training-plans/success/" in html
        assert not BANNED.search(text), BANNED.search(text)

    def test_terms_preserve_existing_subscriber_terms(self):
        import generate_terms
        terms = generate_terms.PLAN_TERMS
        assert "$49.99 every 4 weeks" in terms
        assert "$12.50 a week" in terms
        assert "14 days" in terms
        assert "Gravel God Cycling LLC" in terms
        assert "xcskilabs.com/plan/manage" in terms


class TestOtherPagesQuoteEndure:
    def test_race_page_ladder(self):
        import generate_race_pages
        ladder = generate_race_pages.build_product_ladder({"slug": "vasaloppet"})
        assert "$24/MO" in ladder
        assert "$49.99" not in ladder
        assert "https://endurelabs.app/sign-up?" in ladder
        assert plan_offer.stale_offer_phrases(ladder) == []

    def test_homepage(self):
        import generate_homepage
        html = generate_homepage.generate_homepage([])
        assert "$24/mo" in html
        assert "$49.99" not in html
        assert plan_offer.stale_offer_phrases(html) == []

    def test_goals_page(self):
        import generate_goals
        html = generate_goals.generate_page()
        assert "$24/mo" in html
        assert "$49.99" not in html
        assert "https://endurelabs.app/sign-up?" in html
        assert plan_offer.stale_offer_phrases(html) == []


class TestSearchMobileCountryWrapping:
    def test_search_mobile_css_does_not_break_country_names_mid_word(self):
        html = (PROJECT_ROOT / "web" / "nordic-lab-search.html").read_text(encoding="utf-8")
        media = html.split("@media (max-width: 720px)", 1)[1].split("</style>", 1)[0]
        assert "overflow-wrap: anywhere" not in media
        assert ".race-table td:nth-child(2) { overflow-wrap: normal; word-break: normal; }" in media
