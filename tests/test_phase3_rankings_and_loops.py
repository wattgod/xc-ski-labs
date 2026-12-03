#!/usr/bin/env python3
"""Regression tests for Phase 3C: scoring unification, data/YouTube cleanup,
flagship freshness, full-site CI auto-deploy, and immune_check regen hardening.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
RACE_DATA_DIR = PROJECT_ROOT / "race-data"
WEB_DIR = PROJECT_ROOT / "web"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import generate_race_pages
import immune_check
import qc_new_profiles
from scoring import CRITERIA, CRITERIA_WEIGHTS, MAX_WEIGHTED_SCORE, _refresh_tier_note, calculate_overall_score, determine_tier


def _all_profile_paths() -> list[Path]:
    return sorted(p for p in RACE_DATA_DIR.glob("*.json") if p.name != "_schema.json")


def _load_race(slug: str) -> dict:
    return json.loads((RACE_DATA_DIR / f"{slug}.json").read_text(encoding="utf-8"))["race"]


# ── 1. Canonical Scoring Unification ────────────────────────────────────────


class TestScoringUnification:
    """scripts/scoring.py is the single source of truth for score + tier math."""

    def test_determine_tier_prestige_4_edge_cases(self):
        assert determine_tier(82, prestige=4) == 1
        assert determine_tier(71, prestige=4) == 2
        assert determine_tier(55, prestige=4) == 2
        assert determine_tier(40, prestige=4) == 3

    def test_qc_check_schema_passes_american_birkebeiner_and_key_flagships(self):
        for slug in (
            "american-birkebeiner",
            "finlandia-hiihto",
            "gatineau-loppet",
            "dolomitenlauf",
            "carpathian-ski-marathon",
        ):
            path = RACE_DATA_DIR / f"{slug}.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            errors = qc_new_profiles.check_schema(path, data)
            assert errors == [], f"{slug}: unexpected schema errors: {errors}"

    def test_qc_check_schema_passes_all_profiles(self):
        paths = _all_profile_paths()
        assert len(paths) == 224
        failures = []
        for path in paths:
            data = json.loads(path.read_text(encoding="utf-8"))
            errs = qc_new_profiles.check_schema(path, data)
            if errs:
                failures.append((path.stem, errs))
        assert failures == [], f"{len(failures)} profile(s) failed check_schema: {failures[:10]}"

    def test_no_duplicate_tier_calculators_in_validators(self):
        for rel in (
            "scripts/qc_new_profiles.py",
            "scripts/preflight.py",
            "scripts/generate_homepage.py",
            "tests/test_race_profiles.py",
        ):
            src = (PROJECT_ROOT / rel).read_text(encoding="utf-8")
            assert "determine_tier" in src, f"{rel} does not import determine_tier"
        for rel in (
            "scripts/qc_new_profiles.py",
            "scripts/preflight.py",
            "tests/test_race_profiles.py",
        ):
            src = (PROJECT_ROOT / rel).read_text(encoding="utf-8")
            assert "calculate_overall_score" in src, f"{rel} does not import calculate_overall_score"

    def test_weighted_scoring_weights_and_birkie_rankings(self):
        assert CRITERIA_WEIGHTS["altitude"] == 0.5
        assert CRITERIA_WEIGHTS["competitive_depth"] == 1.5
        assert all(
            CRITERIA_WEIGHTS[c] == 1.0
            for c in CRITERIA
            if c not in ("altitude", "competitive_depth")
        )
        assert MAX_WEIGHTED_SCORE == 70.0

        base = {c: 3 for c in CRITERIA}
        assert calculate_overall_score(base) == round((42.0 / 70.0) * 100)
        high_alt = {**base, "altitude": 5}
        assert calculate_overall_score(high_alt) == round((43.0 / 70.0) * 100)
        high_cd = {**base, "competitive_depth": 5}
        assert calculate_overall_score(high_cd) == round((45.0 / 70.0) * 100)

        birkie = _load_race("american-birkebeiner")["nordic_lab_rating"]["overall_score"]
        for lower_slug in (
            "stafettvasan",
            "oppet-spar",
            "alley-loop",
            "mammoth-marathon",
            "snow-mountain-ranch-stampede",
            "california-gold-rush",
            "owl-creek-chase",
        ):
            other = _load_race(lower_slug)["nordic_lab_rating"]["overall_score"]
            assert birkie > other, f"american-birkebeiner ({birkie}) should outrank {lower_slug} ({other})"

        assert _load_race("nattvasan")["nordic_lab_rating"]["tier"] >= 2

    def test_refresh_tier_note_prevents_contradictory_prose_and_stale_thresholds(self):
        p5_note = (
            "Score 74 places in TIER 2. Prestige 5 with score >= 75 would force T1 "
            "but score is 74, so p5 + score < 75 caps at T2."
        )
        promoted = _refresh_tier_note(p5_note, 74, 77, 2, 1)
        assert "77" in promoted and "TIER 1" in promoted
        assert "74" not in promoted and "caps at" not in promoted

        demoted = _refresh_tier_note("Score 77 (Prestige 5) confirms TIER 1.", 77, 73, 1, 2)
        assert "TIER 2" in demoted and "73" in demoted

        t2_note = _refresh_tier_note("Score 59 places in TIER 3 (>=45)", 59, 61, 3, 2)
        assert t2_note == "Score 61 places in TIER 2 (>=60)"

        senja_note = _load_race("summit-2-senja")["nordic_lab_rating"]["tier_note"]
        assert "score is 74" not in senja_note and "caps at" not in senja_note

        lakes = _load_race("city-of-lakes-loppet")
        assert lakes["vitals"]["date_specific"] == "2027: February 6-7"

    @pytest.mark.parametrize(
        "note,old_score,new_score,old_tier,new_tier,expected",
        [
            # Reviewer 2 Finding 2: old_score == boundary must not corrupt (>=60)/(>=45)/(>=80) or >= 60
            ("Score 60 places in TIER 2 (>=60)", 60, 40, 2, 4, "Score 40 places in TIER 4 (<45)"),
            ("Score 45 places in TIER 3 (>=45)", 45, 62, 3, 2, "Score 62 places in TIER 2 (>=60)"),
            ("Score 80 places in TIER 1 (>=80)", 80, 78, 1, 2, "Score 78 places in TIER 2 (>=60)"),
            ("Score 60 >= 60, TIER 2. No prestige override (prestige=2).", 60, 62, 2, 2, "Score 62 >= 60, TIER 2. No prestige override (prestige=2)."),
            # Challenger 2 Caveat + full 4x4 parenthetical/range threshold coverage
            ("Score 81 places in TIER 1 (>=80)", 81, 79, 1, 2, "Score 79 places in TIER 2 (>=60)"),
            ("Score 81 places in TIER 1 (>=80)", 81, 55, 1, 3, "Score 55 places in TIER 3 (>=45)"),
            ("Score 81 places in TIER 1 (>=80)", 81, 40, 1, 4, "Score 40 places in TIER 4 (<45)"),
            ("Score 44 places in TIER 4 range (<45)", 44, 48, 4, 3, "Score 48 places in TIER 3 range (>=45)"),
            ("Score 44 places in TIER 4 range (<45)", 44, 65, 4, 2, "Score 65 places in TIER 2 range (>=60)"),
            ("Score 44 places in TIER 4 range (<45)", 44, 82, 4, 1, "Score 82 places in TIER 1 range (>=80)"),
            ("Score 48 places in TIER 3 range (45-59)", 48, 40, 3, 4, "Score 40 places in TIER 4 range (<45)"),
            ("Score 66 places in TIER 2 range (60-79)", 66, 40, 2, 4, "Score 40 places in TIER 4 range (<45)"),
            ("Score 66 places in TIER 2 range (60-79)", 66, 82, 2, 1, "Score 82 places in TIER 1 range (>=80)"),
            # Inline non-parenthetical thresholds (engadin-la-diagonela / sumavsky-skimaraton patterns)
            ("Score 60 >= 60 qualifies for TIER 2", 60, 58, 2, 3, "Score 58 >= 45 qualifies for TIER 3"),
            ("Score >= 80 qualifies for TIER 1 on merit", 83, 78, 1, 2, "Score >= 60 qualifies for TIER 2 on merit"),
            # Boundary/substring guards on `= {old_score}` (prestige=2, decimal, single-digit)
            ("Score 55 >= 45 but < 60, TIER 3. No prestige override (prestige=2).", 2, 50, 3, 3, "Score 50 >= 45 but < 60, TIER 3. No prestige override (prestige=2)."),
            ("Weighted sum 33/70 = 47.14 in TIER 3", 47, 50, 3, 3, "Weighted sum 33/70 = 47.14 in TIER 3"),
            ("Weighted sum 34.5/70 = 49 in TIER 3", 49, 51, 3, 3, "Weighted sum 34.5/70 = 51 in TIER 3"),
        ],
    )
    def test_refresh_tier_note_threshold_and_boundary_edge_cases(
        self, note, old_score, new_score, old_tier, new_tier, expected
    ):
        assert _refresh_tier_note(note, old_score, new_score, old_tier, new_tier) == expected

    def test_cookie_race_merge_and_no_suspicious_live_profiles(self):
        assert not (RACE_DATA_DIR / "kananaskis-ski-marathon.json").exists()
        assert not (RACE_DATA_DIR / "jamtland-ski-marathon.json").exists()
        assert not (RACE_DATA_DIR / "pragelato-sestriere.json").exists()

        cookie = _load_race("cookie-race")
        assert cookie["vitals"]["website"] == "https://www.foothillsnordic.ca/cookie-race"
        assert cookie["vitals"]["date_specific"] == "2027: February 27"
        assert cookie["vitals"]["discipline"] == "classic"
        assert cookie["nordic_lab_rating"]["discipline"] == "classic"
        assert cookie["vitals"]["founded"] == 1978
        assert cookie["vitals"]["distance_options"] == ["45km", "24km", "15km"]

        erz = _load_race("erzgebirge-24h")
        assert erz["vitals"]["website"] == "https://www.24-stunden-ski.de/"

        ex_dir = PROJECT_ROOT / "data" / "existence-check-results"
        suspicious = []
        for path in _all_profile_paths():
            ex_file = ex_dir / path.name
            if ex_file.exists():
                ex = json.loads(ex_file.read_text(encoding="utf-8"))
                status = ex.get("result", {}).get("status")
                if status in ("SUSPICIOUS", "FICTIONAL"):
                    suspicious.append((path.stem, status))
        assert suspicious == [], f"Active profiles have unresolved existence status: {suspicious}"


# ── 2. YouTube Pipeline Keys, Source Registry & Placeholder Cleanup ─────────


class TestYouTubeAndSourcesCleanup:
    """No broken nordic_rating keys, no YouTube URLs in Sources, no coming-soon box."""

    @pytest.mark.parametrize("script_name", [
        "youtube_enrich.py",
        "youtube_extract_intel.py",
        "youtube_research.py",
    ])
    def test_no_nonexistent_nordic_rating_key(self, script_name: str):
        src = (SCRIPTS_DIR / script_name).read_text(encoding="utf-8")
        assert "nordic_rating" not in src, f"{script_name} still references nonexistent nordic_rating"
        assert "nordic_lab_rating" in src, f"{script_name} should read nordic_lab_rating"

    def test_cleaned_races_contain_zero_wrong_sport_or_wrong_continent_videos(self):
        forbidden_ids = {
            "vasaloppet": {"JoCnXWUYRXc", "70dlHnC00Fs"},
            "furusjoen-rundt": {"PZ-fa2doEMo", "HOuJAZK5ndU", "QGrZmBe1byo"},
            "california-gold-rush": {"nkggB2p--6E", "hgOp9YDVpR8", "JnpkVO1uhm4"},
            "mammoth-marathon": {"7mp2XCcFPCY", "ZQMIA3SWWNU"},
            "vantaa-hiihto": {"ptgR7tn_1Ow"},
            "ushuaia-loppet": {"OFj4M4xTzv8"},
        }
        wrong_sport_title_re = re.compile(
            r"\b(MTB|Mountain\s*Bike|Mountain\s*Biking|Trail\s*Run|"
            r"Altitude\s*Running|Nordic\s*Running|Bikes\s*On\s*Ice|FATBIKE)\b",
            re.IGNORECASE,
        )
        for slug, bad_ids in forbidden_ids.items():
            race = _load_race(slug)
            videos = race.get("youtube_data", {}).get("videos", [])
            present_ids = {v.get("video_id") for v in videos}
            assert not (present_ids & bad_ids), f"{slug} still contains purged video(s): {present_ids & bad_ids}"
            for v in videos:
                title = v.get("title") or ""
                assert not wrong_sport_title_re.search(title), f"{slug} still has wrong-sport title: {title!r}"

        # Also guard all 227 profiles against obvious wrong-sport titles.
        offenders = []
        for path in _all_profile_paths():
            race = json.loads(path.read_text(encoding="utf-8"))["race"]
            for v in race.get("youtube_data", {}).get("videos", []):
                title = v.get("title") or ""
                if wrong_sport_title_re.search(title):
                    offenders.append((path.stem, v.get("video_id"), title))
        assert offenders == [], f"Wrong-sport video titles remain: {offenders}"

    def test_generate_race_pages_excludes_youtube_from_sources_and_omits_placeholder(self):
        vasa = _load_race("vasaloppet")
        assert vasa.get("youtube_data", {}).get("videos"), "vasaloppet should still have valid ski videos"
        source_entries = generate_race_pages._source_entries(vasa)
        assert source_entries, "vasaloppet must still have its official website source"
        for _label, url in source_entries:
            assert "youtube.com" not in url.lower() and "youtu.be" not in url.lower(), (
                f"YouTube URL leaked into Sources: {url}"
            )

        sources_html = generate_race_pages.build_sources(vasa)
        assert "youtube.com" not in sources_html.lower()
        assert "youtu.be" not in sources_html.lower()

        # Profile with zero videos must not render a coming-soon placeholder.
        empty_video_race = _load_race("carpathian-ski-marathon")
        assert empty_video_race.get("youtube_data", {}).get("videos") == []
        assert generate_race_pages.build_youtube_placeholder(empty_video_race) == ""
        page_html = generate_race_pages.generate_page(empty_video_race)
        assert "VIDEO ENRICHMENT COMING SOON" not in page_html


# ── 3. Flagship Data Freshness & Schema Integrity ───────────────────────────


class TestFlagshipFreshnessAndSchema:
    """Backfilled 2027 dates emit SportsEvent JSON-LD; carpathian website normalized."""

    @pytest.mark.parametrize("slug,expected_date_specific,expected_iso", [
        ("gatineau-loppet", "2027: February 20", "2027-02-20"),
        ("finlandia-hiihto", "2027: February 20", "2027-02-20"),
        ("boulder-mountain-tour", "2027: February 6", "2027-02-06"),
    ])
    def test_flagships_have_2027_dates_and_emit_sports_event_jsonld(
        self, slug: str, expected_date_specific: str, expected_iso: str
    ):
        race = _load_race(slug)
        assert race["vitals"].get("date_specific") == expected_date_specific

        ld_html = generate_race_pages.build_jsonld(race, today=date(2026, 11, 30))
        match = re.search(
            r'<script type="application/ld\+json">(.*?)</script>', ld_html, re.DOTALL
        )
        assert match, f"{slug}: missing JSON-LD script block"
        graph = json.loads(match.group(1).replace("<\\/", "</"))["@graph"]
        events = [node for node in graph if node.get("@type") == "SportsEvent"]
        reviews = [node for node in graph if node.get("@type") == "Review"]
        assert len(events) == 1, f"{slug}: expected SportsEvent node"
        assert events[0]["startDate"] == expected_iso
        assert len(reviews) == 1, f"{slug}: expected Review node"

        goal_html = generate_race_pages.build_goal_card(race)
        assert goal_html, f"{slug}: expected Goal Card to render with 2027 date"

    def test_carpathian_ski_marathon_website_normalized_and_indexed(self):
        race = _load_race("carpathian-ski-marathon")
        vitals = race["vitals"]
        assert vitals.get("website") == "https://klk.com.ua/"
        assert "official_website_url" not in vitals

        index = json.loads((WEB_DIR / "race-index.json").read_text(encoding="utf-8"))
        entry = next(r for r in index["races"] if r["s"] == "carpathian-ski-marathon")
        assert entry.get("w") == "https://klk.com.ua/"


# ── 4. Full-Site CI Auto-Deploy & immune_check.py Hardening ─────────────────


class TestAutoDeployWorkflowAndImmuneCheck:
    """deploy.yml auto-deploys full-site on push to main; immune_check flags regen failures."""

    def test_deploy_workflow_yaml_triggers_and_full_site_target(self):
        workflow_path = PROJECT_ROOT / ".github" / "workflows" / "deploy.yml"
        workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
        triggers = workflow.get("on") or workflow.get(True)
        assert isinstance(triggers, dict)

        # Push trigger on main with path filters
        assert "push" in triggers, "deploy.yml must trigger on push to main"
        push_cfg = triggers["push"]
        assert "main" in push_cfg.get("branches", [])
        paths = set(push_cfg.get("paths", []))
        for expected_path in (
            "race-data/**",
            "scripts/generate_*.py",
            "scripts/endure_offer.py",
            "scripts/consent.py",
            "scripts/scoring.py",
            "wordpress/**",
            "web/**",
            "data/**",
        ):
            assert expected_path in paths, f"deploy.yml push.paths missing {expected_path}"

        # workflow_dispatch includes full-site option
        dispatch_options = triggers["workflow_dispatch"]["inputs"]["target"]["options"]
        assert "full-site" in dispatch_options

        # Job env defaults TARGET to full-site on push
        job = workflow["jobs"]["deploy"]
        assert "full-site" in str(job["env"]["TARGET"])

        # Steps build all generators and deploy full-site with --sync-search, --sync-course, --purge-cache
        steps = {s.get("name"): s for s in job["steps"] if isinstance(s, dict)}
        build_run = steps["Build"]["run"]
        for gen in (
            "scripts/generate_race_index.py",
            "scripts/generate_race_pages.py",
            "scripts/generate_prep_kit.py",
            "scripts/generate_homepage.py",
            "scripts/generate_sitemap.py",
            "scripts/generate_guide.py",
            "scripts/generate_feeds.py",
            "scripts/generate_llms_txt.py",
            "wordpress/generate_training_plans.py",
            "wordpress/generate_success.py",
            "wordpress/generate_questionnaire.py",
            "wordpress/generate_terms.py",
            "wordpress/generate_coaching.py",
            "wordpress/generate_coaching_apply.py",
            "wordpress/generate_consulting.py",
            "wordpress/generate_consult_intake.py",
            "wordpress/generate_consult_confirmed.py",
            "wordpress/generate_course.py",
            "wordpress/generate_goals.py",
            "wordpress/generate_about.py",
            "wordpress/generate_methodology.py",
            "wordpress/generate_privacy.py",
            "wordpress/generate_exit_interview.py",
        ):
            assert gen in build_run, f"deploy.yml Build step missing {gen}"

        full_deploy_step = steps.get("Deploy full site")
        assert full_deploy_step is not None, "deploy.yml missing 'Deploy full site' step"
        deploy_run = full_deploy_step["run"]
        for flag in ("--sync-search", "--sync-course", "--sync-pages", "--purge-cache"):
            assert flag in deploy_run, f"Deploy full site step missing {flag}"

    def test_immune_check_reports_red_when_regen_generator_fails(self, monkeypatch, tmp_path):
        fake_fail = subprocess.CompletedProcess(
            args=["python3", "scripts/generate_race_pages.py"],
            returncode=2,
            stdout="",
            stderr="Traceback: boom\n",
        )
        monkeypatch.setattr(immune_check.subprocess, "run", lambda *a, **k: fake_fail)
        monkeypatch.setattr(immune_check, "run_preflight", lambda regen: [])
        monkeypatch.setattr(immune_check, "check_money_path_wiring", lambda: [])
        monkeypatch.setattr(immune_check, "check_fuzzy_duplicates", lambda: [])
        monkeypatch.setattr(immune_check, "load_baseline", lambda: set())
        monkeypatch.setattr(immune_check, "IMMUNE_DIR", tmp_path)
        monkeypatch.setattr(immune_check, "REPORT_FILE", tmp_path / "report.json")
        monkeypatch.setattr(immune_check, "SCANS_FILE", tmp_path / "scans.jsonl")
        monkeypatch.setattr(sys, "argv", ["immune_check.py", "--regen", "--json", "--fail-on", "red"])

        rc = immune_check.main()
        assert rc == 1
        report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
        regen_findings = [f for f in report["findings"] if f["code"] == "regen-failed"]
        assert regen_findings, "Expected RED regen-failed finding when generator exits non-zero"
        assert all(f["lane"] == immune_check.RED for f in regen_findings)
