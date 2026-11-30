"""Phase 1C security, reliability, and funnel regression tests."""
from __future__ import annotations

import importlib.util
import io
import json
import re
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
        assert "pytest" in wf
