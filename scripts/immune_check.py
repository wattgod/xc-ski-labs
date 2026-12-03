#!/usr/bin/env python3
"""
XC Ski Labs — Immune System, Layer 1: deterministic verifier + lane classifier.

This is the "immune system's" senses. It does three things and NOTHING else:

  1. DETECT   — reuse preflight.py's static checks (score/tier math, schema,
                index & page parity, branding, security) plus a few extra
                immune-specific checks, and optionally the live 404 / money-path
                checker. Every problem becomes one structured Finding.
  2. CLASSIFY — sort each Finding into exactly one lane:
        GREEN  (auto-heal)  safe & mechanical — a regenerate/normalize fixes it
        YELLOW (needs you)  judgment — a fix is proposed, but a human approves
        RED    (issue only) unsafe to auto-fix — money path / security / systemic
  3. REPORT   — write immune/report.json, append a run record to
                immune/scans.jsonl (gitignored telemetry), and print a human
                digest. immune/ledger.jsonl is the tracked FIX log only.

IMPORTANT: this script never edits data, commits, or deploys. It is the *verifier*
the nightly repair loop checks its candidate fixes against — the Karpathy rule:
a candidate fix only ships if it makes this script go green WITHOUT turning
anything new red. Anything else becomes a PR (YELLOW) or an issue (RED).

Usage:
    python3 scripts/immune_check.py            # fast, offline: data + index checks
    python3 scripts/immune_check.py --regen     # regenerate output/ (pages + prep kits +
                                                #   homepage) first, then also check
                                                #   pages / branding / homepage
    python3 scripts/immune_check.py --live       # also run the live money-path / 404 check
    python3 scripts/immune_check.py --json        # print machine JSON only (for the agent)

Exit code: 0 if no RED and no YELLOW findings, else 1 (so CI can gate on it).
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
from contextlib import redirect_stdout
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
RACE_DATA_DIR = PROJECT_ROOT / "race-data"
IMMUNE_DIR = PROJECT_ROOT / "immune"
REPORT_FILE = IMMUNE_DIR / "report.json"      # latest snapshot (gitignored — churns every run)
SCANS_FILE = IMMUNE_DIR / "scans.jsonl"       # scan telemetry / streak (gitignored)
LEDGER_FILE = IMMUNE_DIR / "ledger.jsonl"     # permanent FIX log (tracked — the memory)
BASELINE_FILE = IMMUNE_DIR / "baseline.json"  # known/accepted backlog fingerprints (tracked)

BRAND = "xc-ski-labs"
GREEN, YELLOW, RED = "green", "yellow", "red"
WAF_BLOCK_CODES = frozenset({
    "live-check-challenged",
    "prep-kit-check-blocked",
})

# Make preflight.py importable and reuse its logic (don't reinvent it).
sys.path.insert(0, str(SCRIPT_DIR))
import preflight  # noqa: E402


@dataclass
class Finding:
    code: str            # short stable slug, e.g. "index-drift"
    lane: str            # green | yellow | red
    severity: str        # critical | high | medium | low
    title: str           # one-line human summary
    detail: str          # the raw message / specifics
    remedy: str          # what a fix would do, in plain words
    auto_fix: str | None = None   # the exact safe command (GREEN only), else None
    source: str = "preflight"     # which detector raised it
    new: bool = True              # not in the accepted baseline (a new/worsening finding)


# ── Classification table ──────────────────────────────────────────────────────
# Each rule: (regex on the raw message, code, lane, severity, remedy, auto_fix cmd)
# Ordered — first match wins. Unmatched errors default to YELLOW/high (a human
# decides), which is the safe direction: never auto-touch something we can't
# confidently classify.
REGEN_INDEX = "python3 scripts/generate_race_index.py"
REGEN_PAGES = "python3 scripts/generate_race_pages.py"
REGEN_PREPKIT = "python3 scripts/generate_prep_kit.py"
REGEN_HOME = "python3 scripts/generate_homepage.py"
NORMALIZE = "python3 scripts/normalize_profiles.py"

RULES: list[tuple[str, str, str, str, str, str | None]] = [
    # ── GREEN: safe, mechanical, deterministic regenerate/normalize ──
    (r"race-index\.json not found|Search index has \d+ races",
     "index-drift", GREEN, "high",
     "Search index is stale/missing — regenerate it from the profiles.", REGEN_INDEX),
    (r"Output has \d+ pages|output/ directory not found|Homepage missing",
     "pages-stale", GREEN, "high",
     "Generated pages are stale/missing — regenerate output/.", REGEN_PAGES),
    (r"Missing \d+ prep-kit pages",
     "prep-kit-pages-stale", GREEN, "high",
     "Prep-kit pages are missing from output/ — regenerate them (deterministic from "
     "race-data, like the race pages). Distinct from prep-kit-missing, which is a "
     "live 404.", REGEN_PREPKIT),
    (r"Search not in output/search|will need to copy before deploy",
     "search-not-in-output", GREEN, "low",
     "Search deploys straight from web/ via deploy.py sync_search() — informational, "
     "not a deploy risk.", None),
    (r"Homepage shows \d+ (races|countries)",
     "homepage-stats-stale", GREEN, "low",
     "Homepage counters drifted from the data — regenerate the homepage.", REGEN_HOME),
    (r"video_id should be str",
     "video-id-type", GREEN, "low",
     "A YouTube video_id came back as a number — coerce to string.", NORMALIZE),
    # ── YELLOW: judgment — propose a fix, human approves (includes ALL ratings) ──
    (r"Score mismatch",
     "score-math", YELLOW, "high",
     "A race's overall_score doesn't equal its criteria sum. Proposed: recompute "
     "the score — but confirm the criteria are what you intended (a score IS a rating).",
     None),
    (r"Tier mismatch",
     "tier-math", YELLOW, "high",
     "A race's tier doesn't match its score/prestige rule. Proposed: recompute the "
     "tier — confirm the inputs.", None),
    (r"not in \[1,5\]|Missing criteria|Missing nordic_lab_rating",
     "rating-broken", YELLOW, "high",
     "A race's rating criteria are missing or out of range — needs a human rating call.",
     None),
    (r"Invalid JSON",
     "json-invalid", YELLOW, "critical",
     "A profile file is malformed JSON — needs a careful human fix (auto-repair could "
     "silently change data).", None),
    (r"slug .* != filename|Invalid slug format",
     "slug-mismatch", YELLOW, "high",
     "A profile's slug and filename disagree — renaming either affects live URLs, so "
     "a human decides.", None),
    (r"Missing '(name|display_name|tagline)'|Missing vitals\.",
     "missing-content", YELLOW, "high",
     "A race is missing required content (name/tagline/country/discipline) — a human "
     "fills it in.", None),
    (r"Invalid discipline",
     "bad-discipline", YELLOW, "medium",
     "A race has an invalid discipline value — a human sets classic/skate/both.", None),
    (r"Orphaned quote",
     "orphaned-quote", YELLOW, "medium",
     "A displayed quote points at a video that's no longer curated — a human removes "
     "or re-sources it (it's public copy).", None),
    (r"Duplicate slugs|Duplicate names",
     "duplicate-race", YELLOW, "high",
     "Two profiles look like the same event — a human picks the canonical one to keep.",
     None),
    # ── RED: unsafe to auto-fix, ever ──
    (r"\.env not in \.gitignore|hardcoded API key|Possible hardcoded API key",
     "security", RED, "critical",
     "Possible secret exposure — handle by hand, never auto-touch secrets.", None),
    (r"branded 'NORDIC LAB'|Title still says 'Nordic Lab'",
     "stale-branding", YELLOW, "medium",
     "Brand-name leak in a title (should be 'XC Ski Labs') — needs a generator edit.",
     None),
]


def classify(message: str, source: str = "preflight") -> Finding:
    for pattern, code, lane, severity, remedy, auto in RULES:
        if re.search(pattern, message):
            return Finding(code, lane, severity, code.replace("-", " ").title(),
                           message, remedy, auto, source)
    # Unknown error → safe default: a human looks at it.
    return Finding("unclassified", YELLOW, "high", "Unclassified issue",
                   message, "New kind of problem — a human should look and, once "
                   "understood, add a rule for it.", None, source)


# ── Detectors ─────────────────────────────────────────────────────────────────
def run_preflight(regen: bool) -> list[Finding]:
    """Run preflight's checks (swallowing its prints) and classify every error/warning."""
    result = preflight.PreflightResult()
    sink = io.StringIO()
    with redirect_stdout(sink):
        preflight.check_profiles(result)
        preflight.check_search_index(result)
        if regen or (PROJECT_ROOT / "output").exists():
            preflight.check_output_pages(result)
            preflight.check_branding(result)
            preflight.check_homepage_stats(result)
        preflight.check_security(result)
    findings = [classify(m) for m in result.errors]
    findings += [classify(m) for m in result.warnings]
    return findings


