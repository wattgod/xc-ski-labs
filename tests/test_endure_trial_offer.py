"""Subscription terms stay separate from the existing purchased-product ladder."""
import importlib.util
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "scripts/endure_offer.py"
spec = importlib.util.spec_from_file_location("endure_offer", MODULE)
offer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(offer)

def test_signup_has_source_campaign_and_no_entitlement_bypass():
    url = urlparse(offer.SIGNUP_URL)
    assert url.scheme == "https" and url.netloc == "endurelabs.app"
    assert url.path == "/sign-up"
    query = parse_qs(url.query)
    assert query["discipline"] == ["xc_ski"]
    assert query["utm_source"] == ["xc-ski-labs"]
    assert query["utm_campaign"] == ["endure_plan"]
    assert query["utm_medium"] == ["site-footer"]
    assert set(query) == {"discipline", "utm_source", "utm_medium", "utm_campaign", "utm_content"}

def test_offer_says_no_card_no_charge_and_who_it_is_for():
    text = offer.get_endure_offer_html()
    for disclosure in ["Try Endure for 14 days", "14 days free.", "No card required.", "Nothing is charged when the trial ends unless you choose a plan.", "For new Endure accounts.", "https://endurelabs.app/help"]:
        assert disclosure in text
    assert 'data-ga="endure_plan_click"' in text
    assert 'data-surface="site-footer"' in text
    assert "7 days" not in text
    assert 'aria-label="Endure training app"' in text
    assert "min-height:44px" in text
    assert "focus-visible" in text
    assert "&amp;utm_medium" in text

def test_generators_emit_offer_without_replacing_purchased_product_links():
    import sys
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "wordpress"))
    from scripts.generate_race_pages import build_footer
    from wordpress.generate_training_plans import build_footer as plans_footer
    from wordpress.generate_coaching import build_footer as coaching_footer
    from wordpress.generate_coaching_apply import build_footer as apply_footer
    for footer in [build_footer({}), plans_footer(), coaching_footer(), apply_footer()]:
        assert footer.count('class="endure-trial-offer"') == 1
        assert '/privacy/' in footer and '/terms/' in footer

def test_static_search_page_carries_the_same_offer():
    """The search page is static HTML uploaded as-is: keep its offer identical."""
    search = (ROOT / "web/nordic-lab-search.html").read_text(encoding="utf-8")
    assert offer.get_endure_offer_html().strip() in search
    assert "7 days" not in offer.get_endure_offer_html()


# The old card trial, in any wording. Since 2026-12-26 a new self-paid Endure
# account gets 14 days with no card (wattgod/endurelabs docs/PRICING.md).
OLD_CARD_TRIAL = re.compile(
    r"(?<!no )card required|\(card required\)|bills automatically|unless you cancel"
    r"|avoid a charge|before (?:the |your )?trial ends|7 days free|Endure for 7 days",
    re.I,
)
# Only text about the offer counts, never race prose ("time trial", "credit card required").
OFFER = re.compile(r"free trial|full-access trial|days free|endure labs|endurelabs|try endure", re.I)


def test_no_page_source_describes_the_old_card_trial():
    found = []
    for folder in ("scripts", "wordpress", "web"):
        for path in sorted((ROOT / folder).rglob("*")):
            if path.suffix not in {".py", ".html", ".js"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for m in OLD_CARD_TRIAL.finditer(text):
                if OFFER.search(text[max(0, m.start() - 200):m.end() + 200]):
                    found.append(f"{path.relative_to(ROOT)}: {m.group(0)}")
    assert found == []
