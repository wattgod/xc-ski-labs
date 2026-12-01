"""Sweep ALL-11: no page may print an unread legacy xcskilabs.com mailbox.

coach@xcskilabs.com bounced (550) on 14 Nov 2026 and coaching@xcskilabs.com
is an unread SiteGround mailbox. Riders are pointed at hello@xcskilabs.com
(routed via Cloudflare Email Routing).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEAD = ("coach@xcskilabs.com", "coaching@xcskilabs.com")
CONTACT = "hello@xcskilabs.com"


def _sources():
    for folder in ("wordpress", "scripts", "web"):
        for path in (ROOT / folder).rglob("*"):
            if path.suffix in {".py", ".html", ".js", ".txt"} and path.is_file():
                yield path


def test_no_generator_publishes_a_dead_xc_mailbox():
    hits = []
    for path in _sources():
        for lineno, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            if any(addr in line for addr in DEAD):
                hits.append(f"{path.relative_to(ROOT)}:{lineno}")
    assert not hits, f"dead XC mailbox published: {hits}"


def test_contact_constants_point_at_matti():
    for rel in ("wordpress/generate_exit_interview.py", "wordpress/generate_goals.py",
                "scripts/generate_llms_txt.py"):
        assert CONTACT in (ROOT / rel).read_text(), rel


def test_guide_collects_no_email():
    """The guide is free with no email gate (rebuilt 2026-11-15), so it has no form to leak an email."""
    src = (ROOT / "scripts" / "generate_guide.py").read_text()
    assert "<form" not in src and 'type="email"' not in src