def check_money_path_wiring() -> list[Finding]:
    """Offline guard: the page generator must still emit the primary Endure Labs CTA.
    If a future edit drops it, that's a money-path regression — RED, never auto."""
    gen = SCRIPT_DIR / "generate_race_pages.py"
    try:
        src = gen.read_text(encoding="utf-8")
    except OSError:
        return [Finding("money-path-generator-missing", RED, "critical",
                        "Money Path Generator Missing", str(gen),
                        "The race-page generator is unreadable — the money path can't "
                        "be verified.", None, "immune")]
    if "endure_plan_links" not in src and "endure_generic_signup_url" not in src:
        return [Finding("money-path-cta-dropped", RED, "critical",
                        "Money Path CTA Dropped",
                        "generate_race_pages.py no longer contains an Endure Labs plan CTA",
                        "The primary Endure Labs training-plan CTA vanished from the page generator — "
                        "restore it before deploying. Money path, so never auto-fixed.",
                        None, "immune")]
    return []


def check_fuzzy_duplicates() -> list[Finding]:
    """Catch near-duplicate events hiding under different slugs (e.g.
    traverse-du-massacre vs traversee-du-massacre).

    Primary signal is a HIGH fuzzy-similarity between event names — precise enough
    to avoid flagging a whole race series that merely shares one organizer website.
    Sharing a website only raises confidence; it never flags on its own."""
    from difflib import SequenceMatcher

    findings: list[Finding] = []
    profiles: list[tuple[str, dict]] = []
    for f in sorted(RACE_DATA_DIR.glob("*.json")):
        if f.name == "_schema.json":
            continue
        try:
            profiles.append((f.stem, json.loads(f.read_text(encoding="utf-8")).get("race", {})))
        except (OSError, json.JSONDecodeError):
            continue

    def canon(s: str) -> str:
        return re.sub(r"[^a-z0-9]", "", (s or "").lower())

    def site_of(race: dict) -> str:
        return (race.get("vitals", {}).get("website") or "").strip().lower().rstrip("/")

    NAME_THRESHOLD = 0.88  # tuned: catches traverse/traversee (~0.96), skips series
    for i in range(len(profiles)):
        slug_a, race_a = profiles[i]
        name_a = canon(race_a.get("name") or slug_a)
        for j in range(i + 1, len(profiles)):
            slug_b, race_b = profiles[j]
            name_b = canon(race_b.get("name") or slug_b)
            ratio = SequenceMatcher(None, name_a, name_b).ratio()
            if ratio >= NAME_THRESHOLD:
                same_site = site_of(race_a) and site_of(race_a) == site_of(race_b)
                conf = "same website too" if same_site else "distinct websites"
                findings.append(Finding(
                    "duplicate-race", YELLOW, "high", "Near-Duplicate Name",
                    f"'{slug_a}' and '{slug_b}' names ~{int(ratio * 100)}% similar "
                    f"({conf})",
                    "Likely the same event under two slugs — a human merges/removes one.",
                    None, "immune"))
    return findings


