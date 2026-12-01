"""Phase 1C security, reliability, and funnel regression tests."""
from __future__ import annotations

from datetime import date
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
WORDPRESS_DIR = PROJECT_ROOT / "wordpress"


def _load_module(name: str, path: Path):
    for p in (str(PROJECT_ROOT), str(SCRIPTS_DIR), str(WORDPRESS_DIR)):
        if p not in sys.path:
            sys.path.insert(0, p)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestDeploySafetyAndExitCodes:
    """scripts/deploy.py exit codes, flags, tar checking, and shell quoting."""

    def test_cli_exits_nonzero_when_sync_step_fails(self, monkeypatch):
        deploy = _load_module("deploy_p1_fail", SCRIPTS_DIR / "deploy.py")
        monkeypatch.setattr(deploy, "sync_terms", lambda: False)
        assert deploy.main(["--sync-terms"]) == 1

    def test_cli_exits_zero_when_sync_step_succeeds(self, monkeypatch):
        deploy = _load_module("deploy_p1_ok", SCRIPTS_DIR / "deploy.py")
        monkeypatch.setattr(deploy, "sync_terms", lambda: True)
        assert deploy.main(["--sync-terms"]) == 0

    def test_cli_exits_nonzero_when_any_of_multiple_steps_fails(self, monkeypatch):
        deploy = _load_module("deploy_p1_multi", SCRIPTS_DIR / "deploy.py")
        monkeypatch.setattr(deploy, "sync_terms", lambda: True)
        monkeypatch.setattr(deploy, "sync_privacy", lambda: False)
        assert deploy.main(["--sync-terms", "--sync-privacy"]) == 1

    def test_sync_course_flag_calls_sync_course(self, monkeypatch):
        deploy = _load_module("deploy_p1_course", SCRIPTS_DIR / "deploy.py")
        called = []
        monkeypatch.setattr(deploy, "sync_course", lambda: called.append("course") or True)
        assert deploy.main(["--sync-course"]) == 0
        assert called == ["course"]

    def test_sync_course_flag_exits_nonzero_on_failure(self, monkeypatch):
        deploy = _load_module("deploy_p1_course_fail", SCRIPTS_DIR / "deploy.py")
        monkeypatch.setattr(deploy, "sync_course", lambda: False)
        assert deploy.main(["--sync-course"]) == 1

    def test_sync_guide_sets_ran_true_and_tracks_exit_code(self, monkeypatch):
        deploy = _load_module("deploy_p1_guide", SCRIPTS_DIR / "deploy.py")
        called = []
        monkeypatch.setattr(deploy, "sync_guide", lambda: called.append("guide") or True)
        assert deploy.main(["--sync-guide"]) == 0
        assert called == ["guide"]

        monkeypatch.setattr(deploy, "sync_guide", lambda: False)
        assert deploy.main(["--sync-guide"]) == 1

    def test_tar_ssh_upload_checks_tar_proc_returncode(self, monkeypatch, tmp_path):
        deploy = _load_module("deploy_p1_tar", SCRIPTS_DIR / "deploy.py")
        (tmp_path / "index.html").write_text("ok", encoding="utf-8")

        tar_waited = []

        class FakeTarProc:
            def __init__(self):
                self.stdout = io.BytesIO(b"")
                self.stderr = io.BytesIO(b"tar: read error\n")
                self.returncode = 2

            def wait(self, timeout=None):
                tar_waited.append(timeout)
                return self.returncode

            def kill(self):
                pass

        class FakeSshProc:
            def __init__(self):
                self.returncode = 0

            def communicate(self, timeout=None):
                return b"", b""

            def kill(self):
                pass

            def wait(self):
                return 0

        procs = [FakeTarProc(), FakeSshProc()]
        monkeypatch.setattr(deploy.subprocess, "Popen", lambda *a, **k: procs.pop(0))

        ok = deploy._tar_ssh_upload("h", "u", "18765", tmp_path, "~/www/xcskilabs.com/public_html/race")
        assert ok is False
        assert tar_waited, "tar_proc.wait() must be called"

    def test_deploy_all_does_not_treat_manual_purge_as_success(self, monkeypatch):
        deploy = _load_module("deploy_p1_manual", SCRIPTS_DIR / "deploy.py")
        for fn in (
            "sync_media", "sync_icons", "sync_homepage", "sync_search",
            "sync_pages", "sync_training", "sync_coaching", "sync_consulting",
            "sync_questionnaire", "sync_goals", "sync_exit_interview",
            "sync_about", "sync_weekly", "sync_privacy", "sync_terms",
            "sync_methodology", "sync_guide", "sync_course", "sync_thanks",
            "sync_errors", "sync_sitemap", "sync_feeds", "sync_llms",
        ):
            monkeypatch.setattr(deploy, fn, lambda: True)
        monkeypatch.setattr(deploy, "sync_markdown", lambda: ["https://xcskilabs.com/race/vasaloppet.md"])
        monkeypatch.setattr(deploy, "purge_cache", lambda: "manual")
        assert deploy.deploy_all() is False

    def test_remote_base_validation_and_shell_quoting(self, monkeypatch):
        deploy = _load_module("deploy_p1_quote", SCRIPTS_DIR / "deploy.py")
        monkeypatch.setenv("GL_REMOTE_BASE", "~/www/xcskilabs.com/public_html")
        assert deploy.get_remote_base() == "~/www/xcskilabs.com/public_html"
        assert deploy._quote_remote("~/www/xcskilabs.com/public_html/race") == (
            '"$HOME/"www/xcskilabs.com/public_html/race'
        )
        assert deploy._quote_remote("~/dir with spaces/race") == (
            '"$HOME/"\'dir with spaces/race\''
        )
        assert deploy._quote_remote("/tmp/a;rm -rf /") == "'/tmp/a;rm -rf /'"

        for bad in ("~/www;rm -rf /", "~/www/$(id)", "~/www/../etc", "relative/path", ""):
            monkeypatch.setenv("GL_REMOTE_BASE", bad)
            with pytest.raises(ValueError):
                deploy.get_remote_base()


