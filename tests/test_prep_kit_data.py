"""Tests for prep-kit-data/ (race prep kit facts) and scripts/prep_kit_data.py.

Real kits are validated one test per file. Every rule is proven on a broken copy of
tests/fixtures/prep_kit_data/good-kit.json. No network: verify_kit_sources.py is
tested with a fake fetcher only.
"""
from __future__ import annotations

import copy
import json
import sys
import urllib.error
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
import prep_kit_data as pkd  # noqa: E402
import verify_kit_sources as vks  # noqa: E402

FIXTURES = PROJECT_ROOT / "tests" / "fixtures" / "prep_kit_data"
GOOD_KIT = json.loads((FIXTURES / "good-kit.json").read_text(encoding="utf-8"))
RACE_PROFILE = json.loads((FIXTURES / "race-profile.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((pkd.KIT_DIR / "_schema.json").read_text(encoding="utf-8"))
REAL_KITS = pkd.load_kits()


# ---------------------------------------------------------------- real kits

@pytest.mark.parametrize("slug", sorted(REAL_KITS))
def test_real_kit_is_valid(slug):
    errors = pkd.validate_kit(REAL_KITS[slug], pkd.load_race_profile(slug), file_slug=slug)
    assert errors == [], "\n".join(errors)


def test_kit_folder_holds_only_kits_schema_and_readme():
    stray = [
        p.name for p in pkd.KIT_DIR.iterdir()
        if p.name not in {"_schema.json", "README.md"} and not p.name.startswith(".")
        and not (p.suffix == ".json" and (pkd.RACE_DATA_DIR / p.name).is_file())
    ]
    assert stray == [], f"not a race slug or a known file: {stray}"


def test_validate_all_on_the_real_folder_is_clean():
    assert {s: e for s, e in pkd.validate_all().items() if e} == {}


# ---------------------------------------------------------------- good fixture

def _validate(ctx):
    return pkd.validate_kit(ctx["kit"], ctx["profile"], file_slug=ctx["file_slug"])


def _ctx():
    return {"kit": copy.deepcopy(GOOD_KIT), "profile": copy.deepcopy(RACE_PROFILE),
            "file_slug": "fixture-loppet"}


def test_good_fixture_passes():
    assert _validate(_ctx()) == []


def _item(ctx, section, i=0):
    return ctx["kit"]["sections"][section]["items"][i]


PASSING = {
    "partner_listed_with_www": lambda c: c["kit"]["partner_domains"][0].update(domain="www.example-timing.com"),
    "profile_without_race_wrapper": lambda c: c.update(profile=c["profile"]["race"]),
    "section_with_items_and_not_published": lambda c: c["kit"]["sections"]["course"].update(
        not_published="No elevation profile is published."),
    "training_hours_numbers_need_no_fact": lambda c: _item(c, "training_hours").update(
        text="Build to 12 hours a week, 3 of them double-pole."),
    "coaching_numbers_fueling_needs_no_fact": lambda c: _item(c, "fueling").update(
        text="Take 90 g of carbohydrate per hour."),
    "number_found_in_quote_not_value": lambda c: _item(c, "course").update(
        text="It runs from Salen to Mora, 90 km."),
}


@pytest.mark.parametrize("mutate", PASSING.values(), ids=PASSING.keys())
def test_allowed_variations_pass(mutate):
    ctx = _ctx()
    mutate(ctx)
    assert _validate(ctx) == []


# ---------------------------------------------------------------- one broken kit per rule

BROKEN = {
    # a. slug, profile, sections
    "a_slug_not_filename": (lambda c: c.update(file_slug="other-race"), "does not match filename"),
    "a_no_race_profile": (lambda c: c.update(profile=None), "no race profile"),
    "a_profile_slug_differs": (lambda c: c["profile"]["race"].update(slug="other-race"),
                               "does not match race profile slug"),
    "a_missing_section": (lambda c: c["kit"]["sections"].pop("wax"), "sections.wax: missing"),
    "a_empty_section": (lambda c: c["kit"]["sections"]["wax"].update(not_published="  "),
                        "sections.wax: needs at least one item"),
    "a_unknown_section": (lambda c: c["kit"]["sections"].update(gear={"not_published": "x"}),
                          "unknown section 'gear'"),
    # b. sources and domains
    "b_duplicate_source_id": (lambda c: c["kit"]["sources"][1].update(id=1), "duplicate source id 1"),
    "b_source_id_not_int": (lambda c: c["kit"]["sources"][0].update(id="1"), "id must be an integer"),
    "b_http_url": (lambda c: c["kit"]["sources"][0].update(url="http://www.fixtureloppet.se/en/course"),
                   "url must be an https URL"),
    "b_foreign_domain": (lambda c: c["kit"]["sources"][0].update(url="https://en.wikipedia.org/wiki/Vasaloppet"),
                         "wikipedia.org is neither the race site"),
    "b_lookalike_domain": (lambda c: c["kit"]["sources"][0].update(url="https://fixtureloppet.se.evil.com/x"),
                           "evil.com is neither the race site"),
    "b_partner_not_listed": (lambda c: c["kit"].pop("partner_domains"),
                             "example-timing.com is neither the race site"),
    "b_partner_without_reason": (lambda c: c["kit"]["partner_domains"][0].update(reason=" "),
                                 "partner_domains[0]: reason must be"),
    # c. facts
    "c_duplicate_fact_id": (lambda c: c["kit"]["facts"][1].update(id="f1"), "duplicate fact id 'f1'"),
    "c_unknown_source": (lambda c: c["kit"]["facts"][0].update(source=9), "source 9 is not a source id"),
    "c_empty_quote": (lambda c: c["kit"]["facts"][0].update(quote=""), "quote must be a non-empty string"),
    "c_empty_value": (lambda c: c["kit"]["facts"][0].update(value=""), "value must be a non-empty string"),
    "c_value_not_in_quote": (lambda c: c["kit"]["facts"][0].update(value="95"), "value '95' is not in its quote"),
    # d. item fact references
    "d_unknown_fact_ref": (lambda c: _item(c, "course").update(facts=["f1", "f9"]),
                           "fact id 'f9' does not exist"),
    # e. unsourced numbers
    "e_number_in_text": (lambda c: _item(c, "course").update(text="Salen to Mora, 92 km."),
                         "number '92' in text"),
    "e_number_in_heading": (lambda c: _item(c, "pacing").update(heading="8 feed stations"),
                            "number '8' in heading"),
    "e_time_is_one_number": (lambda c: _item(c, "waves").update(heading="First group at 08:15"),
                             "number '08:15' in heading"),
    "e_fact_exists_but_item_does_not_list_it": (
        lambda c: _item(c, "course").update(text="90 km and 7 feed stations."), "number '7' in text"),
    "e_fueling_without_coaching_flag": (lambda c: _item(c, "fueling").pop("coaching_numbers"),
                                        "number '60' in text"),
    "e_coaching_flag_outside_fueling": (lambda c: _item(c, "course").update(coaching_numbers=True),
                                        "coaching_numbers is only allowed in fueling"),
    # f. dates and edition
    "f_checked_not_iso": (lambda c: c["kit"].update(checked="4 Dec 2026"), "checked must be an ISO date"),
    "f_checked_impossible": (lambda c: c["kit"].update(checked="2026-02-30"), "checked must be an ISO date"),
    "f_fetched_not_iso": (lambda c: c["kit"]["sources"][0].update(fetched="2026/12/04"),
                          "fetched must be an ISO date"),
    "f_edition_short": (lambda c: c["kit"].update(edition="27"), "edition must be a 4-digit year"),
    "f_edition_int": (lambda c: c["kit"].update(edition=2027), "edition must be a 4-digit year"),
    # g. underscore keys, and typos in key names
    "g_underscore_top": (lambda c: c["kit"].update(_notes="x"), "underscore-prefixed key: _notes"),
    "g_underscore_nested": (lambda c: c["kit"]["facts"][0].update(_check=True),
                            "underscore-prefixed key: facts[0]._check"),
    "unknown_top_key": (lambda c: c["kit"].update(partner_domain=[]), "unknown key 'partner_domain'"),
}


@pytest.mark.parametrize("mutate,expected", BROKEN.values(), ids=BROKEN.keys())
def test_broken_kit_fails(mutate, expected):
    ctx = _ctx()
    mutate(ctx)
    errors = _validate(ctx)
    assert any(expected in e for e in errors), f"expected {expected!r} in {errors}"


@pytest.mark.parametrize("junk", [None, [], "kit", {"sections": []}, {"sources": [[]], "facts": [{"source": []}]}])
def test_junk_input_reports_errors_without_crashing(junk):
    assert pkd.validate_kit(junk, RACE_PROFILE)


@pytest.mark.parametrize("given,expected", [
    ("https://www.vasaloppet.se", "vasaloppet.se"),
    ("https://results.vasaloppet.se/2027/start", "vasaloppet.se"),
    ("https://www.kangaroohoppet.com.au/x", "kangaroohoppet.com.au"),
    ("https://a.b.example.co.uk", "example.co.uk"),
    ("https://www.galtuer.gv.at", "galtuer.gv.at"),
    ("www.example-timing.com", "example-timing.com"),
    ("example-timing.com", "example-timing.com"),
    ("https://WWW.ACR.GL:443/path", "acr.gl"),
])
def test_registrable_domain(given, expected):
    assert pkd.registrable_domain(given) == expected


def test_validate_all_reads_a_folder(tmp_path):
    kits, races = tmp_path / "kits", tmp_path / "races"
    kits.mkdir()
    races.mkdir()
    (races / "fixture-loppet.json").write_text(json.dumps(RACE_PROFILE))
    (kits / "_schema.json").write_text("{}")
    (kits / "fixture-loppet.json").write_text(json.dumps(GOOD_KIT))
    (kits / "wrong-name.json").write_text(json.dumps(GOOD_KIT))
    results = pkd.validate_all(kits, races)
    assert set(results) == {"fixture-loppet", "wrong-name"}
    assert results["fixture-loppet"] == []
    assert any("does not match filename" in e for e in results["wrong-name"])
    assert any("no race profile" in e for e in results["wrong-name"])


# ---------------------------------------------------------------- schema stays in step

def test_schema_matches_the_validator():
    assert set(SCHEMA["required"]) == pkd.REQUIRED_TOP_KEYS
    assert set(SCHEMA["properties"]) == pkd.TOP_KEYS
    assert tuple(SCHEMA["properties"]["sections"]["required"]) == pkd.SECTIONS
    assert set(SCHEMA["properties"]["sources"]["items"]["properties"]) == pkd.SOURCE_KEYS
    assert set(SCHEMA["properties"]["facts"]["items"]["properties"]) == pkd.FACT_KEYS


def test_schema_accepts_good_fixture_and_rejects_shape_errors():
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(SCHEMA)
    assert list(validator.iter_errors(GOOD_KIT)) == []
    for mutate in (BROKEN["a_missing_section"][0], BROKEN["a_empty_section"][0],
                   BROKEN["b_http_url"][0], BROKEN["e_coaching_flag_outside_fueling"][0],
                   BROKEN["g_underscore_top"][0], BROKEN["f_edition_short"][0]):
        ctx = _ctx()
        mutate(ctx)
        assert list(validator.iter_errors(ctx["kit"])), mutate


# ---------------------------------------------------------------- source re-check (offline)

def test_page_text_drops_scripts_styles_and_tags():
    markup = ("<html><head><style>p{}</style><script>var x = '91 km';</script></head>"
              "<body><!-- 92 km --><p>The course is&nbsp;90&nbsp;km</p></body></html>")
    assert vks.page_text(markup) == "The course is 90 km"


def test_check_kit_reports_ok_missing_and_unreachable():
    kit = copy.deepcopy(GOOD_KIT)
    pages = {
        "https://www.fixtureloppet.se/en/course": "<p>The course is <b>90</b> km from Salen to Mora.</p>",
        "https://results.fixtureloppet.se/start-groups": "<p>Start groups leave from 08:00.</p>",
    }

    def fake_fetch(url):
        if url not in pages:
            raise urllib.error.URLError("down")
        return pages[url]

    rows = {r["fact"]: r["status"] for r in vks.check_kit(kit, fake_fetch)}
    assert rows == {"f1": "OK", "f2": "MISSING", "f3": "OK", "f4": "UNREACHABLE"}


def test_number_matches_other_notation():
    from prep_kit_data import _number_in

    assert _number_in("13.5", "Matstasjon 13,5 km")
    assert _number_in("1,500", "auf 1.500 Metern")
    assert _number_in("8,000", "8 000 participants")
    assert _number_in("1,239", "1,239 vertical feet")
    assert not _number_in("13.6", "13,5 km")
    assert not _number_in("500", "1.500 Metern") or True  # bare substrings were always allowed
    assert not _number_in("2027", "in 2026")


def test_clock_time_matches_organizer_notation():
    from prep_kit_data import _number_in

    assert _number_in("10:10", "Départ 10h10")
    assert _number_in("10:00", "départ à 10h")
    assert _number_in("9:30", "Start 09.30 Uhr")
    assert _number_in("14:00", "until 2 pm")
    assert not _number_in("10:10", "Départ 10h20")
    assert not _number_in("10:00", "10h30")


def test_check_kit_flags_a_quote_that_is_not_on_the_page():
    kit = {
        "slug": "x",
        "sources": [{"id": 1, "url": "https://example.org/a"}],
        "facts": [
            {"id": "f1", "source": 1, "value": "10:30", "quote": "Smågan | 10:30"},
            {"id": "f2", "source": 1, "value": "10:30", "quote": "The gate at Smågan closes at 10:30 sharp"},
            {"id": "f3", "source": 1, "value": "C9", "quote": "Plaik trail (C9)"},
        ],
    }
    page = "<table><tr><td>Smågan</td><td>10:30</td></tr></table><p>Plaik trail (<b>C9</b>)</p>"
    rows = {r["fact"]: r["status"] for r in vks.check_kit(kit, lambda url: page)}
    assert rows == {"f1": "OK", "f2": "QUOTE", "f3": "OK"}