def run_prep_kit_coverage() -> list[Finding]:
    """Every race page carries the prep-kit gate (2026-08-12) and day-0 kit
    delivery emails link to /race/{slug}/prep-kit/ — a 404 is a broken link
    in an email. Mirrors gravel/road immune checks, XC-scoped.

    Fingerprint discipline: a 404 finding's detail is the URL alone; non-404
    transport noise (WAF challenge / timeout) collapses into one count-free
    finding so a flaky night can't mint fake "new" rows.
    """
    import urllib.error
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor

    index_file = PROJECT_ROOT / "web" / "race-index.json"
    try:
        races = json.loads(index_file.read_text())["races"]  # compact keys: s=slug
    except (OSError, ValueError, KeyError) as e:
        return [Finding("prep-kit-coverage-failed", YELLOW, "medium",
                        "Prep-Kit Coverage Check Failed", str(e)[:200],
                        "Couldn't read web/race-index.json.", None,
                        "prep_kit_coverage")]

    targets = [(r["s"], f"https://xcskilabs.com/race/{r['s']}/prep-kit/")
               for r in races if r.get("s")]

    def status_of(url: str) -> int | None:
        req = urllib.request.Request(url, headers={"User-Agent": "GG-MissionControl/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                return resp.status
        except urllib.error.HTTPError as exc:
            return exc.code
        except urllib.error.URLError:
            return None

    with ThreadPoolExecutor(max_workers=12) as pool:
        statuses = list(pool.map(lambda t: status_of(t[1]), targets))

    findings: list[Finding] = []
    verified_count = 0
    blocked_count = 0
    for (slug, url), status in zip(targets, statuses):
        if status == 200:
            verified_count += 1
            continue
        if status == 404:
            findings.append(Finding(
                "prep-kit-missing", YELLOW, "high",
                f"Prep kit missing: {slug}", url,
                "Race page carries the gate but the kit page 404s — regenerate "
                f"(scripts/generate_prep_kit.py --slug {slug}) and deploy "
                "(scripts/deploy.py --sync-pages).", None,
                "prep_kit_coverage"))
        else:
            blocked_count += 1
    if blocked_count > 0:
        if targets and verified_count == 0 and blocked_count == len(targets):
            findings.append(Finding(
                "prep-kit-check-total-blackout", RED, "critical",
                "Prep-Kit Coverage 100% Blocked (Total Blackout)",
                f"0 of {len(targets)} prep-kit URLs verified cleanly — every probed "
                f"URL returned non-404 errors (WAF challenge / timeout)",
                "100% blackout on live prep-kit check — never baselined (RED). "
                "Check site availability and SiteGround WAF rules immediately.",
                None, "prep_kit_coverage"))
        else:
            findings.append(Finding(
                "prep-kit-check-blocked", YELLOW, "low",
                "Prep-Kit Coverage Partially Blocked",
                "some kit URLs returned non-404 errors (WAF challenge / timeout) — "
                "coverage unverified for those",
                "Transport noise, usually WAF variance. Re-run; investigate only "
                "if it persists across days.", None, "prep_kit_coverage"))
    return findings


def run_live_link_check() -> list[Finding]:
    """Run the existing live checker as a subprocess and parse its DEAD LINKS block.
    A dead link on the money path (/questionnaire/ or /coaching/) is a RED P0."""
    try:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_DIR / "check_links.py")],
            capture_output=True, text=True, timeout=900)
    except Exception as e:  # noqa: BLE001
        return [Finding("live-check-failed", YELLOW, "medium", "Live Check Failed",
                        str(e), "The live link checker couldn't run — check network/site.",
                        None, "check_links")]
    findings: list[Finding] = []
    # Sectioned parse: an entry line only counts for the section whose header
    # was seen last, and any non-entry line closes the section.
    challenged: list[str] = []
    dead: list[tuple[str, str]] = []
    verified_clean: int | None = None
    total_probed: int | None = None
    checked_urls_total: int | None = None
    sample_verified: int | None = None
    section = None
    for line in proc.stdout.splitlines():
        vm = re.match(r"Verified cleanly:\s+(\d+)\s+of\s+(\d+)\s+probed URLs", line)
        if vm:
            verified_clean = int(vm.group(1))
            total_probed = int(vm.group(2))
            section = None
            continue
        sm = re.match(r"Checked\s+(\d+)\s+of\s+(\d+)\s+live race sample pages", line)
        if sm:
            sample_verified = int(sm.group(1))
            section = None
            continue
        cm = re.match(r"Checked\s+(\d+)\s+CTA URLs\s+\+\s+(\d+)(?:\s+of\s+\d+)?\s+discovered URLs", line)
        if cm:
            checked_urls_total = int(cm.group(1)) + int(cm.group(2))
            section = None
            continue
        if line.startswith("WAF-CHALLENGED"):
            section = "waf"
            continue
        if line.startswith("DEAD LINKS"):
            section = "dead"
            continue
        m = re.match(r"\s+(\d+|ERR)\s+(\S+)$", line)
        if not m:
            section = None
            continue
        if section == "waf":
            challenged.append(m.group(2))
        elif section == "dead":
            dead.append((m.group(1), m.group(2)))
    if challenged:
        shown = sorted(set(challenged))
        if verified_clean is not None and total_probed is not None:
            is_total_blackout = total_probed > 0 and verified_clean == 0 and not dead
        elif checked_urls_total is not None and checked_urls_total > 0:
            sample_blackout = sample_verified is None or sample_verified == 0
            is_total_blackout = sample_blackout and len(shown) >= checked_urls_total and not dead
        else:
            is_total_blackout = False

        if is_total_blackout:
            probed_label = total_probed if total_probed is not None else len(shown)
            findings.append(Finding(
                "live-check-total-blackout", RED, "critical",
                "Live Check 100% Blocked (Total Blackout)",
                f"0 of {probed_label} URLs verified cleanly — every probed URL was "
                f"WAF-challenged or failed at the connection level ({len(shown)} blocked): "
                + " ".join(shown[:12])
                + (f" (+{len(shown) - 12} more)" if len(shown) > 12 else ""),
                "100% of live link checks were blocked by SiteGround WAF or connection "
                "errors — zero pages were verified. Never baselined (RED). Check site "
                "availability and WAF rules immediately.",
                None, "check_links"))
        else:
            findings.append(Finding(
                "live-check-challenged", YELLOW, "low", "Live Check Challenged by WAF",
                f"{len(shown)} URLs unverifiable after backoff retries (SiteGround bot "
                f"challenge, HTTP 202, or a connection timeout/reset under WAF pressure): "
                + " ".join(shown[:12])
                + (f" (+{len(shown) - 12} more)" if len(shown) > 12 else ""),
                "The scanner tripped SiteGround's bot protection (or had its connections "
                "stalled/dropped by it), so these URLs could not be verified this run — an "
                "inconclusive scan, not an outage (Roadie Labs 2026-07-22: 18 false "
                "money-path-404/dead-link findings were exactly this; #12: one ERR "
                "dead-link was a timeout). Re-run later; investigate only if it persists "
                "across days.",
                None, "check_links"))
    for status, url in dead:
        money = "/questionnaire/" in url or "/coaching/" in url
        findings.append(Finding(
            "money-path-404" if money else "dead-link",
            RED if money else YELLOW,
            "critical" if money else "medium",
            "Money-Path 404" if money else "Dead Link",
            f"{status}  {url}",
            ("A conversion link a visitor clicks is dead — likely the questionnaire/"
             "coaching dir isn't deployed or the cache wasn't purged. Money path, so "
             "a human confirms the re-deploy.") if money else
            "A same-site link is dead — a human confirms the fix.",
            None, "check_links"))
    # A crash or parse drift must be a finding, never a silent green:
    # rc 0 = clean, rc 1 = dead links (must have parsed some),
    # rc 2 = inconclusive (must have parsed a WAF block).
    rc = proc.returncode
    if rc not in (0, 1, 2) or (rc == 1 and not dead) or (rc == 2 and not challenged):
        findings.append(Finding(
            "live-check-failed", YELLOW, "medium", "Live Check Failed",
            f"check_links.py exited {rc} but its output parsed to "
            f"{len(dead)} dead / {len(challenged)} challenged URLs; "
            f"stderr tail: {proc.stderr[-400:].strip() or '(empty)'}",
            "The live link checker crashed or its output format drifted from what "
            "this parser expects — the site was NOT verified this run.",
            None, "check_links"))
    return findings