class TestCheckoutRedirectValidation:
    """Course and consulting pages must validate Stripe checkout URLs before redirect."""

    STRIPE_RE_PATTERN = r"/\^https:\\/\\/checkout\\\.stripe\\\.com\\//\.test\("

    def test_course_checkout_validates_stripe_origin(self):
        gc = _load_module("gen_course_p1", WORDPRESS_DIR / "generate_course.py")
        html = gc.generate_html()
        assert re.search(self.STRIPE_RE_PATTERN, html), (
            "generate_course.py must validate /^https:\\/\\/checkout\\.stripe\\.com\\// before redirect"
        )

    def test_consulting_checkout_validates_stripe_origin(self):
        gcon = _load_module("gen_consulting_p1", WORDPRESS_DIR / "generate_consulting.py")
        js = gcon.build_page_js()
        assert re.search(self.STRIPE_RE_PATTERN, js), (
            "generate_consulting.py must validate /^https:\\/\\/checkout\\.stripe\\.com\\// before redirect"
        )


class TestCoachingApplyForm:
    """Coaching application honeypot, ?tier= preservation, and safe draft clearing."""

    def _html(self, tmp_path: Path) -> str:
        mod = _load_module("gen_coaching_apply_p1", WORDPRESS_DIR / "generate_coaching_apply.py")
        out = mod.generate_page(output_dir=tmp_path)
        return out.read_text(encoding="utf-8")

    def test_honeypot_field_present(self, tmp_path):
        html = self._html(tmp_path)
        assert re.search(
            r'<input[^>]*name="_honey"[^>]*tabindex="-1"[^>]*autocomplete="off"',
            html,
        ), "Coaching apply form missing _honey honeypot input"

    def test_reads_and_preserves_tier_query_param(self, tmp_path):
        html = self._html(tmp_path)
        assert 'name="coaching_tier"' in html
        assert "get('tier')" in html
        for tier in ("min", "mid", "max"):
            assert f'value="{tier}"' in html

    def test_localstorage_not_cleared_on_submit_before_submitted_true(self, tmp_path):
        html = self._html(tmp_path)
        submit_match = re.search(
            r"form\.addEventListener\('submit',\s*function\(\)\s*\{(.*?)\}\);",
            html,
            re.S,
        )
        assert submit_match, "submit handler not found"
        assert "localStorage.removeItem" not in submit_match.group(1), (
            "localStorage must not be cleared during submit before redirect succeeds"
        )

        submitted_match = re.search(
            r"if\s*\(window\.location\.search\.indexOf\('submitted=true'\)\s*!==\s*-1\)\s*\{(.*?)return;",
            html,
            re.S,
        )
        assert submitted_match, "submitted=true handler not found"
        assert "localStorage.removeItem(STORAGE_KEY)" in submitted_match.group(1), (
            "localStorage should be cleared on ?submitted=true confirmation"
        )


