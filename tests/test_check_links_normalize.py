"""Unit tests for check_links.normalize_url (including Cloudflare email-protection skip, #156)."""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
from check_links import normalize_url  # noqa: E402


def test_ignores_cloudflare_email_protection_links():
    assert normalize_url("/cdn-cgi/l/email-protection#deadbeef") is None
    assert normalize_url("https://xcskilabs.com/cdn-cgi/l/email-protection#1234") is None
    assert normalize_url("/cdn-cgi/l/email-protection") is None


def test_ignores_standard_non_http_links():
    assert normalize_url("mailto:hello@xcskilabs.com") is None
    assert normalize_url("#section") is None
    assert normalize_url("tel:+15551234567") is None


def test_keeps_valid_same_site_links():
    assert normalize_url("/race/american-birkebeiner/") == "https://xcskilabs.com/race/american-birkebeiner/"
    assert normalize_url("https://external.example.com/foo") is None