# ── Report + ledger ───────────────────────────────────────────────────────────
def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fingerprint(f: Finding) -> str:
    """Stable identity for a finding, so the baseline can recognise a recurrence.
    
    For certain finding codes with inherently volatile details (e.g. WAF-challenged
    URL lists that shift run-to-run, or transport-noise blockers), we fingerprint
    on the code alone so the finding can stabilize against the baseline even when
    the specific URLs/counts vary. The full detail is still preserved in the
    finding payload for human visibility.
    """
    # Finding codes with volatile details that should fingerprint on code alone:
    # - live-check-challenged: list of WAF-challenged URLs changes each run
    # - prep-kit-check-blocked: transport noise, no stable URL list
    VOLATILE_CODES = {
        "live-check-challenged",
        "prep-kit-check-blocked",
    }
    
    if f.code in VOLATILE_CODES:
        return f.code
    
    return f"{f.code}::{f.detail}"


def load_baseline() -> set[str]:
    """Fingerprints the user has accepted as known backlog (not alerted nightly).
    SAFETY: WAF-block findings are never suppressed via baseline.json."""
    if not BASELINE_FILE.exists():
        return set()
    try:
        fps = set(json.loads(BASELINE_FILE.read_text(encoding="utf-8")).get("fingerprints", []))
        return {
            fp for fp in fps
            if fp not in WAF_BLOCK_CODES and not any(fp.startswith(f"{code}::") for code in WAF_BLOCK_CODES)
        }
    except (OSError, json.JSONDecodeError):
        return set()