class TestRacePageSkipLinkAndSecurityHeaders:
    """Skip link target match and Apache security headers."""

    def test_race_page_skip_link_matches_rating_section_id(self):
        grp = _load_module("gen_race_pages_p1", SCRIPTS_DIR / "generate_race_pages.py")
        race = json.loads((PROJECT_ROOT / "race-data" / "american-birkebeiner.json").read_text(encoding="utf-8"))["race"]
        html = grp.generate_page(race)
        assert 'href="#rating" class="gl-skip-link"' in html
        assert 'href="#ratings"' not in html
        assert 'id="rating"' in html

    def test_htaccess_sets_security_headers(self):
        htaccess = (PROJECT_ROOT / "web" / ".htaccess").read_text(encoding="utf-8")
        assert "<IfModule mod_headers.c>" in htaccess
        assert 'Header always set Referrer-Policy "strict-origin-when-cross-origin"' in htaccess
        assert 'Header always set X-Content-Type-Options "nosniff"' in htaccess
        assert 'Header always set X-Frame-Options "SAMEORIGIN"' in htaccess


class TestQuestionnaireCatalogAndBirkiePrefill:
    """Catalog must not self-destruct 30 days after deploy and must prefill dual-technique races."""

    def test_catalog_hides_only_past_events_not_30_day_verified_on(self):
        gq = _load_module("gen_q_p1", WORDPRESS_DIR / "generate_questionnaire.py")
        js = gq.QUESTIONNAIRE_JS
        assert "daysBetween(verified, today) > CFG.catalog.max_age_days" not in js
        assert "parseIso(e.event_date)" in js
        assert "eventDay < today" in js

    def test_dual_technique_prefill_handles_multiple_listed_entries(self):
        gq = _load_module("gen_q_p1_prefill", WORDPRESS_DIR / "generate_questionnaire.py")
        js = gq.QUESTIONNAIRE_JS
        assert "else if (listed.length > 1)" in js
        assert "params.get('technique')" in js
        assert "gl-choice--matched" in js


