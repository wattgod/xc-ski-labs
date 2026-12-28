"""Regression tests for Wave 1 reliability & false-green fixes.

Covers:
1. scripts/qc_new_profiles.py:
   - Stage 3 fact-check WRONG (live & cached) and exception fail QC
   - Stage 2 existence rejects UNKNOWN / malformed statuses (only CONFIRMED/LIKELY pass)
   - normalize_profile does not resurrect overly long http:// URLs via stale local var
   - Missing PERPLEXITY_API_KEY without --dry-run exits 1 instead of silently passing
   - Explicit --dry-run labels output as schema-only dry run
2. scripts/check_links.py:
   - Default unlimited (--max-urls 0) checks all ~470+ URLs including vasaloppet
   - Explicit --max-urls cap prints exact coverage and does not claim "All links alive."
   - Callers (immune_check.py, link-check.yml) do not hardcode --max-urls 300
3. scripts/immune_check.py:
   - 100% WAF blackout on live link check or prep-kit coverage emits RED (never baselined)
   - Partial WAF noise stays YELLOW and baselined as before
4. wordpress/generate_coaching_apply.py:
   - Draft cleared on pagehide only when submitted is true (not on submit)
   - No blind 5s setTimeout button re-enable; resets on pageshow when event.persisted
5. AbortController 20s timeouts + 650ms confirmation beat:
   - scripts/generate_race_pages.py prep-kit gate
   - wordpress/generate_consulting.py checkout form
   - wordpress/generate_consult_intake.py intake form
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
WORDPRESS_DIR = PROJECT_ROOT / "wordpress"

for d in (SCRIPTS_DIR, WORDPRESS_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import check_links  # noqa: E402
import generate_coaching_apply  # noqa: E402
import generate_consult_intake  # noqa: E402
import generate_consulting  # noqa: E402
import generate_race_pages  # noqa: E402
import immune_check  # noqa: E402
import qc_new_profiles  # noqa: E402
from scoring import CRITERIA, calculate_overall_score, determine_tier  # noqa: E402


def _make_valid_profile(slug: str = "test-nordic-loppet", website: str | None = "https://example.com") -> dict:
    rating = {c: 3 for c in CRITERIA}
    score = calculate_overall_score(rating)
    rating["overall_score"] = score
    rating["tier"] = determine_tier(score, rating["prestige"])
    return {
        "race": {
            "slug": slug,
            "name": "Test Nordic Loppet",
            "vitals": {
                "country": "Norway",
                "discipline": "classic",
                "distance_km": 50,
                "website": website,
            },
            "nordic_lab_rating": rating,
        }
    }


def _write_profile(tmp_path: Path, data: dict) -> Path:
    slug = data["race"]["slug"]
    path = tmp_path / f"{slug}.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def _assert_valid_js(js_source: str) -> None:
    cleaned = re.sub(r"</?script[^>]*>", "", js_source)
    result = subprocess.run(
        ["node", "-e", f"new Function({repr(cleaned)})"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, f"JS syntax error: {result.stderr}"


# ── 1. scripts/qc_new_profiles.py ───────────────────────────────────────────


class TestQcNewProfiles:
    def test_fact_check_wrong_fails_live_branch(self, monkeypatch, tmp_path):
        path = _write_profile(tmp_path, _make_valid_profile())
        monkeypatch.setattr(qc_new_profiles, "EXISTENCE_DIR", tmp_path / "exist")
        monkeypatch.setattr(qc_new_profiles, "FACT_CHECK_DIR", tmp_path / "facts")
        monkeypatch.setattr(qc_new_profiles.time, "sleep", lambda _: None)
        monkeypatch.setattr(
            qc_new_profiles,
            "check_existence",
            lambda api_key, name, country, slug: ("CONFIRMED", {"status": "CONFIRMED", "evidence_count": 4}),
        )
        monkeypatch.setattr(
            qc_new_profiles,
            "check_facts",
            lambda api_key, name, country, facts, slug: (
                {"distance_km": {"status": "WRONG", "correct_value": 42, "source_url": "https://example.com"}},
                {},
            ),
        )
        passed, report = qc_new_profiles.run_qc(path, api_key="test-key", dry_run=False)
        assert passed is False
        assert report["stages"]["fact_check"]["passed"] is False
        assert report["stages"]["fact_check"]["wrong_fields"] == ["distance_km"]

    def test_fact_check_wrong_fails_cached_branch(self, monkeypatch, tmp_path):
        path = _write_profile(tmp_path, _make_valid_profile())
        exist_dir = tmp_path / "exist"
        fact_dir = tmp_path / "facts"
        exist_dir.mkdir()
        fact_dir.mkdir()
        (exist_dir / "test-nordic-loppet.json").write_text(
            json.dumps({"result": {"status": "CONFIRMED"}}), encoding="utf-8"
        )
        (fact_dir / "test-nordic-loppet.json").write_text(
            json.dumps({"results": {"distance_km": {"status": "WRONG", "correct_value": 42}}}),
            encoding="utf-8",
        )
        monkeypatch.setattr(qc_new_profiles, "EXISTENCE_DIR", exist_dir)
        monkeypatch.setattr(qc_new_profiles, "FACT_CHECK_DIR", fact_dir)

        passed, report = qc_new_profiles.run_qc(path, api_key=None, dry_run=True)
        assert passed is False
        assert report["stages"]["fact_check"]["passed"] is False
        assert report["stages"]["fact_check"]["wrong_fields"] == ["distance_km"]

    def test_fact_check_exception_fails_qc(self, monkeypatch, tmp_path):
        path = _write_profile(tmp_path, _make_valid_profile())
        monkeypatch.setattr(qc_new_profiles, "EXISTENCE_DIR", tmp_path / "exist")
        monkeypatch.setattr(qc_new_profiles, "FACT_CHECK_DIR", tmp_path / "facts")
        monkeypatch.setattr(qc_new_profiles.time, "sleep", lambda _: None)
        monkeypatch.setattr(
            qc_new_profiles,
            "check_existence",
            lambda api_key, name, country, slug: ("CONFIRMED", {"status": "CONFIRMED", "evidence_count": 3}),
        )

        def boom(*args, **kwargs):
            raise RuntimeError("Perplexity 503")

        monkeypatch.setattr(qc_new_profiles, "check_facts", boom)

        passed, report = qc_new_profiles.run_qc(path, api_key="test-key", dry_run=False)
        assert passed is False
        assert report["stages"]["fact_check"] == {"passed": False, "status": "ERROR"}

    @pytest.mark.parametrize("bad_status", ["UNKNOWN", "", None, "MAYBE", "SUSPICIOUS", "FICTIONAL"])
    def test_existence_rejects_non_confirmed_statuses(self, monkeypatch, tmp_path, bad_status):
        path = _write_profile(tmp_path, _make_valid_profile())
        monkeypatch.setattr(qc_new_profiles, "EXISTENCE_DIR", tmp_path / "exist")
        monkeypatch.setattr(qc_new_profiles, "FACT_CHECK_DIR", tmp_path / "facts")
        monkeypatch.setattr(
            qc_new_profiles,
            "check_existence",
            lambda api_key, name, country, slug: (bad_status, {"status": bad_status, "evidence_count": 0}),
        )
        passed, report = qc_new_profiles.run_qc(path, api_key="test-key", dry_run=False)
        assert passed is False
        assert report["stages"]["existence"]["passed"] is False

    @pytest.mark.parametrize("good_status", ["CONFIRMED", "LIKELY"])
    def test_existence_confirmed_and_likely_pass(self, monkeypatch, tmp_path, good_status):
        path = _write_profile(tmp_path, _make_valid_profile())
        monkeypatch.setattr(qc_new_profiles, "EXISTENCE_DIR", tmp_path / "exist")
        monkeypatch.setattr(qc_new_profiles, "FACT_CHECK_DIR", tmp_path / "facts")
        monkeypatch.setattr(qc_new_profiles.time, "sleep", lambda _: None)
        monkeypatch.setattr(
            qc_new_profiles,
            "check_existence",
            lambda api_key, name, country, slug: (good_status, {"status": good_status, "evidence_count": 3}),
        )
        monkeypatch.setattr(
            qc_new_profiles,
            "check_facts",
            lambda api_key, name, country, facts, slug: (
                {"distance_km": {"status": "CORRECT", "correct_value": None}},
                {},
            ),
        )
        passed, report = qc_new_profiles.run_qc(path, api_key="test-key", dry_run=False)
        assert passed is True
        assert report["stages"]["existence"]["passed"] is True
        assert report["stages"]["fact_check"]["passed"] is True

    def test_normalize_profile_does_not_resurrect_long_http_url(self, tmp_path):
        long_http = "http://example.com/" + ("a" * 120)
        data = _make_valid_profile(website=long_http)
        path = _write_profile(tmp_path, copy.deepcopy(data))

        fixes = qc_new_profiles.normalize_profile(path, data)
        assert data["race"]["vitals"]["website"] is None
        assert any("cleaned website" in f for f in fixes)
        assert not any("upgraded website" in f for f in fixes)

        reloaded = json.loads(path.read_text(encoding="utf-8"))
        assert reloaded["race"]["vitals"]["website"] is None

    def test_normalize_profile_short_http_url_upgrades_to_https(self, tmp_path):
        data = _make_valid_profile(website="http://example.com/race")
        path = _write_profile(tmp_path, copy.deepcopy(data))

        fixes = qc_new_profiles.normalize_profile(path, data)
        assert data["race"]["vitals"]["website"] == "https://example.com/race"
        assert "upgraded website to https" in fixes

    def test_missing_api_key_without_dry_run_exits_1(self, monkeypatch, tmp_path, capsys):
        _write_profile(tmp_path, _make_valid_profile())
        monkeypatch.setattr(qc_new_profiles, "RACE_DATA_DIR", tmp_path)
        monkeypatch.setattr(qc_new_profiles, "load_env", lambda: None)
        monkeypatch.delenv("PERPLEXITY_API_KEY", raising=False)
        monkeypatch.setattr(sys, "argv", ["qc_new_profiles.py", "--slug", "test-nordic-loppet"])

        with pytest.raises(SystemExit) as exc:
            qc_new_profiles.main()
        assert exc.value.code == 1
        out = capsys.readouterr().out
        assert "PERPLEXITY_API_KEY" in out
        assert "--dry-run" in out
        assert "All profiles passed QC" not in out

    def test_explicit_dry_run_labels_schema_only_output(self, monkeypatch, tmp_path, capsys):
        _write_profile(tmp_path, _make_valid_profile())
        monkeypatch.setattr(qc_new_profiles, "RACE_DATA_DIR", tmp_path)
        monkeypatch.setattr(qc_new_profiles, "EXISTENCE_DIR", tmp_path / "exist")
        monkeypatch.setattr(qc_new_profiles, "FACT_CHECK_DIR", tmp_path / "facts")
        monkeypatch.setattr(qc_new_profiles, "load_env", lambda: None)
        monkeypatch.delenv("PERPLEXITY_API_KEY", raising=False)
        monkeypatch.setattr(sys, "argv", ["qc_new_profiles.py", "--slug", "test-nordic-loppet", "--dry-run"])

        qc_new_profiles.main()
        out = capsys.readouterr().out
        assert "Schema-only dry run passed (existence & fact-check skipped)" in out
        assert "All profiles passed QC" not in out


# ── 2. scripts/check_links.py ───────────────────────────────────────────────


class _FakeResp:
    def __init__(self, status: int = 200, body: bytes = b"<html></html>"):
        self.status = status
        self.headers = {"Content-Type": "text/html"}
        self._body = body

    def read(self, n: int = -1) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TestCheckLinksCoverage:
    def test_default_max_urls_covers_all_470_urls_including_vasaloppet(self, monkeypatch, capsys):
        assert check_links.DEFAULT_MAX_URLS >= 500
        seeded = {f"https://xcskilabs.com/race/race-{i:03d}/" for i in range(470)}
        vasaloppet = "https://xcskilabs.com/race/vasaloppet/"
        seeded.add(vasaloppet)
        probed: list[str] = []

        def fake_urlopen(req, timeout=15):
            probed.append(req.full_url)
            return _FakeResp(200)

        monkeypatch.setattr(check_links, "load_sitemap_urls", lambda delay: (seeded, "local", None))
        monkeypatch.setattr(check_links, "extract_generator_hrefs", lambda: set())
        monkeypatch.setattr(check_links, "race_sample_from_sitemap", lambda urls, n: [])
        monkeypatch.setattr(check_links.time, "sleep", lambda s: None)
        monkeypatch.setattr(check_links, "_challenge_budget", check_links.CHALLENGE_RETRY_BUDGET)
        monkeypatch.setattr(check_links.urllib.request, "urlopen", fake_urlopen)
        monkeypatch.setattr(sys, "argv", ["check_links.py", "--race-sample-size", "0", "--delay", "0"])

        rc = check_links.main()
        out = capsys.readouterr().out
        assert rc == 0
        assert vasaloppet in probed
        assert len(probed) >= 471
        assert "All links alive." in out

    def test_capped_max_urls_reports_exact_coverage_not_all_alive(self, monkeypatch, capsys):
        seeded = {f"https://xcskilabs.com/race/race-{i:02d}/" for i in range(10)}

        monkeypatch.setattr(check_links, "load_sitemap_urls", lambda delay: (seeded, "local", None))
        monkeypatch.setattr(check_links, "extract_generator_hrefs", lambda: set())
        monkeypatch.setattr(check_links, "race_sample_from_sitemap", lambda urls, n: [])
        monkeypatch.setattr(check_links.time, "sleep", lambda s: None)
        monkeypatch.setattr(check_links, "_challenge_budget", check_links.CHALLENGE_RETRY_BUDGET)
        monkeypatch.setattr(check_links.urllib.request, "urlopen", lambda req, timeout=15: _FakeResp(200))
        monkeypatch.setattr(
            sys, "argv", ["check_links.py", "--max-urls", "5", "--race-sample-size", "0", "--delay", "0"]
        )

        rc = check_links.main()
        out = capsys.readouterr().out
        total = len(seeded | set(check_links.EXTRA_URLS))
        unchecked = total - 5
        assert rc == 0
        assert f"Checked 5 of {total} URLs ({unchecked} unchecked)" in out
        assert "All links alive." not in out

    def test_callers_do_not_cap_at_300(self):
        immune_src = (SCRIPTS_DIR / "immune_check.py").read_text(encoding="utf-8")
        workflow_src = (PROJECT_ROOT / ".github" / "workflows" / "link-check.yml").read_text(encoding="utf-8")
        assert '"--max-urls", "300"' not in immune_src
        assert "--max-urls 300" not in workflow_src


# ── 3. scripts/immune_check.py ──────────────────────────────────────────────


class TestImmuneCheckBlackout:
    def test_live_link_check_100_percent_blackout_is_red_and_never_baselined(self, monkeypatch, capsys):
        seeded = {"https://xcskilabs.com/race/alpha/", "https://xcskilabs.com/race/vasaloppet/"}
        monkeypatch.setattr(check_links, "load_sitemap_urls", lambda delay: (seeded, "local", 202))
        monkeypatch.setattr(check_links, "extract_generator_hrefs", lambda: set())
        monkeypatch.setattr(check_links, "race_sample_from_sitemap", lambda urls, n: [])
        monkeypatch.setattr(check_links.time, "sleep", lambda s: None)
        monkeypatch.setattr(check_links, "_challenge_budget", 0)
        monkeypatch.setattr(check_links.urllib.request, "urlopen", lambda req, timeout=15: _FakeResp(202))
        monkeypatch.setattr(sys, "argv", ["check_links.py", "--race-sample-size", "0", "--delay", "0"])

        rc = check_links.main()
        out = capsys.readouterr().out
        assert rc == 2
        assert "Verified cleanly: 0 of " in out

        fake = SimpleNamespace(stdout=out, stderr="", returncode=rc)
        monkeypatch.setattr(immune_check.subprocess, "run", lambda *a, **k: fake)
        findings = immune_check.run_live_link_check()

        assert len(findings) == 1
        assert findings[0].code == "live-check-total-blackout"
        assert findings[0].lane == immune_check.RED

        # Even if someone tried to put its code/fingerprint in baseline, RED is never baselined
        baseline = {"live-check-challenged", "live-check-total-blackout", immune_check.fingerprint(findings[0])}
        immune_check.mark_new(findings, baseline)
        assert findings[0].new is True

    def test_live_link_check_partial_waf_stays_yellow_and_baselined(self, monkeypatch):
        stdout = (
            "Sitemap source: https://xcskilabs.com/sitemap.xml\n"
            "Checked 10 of 10 live race sample pages\n"
            "Checked 2 CTA URLs + 400 discovered URLs\n"
            "Verified cleanly: 398 of 402 probed URLs\n"
            "\nWAF-CHALLENGED (4): still behind SiteGround's bot challenge\n"
            "   202  https://xcskilabs.com/race/a/\n"
            "   202  https://xcskilabs.com/race/b/\n"
            "No dead links found, but the scan is INCONCLUSIVE.\n"
        )
        fake = SimpleNamespace(stdout=stdout, stderr="", returncode=2)
        monkeypatch.setattr(immune_check.subprocess, "run", lambda *a, **k: fake)
        findings = immune_check.run_live_link_check()

        assert len(findings) == 1
        assert findings[0].code == "live-check-challenged"
        assert findings[0].lane == immune_check.YELLOW
        immune_check.mark_new(findings, {"live-check-challenged"})
        assert findings[0].new is False

    def test_prep_kit_100_percent_blackout_is_red_and_never_baselined(self, monkeypatch, tmp_path):
        web_dir = tmp_path / "web"
        web_dir.mkdir()
        (web_dir / "race-index.json").write_text(
            json.dumps({"races": [{"s": "vasaloppet"}, {"s": "american-birkebeiner"}]}),
            encoding="utf-8",
        )
        monkeypatch.setattr(immune_check, "PROJECT_ROOT", tmp_path)

        import urllib.request as ur

        monkeypatch.setattr(ur, "urlopen", lambda req, timeout=12: _FakeResp(202))
        findings = immune_check.run_prep_kit_coverage()

        assert len(findings) == 1
        assert findings[0].code == "prep-kit-check-total-blackout"
        assert findings[0].lane == immune_check.RED
        baseline = {"prep-kit-check-blocked", "prep-kit-check-total-blackout", immune_check.fingerprint(findings[0])}
        immune_check.mark_new(findings, baseline)
        assert findings[0].new is True

    def test_prep_kit_partial_blocked_stays_yellow_and_baselined(self, monkeypatch, tmp_path):
        web_dir = tmp_path / "web"
        web_dir.mkdir()
        (web_dir / "race-index.json").write_text(
            json.dumps({"races": [{"s": "vasaloppet"}, {"s": "american-birkebeiner"}]}),
            encoding="utf-8",
        )
        monkeypatch.setattr(immune_check, "PROJECT_ROOT", tmp_path)

        import urllib.request as ur

        def fake_urlopen(req, timeout=12):
            if "vasaloppet" in req.full_url:
                return _FakeResp(200)
            raise urllib.error.URLError("timed out")

        monkeypatch.setattr(ur, "urlopen", fake_urlopen)
        findings = immune_check.run_prep_kit_coverage()

        assert len(findings) == 1
        assert findings[0].code == "prep-kit-check-blocked"
        assert findings[0].lane == immune_check.YELLOW
        immune_check.mark_new(findings, {"prep-kit-check-blocked"})
        assert findings[0].new is False


# ── 4. wordpress/generate_coaching_apply.py ─────────────────────────────────


class TestCoachingApplyDraftPreservation:
    def test_submit_preserves_draft_until_submitted_confirmation(self):
        js = generate_coaching_apply.build_form_js()
        _assert_valid_js(js)

        # No 5s quick re-enable and no premature draft wipe in submit or pagehide
        assert ", 5000)" not in js
        assert "pagehide" not in js

        # Submit disables button without clearing localStorage
        submit_match = re.search(r"form\.addEventListener\('submit',\s*function\(\w*\)\s*\{(.*?)\n  \}\);", js, re.S)
        assert submit_match
        assert "removeItem(STORAGE_KEY)" not in submit_match.group(1)

        # Draft is cleared only after ?submitted=true confirmation
        assert "submitted=true" in js
        assert "localStorage.removeItem(STORAGE_KEY)" in js

        # pageshow resets button cleanly on back-navigation / bfcache restore
        pageshow_match = re.search(
            r"window\.addEventListener\('pageshow',\s*function\(\)\s*\{(.*?)\}\);", js, re.S
        )
        assert pageshow_match
        assert "btn.disabled = false" in pageshow_match.group(1)


# ── 5. AbortController 20s timeouts + 650ms confirmation beat ───────────────


class TestFormTimeoutsAndConfirmationBeat:
    def test_prep_kit_gate_has_20s_abort_timeout_and_650ms_beat(self):
        js = generate_race_pages.build_capture_js()
        _assert_valid_js(js)
        assert "AbortController" in js
        assert "controller.abort()" in js
        assert "20000" in js
        assert "controller.signal" in js
        assert "AbortError" in js
        assert "clearTimeout(timeoutId)" in js
        assert re.search(r"setTimeout\s*\(\s*function\s*\(\)\s*\{\s*window\.location\.assign\(kitUrl\);\s*\}\s*,\s*650\s*\)", js)

    def test_consulting_checkout_has_20s_abort_timeout(self):
        js = generate_consulting.build_page_js()
        _assert_valid_js(js)
        assert "AbortController" in js
        assert "controller.abort()" in js
        assert "20000" in js
        assert "controller.signal" in js
        assert "AbortError" in js
        assert "clearTimeout(timeoutId)" in js

    def test_consult_intake_has_20s_abort_timeout(self):
        js = generate_consult_intake.build_intake_js()
        _assert_valid_js(js)
        assert "AbortController" in js
        assert "controller.abort()" in js
        assert "20000" in js
        assert "controller.signal" in js
        assert "AbortError" in js
        assert "clearTimeout(timeoutId)" in js