def mark_new(findings: list[Finding], baseline: set[str]) -> None:
    """Flag each finding new/known vs the baseline. SAFETY: RED findings (money
    path / security / systemic) and WAF-block findings are ALWAYS treated as new —
    you can never accidentally baseline away an emergency or a WAF block."""
    for f in findings:
        f.new = f.lane == RED or f.code in WAF_BLOCK_CODES or fingerprint(f) not in baseline


def write_outputs(findings: list[Finding], mode: dict) -> dict:
    IMMUNE_DIR.mkdir(exist_ok=True)
    lanes = {GREEN: 0, YELLOW: 0, RED: 0}
    for f in findings:
        lanes[f.lane] += 1
    new_ct = sum(1 for f in findings if f.new)
    report = {
        "brand": BRAND,
        "generated_at": now_iso(),
        "mode": mode,
        "counts": {"total": len(findings), **lanes,
                   "new": new_ct, "backlog": len(findings) - new_ct},
        "findings": [asdict(f) for f in findings],
    }
    REPORT_FILE.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    # Append a compact run record to the scan telemetry (gitignored; feeds the streak).
    # The permanent ledger.jsonl is reserved for type:"fix" records (the memory) so it
    # only changes when something is actually healed — no git noise from routine scans.
    run_record = {
        "ts": report["generated_at"], "type": "scan", "brand": BRAND,
        "mode": mode, "counts": report["counts"],
        "codes": sorted({f.code for f in findings}),
    }
    with SCANS_FILE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(run_record) + "\n")
    return report