class TestCiWorkflowAndContactEmail:
    """CI test workflow exists with minimal permissions and pinned actions."""

    def test_ci_workflow_present_with_pinned_actions(self):
        wf = (PROJECT_ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
        assert "contents: read" in wf
        assert "actions/checkout@11d5960a326750d5838078e36cf38b85af677262" in wf
        assert "actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065" in wf
        assert "sync_race_catalog.py --check" in wf
        assert "pytest" in wf


class TestSkiEventCatalogSyncAndSubmission:
    """Catalog is dynamically sourced from race-data/ and submits checkout-safe payloads."""

    def test_catalog_is_synced_and_has_expected_upcoming_races(self):
        sync_mod = _load_module("sync_race_catalog_p1", SCRIPTS_DIR / "sync_race_catalog.py")
        catalog_path = PROJECT_ROOT / "data" / "ski-event-catalog.json"
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))

        assert "max_age_days" not in catalog
        ref_date = date.fromisoformat(catalog["generated_on"])
        assert sync_mod.build_ski_event_catalog(reference_date=ref_date) == catalog

        events = catalog["events"]
        assert len(events) > 50
        by_id = {e["event_id"]: e for e in events}
        site_slugs = {e["site_slug"] for e in events}

        assert by_id["vasaloppet"]["distance_km"] == 90
        assert by_id["vasaloppet"]["technique"] == "classic"
        assert by_id["vasaloppet"]["event_date"] == "2027-03-07"
        assert not by_id["vasaloppet"].get("server_catalog")

        assert by_id["marcialonga"]["distance_km"] == 70
        assert by_id["marcialonga"]["event_date"] == "2027-01-31"
        assert by_id["birkebeinerrennet"]["distance_km"] == 54
        assert by_id["birkebeinerrennet"]["event_date"] == "2027-03-20"

        assert by_id["transjurassienne-classic"]["event_date"] == "2027-02-13"
        assert by_id["transjurassienne-skate"]["event_date"] == "2027-02-14"
        for technique in ("classic", "skate"):
            option = by_id[f"transjurassienne-{technique}"]
            assert option["distance_km"] == 50
            assert option["technique"] == technique
            assert not option.get("server_catalog")

        assert by_id["american-birkebeiner-classic"]["distance_km"] == 53
        assert by_id["american-birkebeiner-classic"]["server_catalog"] is True
        assert by_id["american-birkebeiner-skate"]["distance_km"] == 50
        assert by_id["american-birkebeiner-skate"]["server_catalog"] is True

        for excluded in (
            "stafettvasan",         # relay distance belongs to the team
            "ski-north-ultra",       # > 90 km ultra
            "nordenskioldsloppet",   # > 90 km ultra & undated
            "vasaloppet-usa",        # multi-day date range
            "bad-gastein-criterium", # past race
            "7-mila",                # undated <= 90 km
        ):
            assert excluded not in site_slugs, f"{excluded} should be excluded from catalog"

    def test_stafettvasan_questionnaire_prefill_leaves_individual_distance_blank(self):
        gq = _load_module("gen_q_p1_relay_distance", WORDPRESS_DIR / "generate_questionnaire.py")
        slugs = gq.load_race_slug_map(today=date(2026, 12, 1))
        assert slugs["stafettvasan"] == {
            "n": "StafettVasan", "dt": "2027-03-05", "te": "classic",
        }

    def test_sync_race_catalog_check_passes_and_detects_drift(self, tmp_path):
        sync_mod = _load_module("sync_race_catalog_cli", SCRIPTS_DIR / "sync_race_catalog.py")
        assert sync_mod.main(["--check"]) == 0

        stale_path = tmp_path / "ski-event-catalog.json"
        catalog = json.loads((PROJECT_ROOT / "data" / "ski-event-catalog.json").read_text(encoding="utf-8"))
        catalog["events"] = [e for e in catalog["events"] if e["site_slug"] != "vasaloppet"]
        stale_path.write_text(json.dumps(catalog), encoding="utf-8")
        assert sync_mod.main(["--check", "--output", str(stale_path)]) == 1

    def test_load_event_catalog_without_max_age_days_and_bounded_scroll_css(self, tmp_path):
        gq = _load_module("gen_q_p1_catalog", WORDPRESS_DIR / "generate_questionnaire.py")
        cat_file = tmp_path / "catalog.json"
        cat_file.write_text(json.dumps({
            "events": [{
                "event_id": "vasaloppet",
                "name": "Vasaloppet",
                "site_slug": "vasaloppet",
                "technique": "classic",
                "event_date": "2027-03-07",
                "distance_km": 90,
                "verified_on": "2026-11-15",
            }],
        }), encoding="utf-8")
        loaded = gq.load_event_catalog(cat_file)
        assert "max_age_days" not in loaded
        assert len(loaded["events"]) == 1
        assert '[data-q="race_choice"] .gl-radio-group' in gq.EXTRA_CSS
        assert "max-height: 340px" in gq.EXTRA_CSS

    def test_questionnaire_js_checkout_payload_and_server_catalog_retry(self):
        gq = _load_module("gen_q_p1_js", WORDPRESS_DIR / "generate_questionnaire.py")
        js = gq.QUESTIONNAIRE_JS
        assert "max_age_days" not in js
        assert "e.server_catalog ? e.event_id : null" in js
        assert "else if (r.catalogOwn)" in js
        assert "reason === 'event_facts_stale' || reason === 'event_unknown'" in js

        if shutil.which("node") is None:
            pytest.skip("node not installed")

        syntax = subprocess.run(
            ["node", "-e", "new Function(require('fs').readFileSync(0, 'utf8'));"],
            input=js,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert syntax.returncode == 0, syntax.stderr

        # Exercise race(), collect(), and retry logic in Node with minimal DOM mocks.
        race_fn = re.search(r"  function race\(\) \{.*?\n  \}", js, re.S).group(0)
        collect_fn = re.search(r"  function collect\(\) \{.*?\n  \}", js, re.S).group(0)
        harness = f"""
var currentChoice = 'vasaloppet';
var catalog = {{
  'vasaloppet': {{
    event_id: 'vasaloppet', name: 'Vasaloppet', site_slug: 'vasaloppet',
    technique: 'classic', event_date: '2027-03-07', distance_km: 90
  }},
  'american-birkebeiner-classic': {{
    event_id: 'american-birkebeiner-classic', name: 'American Birkebeiner',
    site_slug: 'american-birkebeiner', technique: 'classic',
    event_date: '2027-02-27', distance_km: 53, server_catalog: true
  }}
}};
var CFG = {{ schemaVersion: 'xc-skier-intake/v2', errors: {{}} }};
var startDates = {{ 'this': new Date(2026, 10, 30) }};
function radio(n) {{
  if (n === 'race_choice') return currentChoice;
  if (n === 'b_races_answer') return 'none';
  if (n === 'plan_start') return 'this';
  if (n === 'last_season_hours_basis') return 'logged';
  if (n === 'layoff_answer') return 'no';
  if (n === 'blocked_answer') return 'none';
  if (n === 'running_tolerance') return 'any';
  if (n === 'hr_monitor') return 'none';
  if (n === 'hr_medicine') return 'no';
  if (n === 'strength_history') return 'none';
  if (n === 'strength_access') return 'gym';
  if (n === 'medicine_ball') return 'no';
  if (n === 'fuel_practised_g_per_h') return '30_60';
  if (n === 'fuel_practised_sessions') return '3_plus';
  if (n === 'recent_illness') return 'no';
  if (n === 'health_review') return 'no';
  if (n === 'health_note') return 'no';
  if (n === 'heat_health_flag') return 'no';
  if (n === 'level') return 'keen_racer';
  return '';
}}
function checked(n) {{
  if (n === 'gear') return ['ski_erg'];
  if (n === 'familiar_lifts') return ['none'];
  if (n === 'injury_flags') return ['none'];
  if (n === 'heat_access') return ['none'];
  return [];
}}
function text(id) {{
  var vals = {{
    display_name: 'Skier', age_years: '35', winters_on_snow: '5',
    last_season_hours: '250', available_hours: '8', snow_from: '2026-12-01',
    snow_until: '2027-03-31', email: 'skier@example.com'
  }};
  return vals[id] || '';
}}
function el(id) {{
  if (id === 'long_session_day') return {{ value: '6' }};
  return {{ value: '' }};
}}
function caps() {{ return {{0:'60',1:'60',2:'60',3:'60',4:'0',5:'90',6:'120'}}; }}
function restNeeded() {{ return 0; }}
function wholeNumber(s) {{ return /^\\d+$/.test(s) ? parseInt(s, 10) : null; }}
function number(s) {{ return /^\\d+(\\.\\d+)?$/.test(s) ? parseFloat(s) : null; }}
function parseIso(s) {{ return /^\\d{{4}}-\\d{{2}}-\\d{{2}}$/.test(s || '') ? new Date(s + 'T00:00:00') : null; }}
function iso(d) {{ return d.toISOString().slice(0, 10); }}
function daysBetween(a, b) {{ return Math.round((b - a) / 86400000); }}
function athleteId() {{ return 'xc-0123456789abcdef'; }}
{race_fn}
{collect_fn}
var vasa = collect();
currentChoice = 'american-birkebeiner-classic';
var birkie = collect();
console.log(JSON.stringify({{ vasa: vasa, birkie: birkie }}));
"""
        run = subprocess.run(
            ["node", "-e", harness],
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert run.returncode == 0, run.stderr
        parsed = json.loads(run.stdout)
        vasa = parsed["vasa"]
        assert vasa["errors"] == []
        assert vasa["intake"]["event_id"] is None
        assert vasa["intake"]["own_event"] == {
            "date": "2027-03-07",
            "distance_km": 90,
            "technique": "classic",
        }
        birkie = parsed["birkie"]
        assert birkie["errors"] == []
        assert birkie["intake"]["event_id"] == "american-birkebeiner-classic"
        assert birkie["intake"]["own_event"] is None

        # Exercise the submit handler's 400 event_facts_stale -> own_event single retry in Node.
        submit_block = js[js.index("  form.addEventListener('submit'"):js.rindex("})();")]
        retry_harness = f"""
var CFG = {{ endpoint: 'https://checkout.example/api/create-checkout', product: 'race_plan_4weekly', summaryError: 'err' }};
var busy = false, raceSlug = 'american-birkebeiner', goalsMode = false, hashedRef = '', reviewEmail = '';
var submitBtn = {{ disabled: false, textContent: '' }};
var alertBox = {{ classList: {{ remove: function(){{}}, add: function(){{}} }}, setAttribute: function(){{}}, focus: function(){{}} }};
var catalog = {{
  'american-birkebeiner-classic': {{
    event_id: 'american-birkebeiner-classic', name: 'American Birkebeiner',
    site_slug: 'american-birkebeiner', technique: 'classic',
    event_date: '2027-02-27', distance_km: 53, server_catalog: true
  }}
}};
function el(id) {{ return id === 'website' ? {{ value: '' }} : null; }}
function radio(n) {{ return n === 'race_choice' ? 'american-birkebeiner-classic' : 'this'; }}
function clearErrors() {{}}
function save() {{}}
function quote() {{ return {{ weeks: 13, firstCents: 4999, start: new Date() }}; }}
function updateQuote() {{}}
function resetButton() {{ busy = false; submitBtn.disabled = false; }}
var refused = [], redirects = [], calls = [];
function refuse(k) {{ refused.push(k); }}
function refusalKey(s, b) {{ return (b && b.reason) || 'err'; }}
var window = {{ location: {{ assign: function(u) {{ redirects.push(u); }} }} }};
var mode = 'recover';
function fetch(url, opts) {{
  calls.push(JSON.parse(opts.body));
  if (calls.length === 1) {{
    return Promise.resolve({{ status: 400, json: function() {{ return Promise.resolve({{ reason: 'event_facts_stale' }}); }} }});
  }}
  if (mode === 'recover') {{
    return Promise.resolve({{ status: 200, json: function() {{ return Promise.resolve({{
      checkout_url: 'https://checkout.stripe.com/c/pay/test',
      payment_plan: {{ weeks: 13, first_payment_cents: 4999 }}
    }}); }} }});
  }}
  return Promise.resolve({{ status: 400, json: function() {{ return Promise.resolve({{ reason: 'event_unknown' }}); }} }});
}}
function collect() {{
  return {{
    errors: [], name: 'Skier', email: 'skier@example.com', raceName: 'American Birkebeiner',
    intake: {{ event_id: 'american-birkebeiner-classic', own_event: null, technique: 'classic' }}
  }};
}}
var submitHandler = null;
var form = {{ addEventListener: function(ev, fn) {{ if (ev === 'submit') submitHandler = fn; }} }};
{submit_block}
(async function() {{
  submitHandler({{ preventDefault: function(){{}} }});
  await new Promise(function(r) {{ setTimeout(r, 20); }});
  var firstRun = {{ calls: calls.slice(), redirects: redirects.slice(), refused: refused.slice() }};
  calls = []; redirects = []; refused = []; busy = false; mode = 'fail';
  submitHandler({{ preventDefault: function(){{}} }});
  await new Promise(function(r) {{ setTimeout(r, 20); }});
  var secondRun = {{ calls: calls.slice(), redirects: redirects.slice(), refused: refused.slice() }};
  console.log(JSON.stringify({{ firstRun: firstRun, secondRun: secondRun }}));
}})();
"""
        retry_run = subprocess.run(
            ["node", "-e", retry_harness],
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert retry_run.returncode == 0, retry_run.stderr
        retry_res = json.loads(retry_run.stdout)

        first = retry_res["firstRun"]
        assert len(first["calls"]) == 2
        assert first["calls"][0]["ski_intake"]["event_id"] == "american-birkebeiner-classic"
        assert first["calls"][0]["ski_intake"]["own_event"] is None
        assert first["calls"][1]["ski_intake"]["event_id"] is None
        assert first["calls"][1]["ski_intake"]["own_event"] == {
            "date": "2027-02-27", "distance_km": 53, "technique": "classic"
        }
        assert first["redirects"] == ["https://checkout.stripe.com/c/pay/test"]
        assert first["refused"] == []

        second = retry_res["secondRun"]
        assert len(second["calls"]) == 2  # retries only once
        assert second["refused"] == ["event_unknown"]


class TestPreflightMissingOutput:
    """scripts/preflight.py handles missing output/ without FileNotFoundError."""

    def test_check_branding_handles_missing_output_dir(self, monkeypatch, tmp_path, capsys):
        preflight = _load_module("preflight_p1_branding", SCRIPTS_DIR / "preflight.py")
        missing_out = tmp_path / "missing-output"
        monkeypatch.setattr(preflight, "OUTPUT_DIR", missing_out)
        result = preflight.PreflightResult()

        preflight.check_branding(result)
        captured = capsys.readouterr()

        assert result.errors == []
        assert result.warnings == []
        assert "Skipping page branding check — output/ directory not found" in captured.out

    def test_main_exits_one_cleanly_when_output_dir_missing(self, monkeypatch, tmp_path, capsys):
        preflight = _load_module("preflight_p1_main", SCRIPTS_DIR / "preflight.py")
        missing_out = tmp_path / "missing-output"
        monkeypatch.setattr(preflight, "OUTPUT_DIR", missing_out)
        monkeypatch.setattr(sys, "argv", ["preflight.py"])

        with pytest.raises(SystemExit) as exc_info:
            preflight.main()

        captured = capsys.readouterr()
        assert exc_info.value.code == 1
        assert "output/ directory not found" in captured.out
        assert "Skipping page branding check — output/ directory not found" in captured.out
        assert "Security checks done" in captured.out