def print_digest(report: dict) -> None:
    findings = [Finding(**f) for f in report["findings"]]
    c = report["counts"]
    new = [f for f in findings if f.new]
    known = [f for f in findings if not f.new]
    print("=" * 60)
    print(f"🩺 {BRAND} — Immune scan  ({report['generated_at']})")
    print(f"   mode: {report['mode']}")
    print("=" * 60)

    def block(items, lane, emoji, label):
        items = [f for f in items if f.lane == lane]
        if not items:
            return
        print(f"\n{emoji} {label} ({len(items)})")
        # Group by code so a big class shows as a count + a few examples, not a wall.
        by_code: dict[str, list[Finding]] = {}
        for f in items:
            by_code.setdefault(f.code, []).append(f)
        for code, group in sorted(by_code.items(), key=lambda kv: -len(kv[1])):
            head = group[0]
            print(f"   • {code} ({len(group)}) — {head.remedy}")
            for f in group[:3]:
                print(f"       – {f.detail}")
            if len(group) > 3:
                print(f"       … +{len(group) - 3} more")

    if new:
        print(f"\n🆕 NEW SINCE LAST ACCEPTED BASELINE ({len(new)}) — this is what to look at")
        block(new, RED, "🔴", "ISSUE (money path / security / systemic — never auto-fixed)")
        block(new, YELLOW, "🟡", "NEEDS YOU (a fix is proposed → PR for your approval)")
        block(new, GREEN, "🟢", "AUTO-HEALABLE (the loop would fix these itself)")

    if known:
        by_code: dict[str, int] = {}
        for f in known:
            by_code[f.code] = by_code.get(f.code, 0) + 1
        print(f"\n📉 KNOWN BACKLOG ({len(known)}) — accepted, tracked, not alerted")
        for code, n in sorted(by_code.items(), key=lambda kv: -kv[1]):
            print(f"   · {n:>4}  {code}")

    print("\n" + "-" * 60)
    print(f"total {c['total']}  |  🆕 new {c.get('new', c['total'])}  📉 backlog {c.get('backlog', 0)}"
          f"  |  🟢 {c['green']}  🟡 {c['yellow']}  🔴 {c['red']}")
    if c["total"] == 0:
        print("🧬 All clear. Streak intact.")
    elif not new:
        print("🧬 Nothing new — all findings are accepted backlog.")
    print("-" * 60)


def main() -> int:
    parser = argparse.ArgumentParser(description="XC Ski Labs immune system — Layer 1 verifier")
    parser.add_argument("--regen", action="store_true",
                        help="regenerate output/ first (enables page/branding/homepage checks)")
    parser.add_argument("--live", action="store_true",
                        help="also run the live money-path / 404 check (network)")
    parser.add_argument("--json", action="store_true", help="print machine JSON only")
    parser.add_argument("--fail-on", choices=["red", "any"], default="any",
                        help="exit non-zero on RED only, or on any NEW RED/YELLOW (default: any)")
    parser.add_argument("--accept-baseline", action="store_true",
                        help="catalogue ALL current findings as accepted backlog "
                             "(they stop alerting; only new/worsening issues alert after)")
    args = parser.parse_args()

    findings: list[Finding] = []
    if args.regen:
        for cmd in (REGEN_INDEX, REGEN_PAGES, REGEN_PREPKIT, REGEN_HOME):
            proc = subprocess.run(
                cmd.split(), cwd=PROJECT_ROOT, check=False,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
            )
            if proc.returncode != 0:
                stderr_lines = [line.strip() for line in (proc.stderr or "").splitlines() if line.strip()]
                detail = f"{cmd} exited with code {proc.returncode}"
                if stderr_lines:
                    detail += f": {stderr_lines[-1]}"
                findings.append(Finding(
                    "regen-failed", RED, "critical",
                    f"Generator failed during --regen ({cmd.split()[1]})",
                    detail,
                    "Fix the failing generator before trusting or deploying output/.",
                    None, source="regen",
                ))

    findings += run_preflight(args.regen)
    findings += check_money_path_wiring()
    findings += check_fuzzy_duplicates()
    if args.live:
        findings += run_live_link_check()
        findings += run_prep_kit_coverage()

    if args.accept_baseline:
        # RED and WAF-block findings are never baselined (mark_new keeps them alerting).
        fps = sorted({
            fingerprint(f)
            for f in findings
            if f.lane != RED and f.code not in WAF_BLOCK_CODES
        })
        IMMUNE_DIR.mkdir(exist_ok=True)
        BASELINE_FILE.write_text(json.dumps(
            {"accepted_at": now_iso(), "brand": BRAND, "fingerprints": fps}, indent=2) + "\n",
            encoding="utf-8")
        reds = sum(1 for f in findings if f.lane == RED)
        print(f"✅ Accepted {len(fps)} findings as known backlog for {BRAND}.")
        if reds:
            print(f"⚠️  {reds} RED finding(s) were NOT baselined — they will keep alerting.")
        return 0

    mark_new(findings, load_baseline())
    mode = {"regen": args.regen, "live": args.live}
    report = write_outputs(findings, mode)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_digest(report)

    # Non-zero only on NEW attention-worthy findings, so CI / the agent gate on
    # what changed, not on accepted backlog.
    new = [f for f in findings if f.new]
    if args.fail_on == "red":
        return 1 if any(f.lane == RED for f in new) else 0
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
