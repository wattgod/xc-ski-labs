#!/usr/bin/env python3
"""
XC Ski Labs — Deploy to SiteGround via tar+ssh

Uploads race pages, search UI, homepage, and search index
to SiteGround. Same pattern as Gravel God deploy.

Usage:
    python deploy.py --sync-pages                 # race pages to /race/
    python deploy.py --sync-homepage               # homepage to site root
    python deploy.py --sync-search                 # search UI + index to /search/
    python deploy.py --sync-index                  # race-index.json + search page to /search/
    python deploy.py --sync-sitemap                # sitemap to site root
    python deploy.py --sync-training               # training plans to /training-plans/
    python deploy.py --sync-coaching               # coaching page + intake form to /coaching/
    python deploy.py --sync-consulting             # consulting page + intake + confirmed to /consulting/
    python deploy.py --sync-thanks                 # success page to /thanks/
    python deploy.py --sync-feeds                  # llms.txt, RSS, robots.txt, race dates
    python deploy.py --sync-llms                   # regenerate + upload llms.txt/llms-full.txt/IndexNow key
    python deploy.py --sync-markdown                # markdown race profiles to /race/{slug}.md
    python deploy.py --sync-markdown --ping-indexnow # markdown sync + IndexNow ping (non-fatal)
    python deploy.py --purge-cache                 # purge SiteGround caches
    python deploy.py --deploy-all                  # everything + cache purge
"""

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
SSH_KEY = Path.home() / ".ssh" / "xcskilabs_key"
# Every generated folder in output/ that is not a race page. A folder missing from this set is
# uploaded to /race/<name>/ as if it were a race: "consulting" and "course" were, until 2026-11-22.
NON_RACE_OUTPUT_DIRS = {"about", "weekly", "coaching", "coaching-exit", "consulting", "course", "feed", "goals", "guide", "methodology", "privacy", "questionnaire", "search", "terms", "thanks", "training-plans"}
SITE_URL = "https://xcskilabs.com"


def get_ssh_credentials():
    """Return (host, user, port) or None with warning."""
    host = os.environ.get("GL_SSH_HOST") or os.environ.get("SSH_HOST")
    user = os.environ.get("GL_SSH_USER") or os.environ.get("SSH_USER")
    port = os.environ.get("GL_SSH_PORT") or os.environ.get("SSH_PORT", "18765")

    if not all([host, user]):
        print("  SSH credentials not set. Required env vars:")
        print("   GL_SSH_HOST, GL_SSH_USER (optional: GL_SSH_PORT)")
        return None
    if not SSH_KEY.exists():
        print(f"  SSH key not found: {SSH_KEY}")
        return None
    return host, user, port


_SAFE_REMOTE_BASE_RE = re.compile(r"^(?:~/|/)[A-Za-z0-9._/@+-]+(?:/[A-Za-z0-9._/@+-]+)*$")


def get_remote_base():
    """Return the validated remote public_html path."""
    base = os.environ.get(
        "GL_REMOTE_BASE",
        "~/www/xcskilabs.com/public_html",
    ).strip().rstrip("/")
    if not base or ".." in base.split("/") or not _SAFE_REMOTE_BASE_RE.fullmatch(base):
        raise ValueError(f"Unsafe GL_REMOTE_BASE: {base!r}")
    return base


def _quote_remote(path: str) -> str:
    """Shell-quote a remote path for SSH commands, preserving a leading ~/."""
    if path == "~":
        return '"$HOME"'
    if path.startswith("~/"):
        rel = path[2:]
        return '"$HOME/"' + shlex.quote(rel)
    return shlex.quote(path)


def _ssh_run(host, user, port, cmd, timeout=30):
    """Run a command over SSH. Returns (success, stdout, stderr)."""
    try:
        result = subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}", cmd,
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return result.returncode == 0, result.stdout.strip(), result.stderr.strip()
    except subprocess.TimeoutExpired:
        return False, "", "Timed out"
    except Exception as e:
        return False, "", str(e)


def _scp_upload(host, user, port, local_path, remote_path, timeout=30):
    """Upload a single file via SCP."""
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(local_path), f"{user}@{host}:{remote_path}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return True
    except subprocess.CalledProcessError as e:
        print(f"  SCP failed: {e.stderr.strip()}")
        return False
    except subprocess.TimeoutExpired:
        print("  SCP timed out")
        return False


def _tar_ssh_upload(host, user, port, local_dir, remote_dir, timeout=300):
    """Upload a directory via tar+ssh pipe."""
    items = [p.name for p in sorted(Path(local_dir).iterdir())]
    if not items:
        print("  No files to upload")
        return False

    tar_cmd = ["tar", "-cf", "-", "-C", str(local_dir)] + items
    ssh_cmd = [
        "ssh", "-i", str(SSH_KEY), "-p", port,
        f"{user}@{host}",
        f"tar -xf - -C {_quote_remote(remote_dir)}",
    ]

    tar_proc = None
    ssh_proc = None
    try:
        tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        ssh_proc = subprocess.Popen(
            ssh_cmd, stdin=tar_proc.stdout,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        tar_proc.stdout.close()
        stdout, stderr = ssh_proc.communicate(timeout=timeout)
        tar_err_stream = getattr(tar_proc, "stderr", None)
        tar_stderr = tar_err_stream.read() if tar_err_stream else b""
        tar_proc.wait(timeout=30)

        if tar_proc.returncode != 0:
            print(f"  tar failed (exit {tar_proc.returncode}): {tar_stderr.decode(errors='replace').strip()}")
            return False
        if ssh_proc.returncode != 0:
            print(f"  tar+ssh failed: {stderr.decode(errors='replace').strip()}")
            return False
        return True
    except subprocess.TimeoutExpired:
        print("  Upload timed out")
        if tar_proc is not None:
            tar_proc.kill()
            tar_proc.wait()
        if ssh_proc is not None:
            ssh_proc.kill()
            ssh_proc.wait()
        return False
    except Exception as e:
        print(f"  Upload error: {e}")
        return False


# ── Sync Functions ────────────────────────────────────────────


def sync_pages(pages_dir=None):
    """Upload race pages to /race/ on SiteGround via tar+ssh.

    Uses {slug}/index.html directory structure from the output dir.
    """
    if not ensure_media():
        return False
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    pages_path = Path(pages_dir) if pages_dir else PROJECT_ROOT / "output"
    if not pages_path.exists():
        print(f"  Pages directory not found: {pages_path}")
        return False

    remote_base = f"{get_remote_base()}/race"

    # Find all slug directories with index.html
    slug_dirs = [
        d for d in sorted(pages_path.iterdir())
        if d.is_dir() and d.name not in NON_RACE_OUTPUT_DIRS and (d / "index.html").exists()
    ]

    if not slug_dirs:
        print(f"  No race page directories found in {pages_path}")
        return False

    # Create remote directory
    q_remote_base = _quote_remote(remote_base)
    ok, _, err = _ssh_run(host, user, port,
                          f"mkdir -p {q_remote_base} && chmod 755 {q_remote_base}")
    if not ok:
        print(f"  Failed to create remote directory: {err}")
        return False

    # Build staging directory with just the slug/index.html dirs
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        for slug_dir in slug_dirs:
            dst = tmpdir / slug_dir.name
            shutil.copytree(slug_dir, dst)

        page_count = len(slug_dirs)
        # Slug dirs now carry prep-kit/ subpages — validate against what was
        # actually staged, not the slug count, or the check warns forever.
        staged_count = sum(1 for _ in tmpdir.rglob("index.html"))
        print(f"  Uploading {page_count} race pages ({staged_count} documents) via tar+ssh...")

        if not _tar_ssh_upload(host, user, port, tmpdir, remote_base):
            return False

    # Fix permissions
    _ssh_run(host, user, port, f"chmod -R 755 {q_remote_base}")

    # Post-deploy validation: count remote index.html files
    ok, stdout, _ = _ssh_run(
        host, user, port,
        f"find {q_remote_base} -name index.html | wc -l",
        timeout=30,
    )
    if ok and stdout.strip().isdigit():
        remote_count = int(stdout.strip())
        if remote_count != staged_count:
            print(f"  WARNING: expected {staged_count} index.html files on remote, found {remote_count}")
        else:
            print(f"  Verified: {remote_count} index.html files on remote")

    print(f"  Deployed {page_count} race pages to /race/")
    return True


def sync_homepage(homepage_file=None):
    """Upload homepage and the shared brand mark to the site root."""
    if not ensure_media():
        return False
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    homepage = Path(homepage_file) if homepage_file else PROJECT_ROOT / "output" / "index.html"
    if not homepage.exists():
        print(f"  Homepage not found: {homepage}")
        return False

    remote_base = get_remote_base()

    # Create a homepage directory structure
    # Deploy as /index.html at the root (or alongside WordPress)
    # Since WordPress is at the root, we deploy to /races/ or similar
    # Or if this IS the primary domain, straight to root
    ok, _, err = _ssh_run(host, user, port, f"mkdir -p {_quote_remote(remote_base)}")
    if not ok:
        print(f"  Failed to create remote directory: {err}")
        return False

    # The strap lockup mark and the favicon (the book's small mark) go up
    # before any page that references them.
    for name in ("xc-logo.svg", "favicon.svg"):
        mark = PROJECT_ROOT / "web" / name
        if not mark.exists():
            print(f"  Brand mark not found: {mark}")
            return False
        if not _scp_upload(host, user, port, mark, f"{remote_base}/{name}"):
            return False
    if not _scp_upload(host, user, port, homepage, f"{remote_base}/index.html"):
        print("  FAILED: brand marks uploaded but homepage did not")
        return False
    print("  Deployed homepage, logo and favicon to /")
    return True


def sync_media():
    """Upload the technique loops (web/media/loops/: muted MP4 + poster JPG per technique) to /media/loops/.
    Runs before the pages in --deploy-all so no page ever points at a loop the server doesn't have."""
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh
    local = PROJECT_ROOT / "web" / "media" / "loops"
    files = sorted(p for p in local.glob("*") if p.suffix in (".mp4", ".jpg"))
    if not files:
        print(f"  No loop media in {local}")
        return False
    remote_dir = f"{get_remote_base()}/media/loops"
    q_media_dir = _quote_remote(f"{get_remote_base()}/media")
    q_remote_dir = _quote_remote(remote_dir)
    ok, _, err = _ssh_run(host, user, port, f"mkdir -p {q_remote_dir} && chmod 755 {q_media_dir} {q_remote_dir}")
    if not ok:
        print(f"  Failed to create {remote_dir}: {err}")
        return False
    if not _tar_ssh_upload(host, user, port, local, remote_dir):
        return False
    if not media_on_server(host, user, port, files, remote_dir):
        return False
    print(f"  Deployed {len(files)} technique-loop files to /media/loops/")
    return True


def media_on_server(host, user, port, files, remote_dir):
    """Pitfall #36: verify, don't assume. Every local loop file must be on the server under the same name with
    the same byte size (a stale extra file can't hide a missing one)."""
    ok, out, err = _ssh_run(host, user, port,
                            f"cd {_quote_remote(remote_dir)} 2>/dev/null && for f in *.mp4 *.jpg; do [ -f \"$f\" ] && echo \"$f $(wc -c < \"$f\")\"; done; true")
    if not ok:
        print(f"  FAILED: could not list {remote_dir}: {err}")
        return False
    remote = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            remote[parts[0]] = int(parts[1])
    bad = [f.name for f in files if remote.get(f.name) != f.stat().st_size]
    if bad:
        print(f"  FAILED: {len(bad)} loop files missing or different on the server: {', '.join(bad[:5])}")
        return False
    return True


_MEDIA_READY = False


def ensure_media():
    """Pages point at /media/loops/: upload (and verify) the loops before any page that uses them, once per run."""
    global _MEDIA_READY
    if not _MEDIA_READY:
        _MEDIA_READY = bool(sync_media())
        if not _MEDIA_READY:
            print("  Stopping: the technique loops are not on the server, so pages that show them are not uploaded.")
    return _MEDIA_READY


def sync_search():
    """Upload search UI (HTML + JS + index) to /search/ on SiteGround."""
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    # The script (one year) and index (180 days) are long-cached; never ship
    # a page that names either without its current content hash.
    problem = _search_script_version_problem()
    if problem:
        print(f"  REFUSING search deploy: {problem}")
        return False

    web_dir = PROJECT_ROOT / "web"
    remote_search = f"{get_remote_base()}/search"

    q_remote_search = _quote_remote(remote_search)
    ok, _, err = _ssh_run(host, user, port,
                          f"mkdir -p {q_remote_search} && chmod 755 {q_remote_search}")
    if not ok:
        print(f"  Failed to create /search/ directory: {err}")
        return False

    # Order matters: the page names the script by hash, so the script (and
    # the index it fetches) must be live before the page that points at it.
    # Otherwise a visitor in between caches the OLD script under the NEW URL
    # for a year. Each file is uploaded beside its target and renamed into
    # place, and the run stops at the first failure so the page never goes
    # out ahead of its script.
    files = [
        (web_dir / "nordic-lab-search.js", f"{remote_search}/nordic-lab-search.js"),
        (web_dir / "race-index.json", f"{remote_search}/race-index.json"),
        (web_dir / "nordic-lab-search.html", f"{remote_search}/index.html"),
    ]
    missing = [local.name for local, _ in files if not local.exists()]
    if missing:
        print(f"  FAILED: missing {', '.join(missing)}; nothing uploaded")
        return False

    for done, (local, remote) in enumerate(files):
        if not _scp_replace(host, user, port, local, remote):
            print(f"  FAILED: stopped at {local.name} after {done}/{len(files)} files")
            return False

    print(f"  Deployed search UI ({len(files)} files) to /search/")
    return True


def _scp_replace(host, user, port, local_path, remote_path):
    """Upload to a temporary name beside the target, then rename it into place."""
    tmp = f"{remote_path}.uploading-{os.getpid()}"
    q_tmp = _quote_remote(tmp)
    q_remote_path = _quote_remote(remote_path)
    if not _scp_upload(host, user, port, local_path, tmp):
        _ssh_run(host, user, port, f"rm -f {q_tmp}")
        return False
    ok, _, err = _ssh_run(host, user, port, f"chmod 644 {q_tmp} && mv -f {q_tmp} {q_remote_path}")
    if not ok:
        print(f"  Rename into place failed for {remote_path}: {err}")
        _ssh_run(host, user, port, f"rm -f {q_tmp}")
    return ok


def _search_script_version_problem():
    """Run scripts/search_script_version.check(), however this module was imported."""
    if str(SCRIPT_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR))
    from search_script_version import check
    return check()


def sync_index():
    """Upload race-index.json, then the search page that names it by hash, to /search/."""
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    # The index is cached for 180 days and fetched as race-index.json?v=<hash>;
    # a new index only reaches returning visitors with a page naming its hash.
    problem = _search_script_version_problem()
    if problem:
        print(f"  REFUSING index deploy: {problem}")
        return False

    web_dir = PROJECT_ROOT / "web"
    remote_search = f"{get_remote_base()}/search"
    # Index first: the page must never name a hash the server can't serve yet.
    files = [
        (web_dir / "race-index.json", f"{remote_search}/race-index.json"),
        (web_dir / "nordic-lab-search.html", f"{remote_search}/index.html"),
    ]
    missing = [local.name for local, _ in files if not local.exists()]
    if missing:
        print(f"  FAILED: missing {', '.join(missing)}; nothing uploaded")
        return False

    for done, (local, remote) in enumerate(files):
        if not _scp_replace(host, user, port, local, remote):
            print(f"  FAILED: stopped at {local.name} after {done}/{len(files)} files")
            return False
    print("  Deployed race-index.json and the search page that loads it to /search/")
    return True


def sync_sitemap():
    """Upload sitemap.xml to site root."""
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    # generate_sitemap.py writes output/sitemap.xml — prefer it; web/ copy is legacy
    sitemap = PROJECT_ROOT / "output" / "sitemap.xml"
    if not sitemap.exists():
        sitemap = PROJECT_ROOT / "web" / "sitemap.xml"
    if not sitemap.exists():
        print("  sitemap.xml not found — generate it first")
        return False

    remote = f"{get_remote_base()}/sitemap.xml"
    if _scp_upload(host, user, port, sitemap, remote):
        print("  Deployed sitemap.xml")
        return True
    return False


def sync_training():
    """Upload training plans page to /training-plans/ on SiteGround."""
    if not ensure_media():
        return False
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    training_dir = PROJECT_ROOT / "output" / "training-plans"
    training_file = training_dir / "index.html"
    if not training_file.exists():
        print(f"  Training plans page not found: {training_file}")
        print("  Run: python wordpress/generate_training_plans.py")
        return False

    remote_dir = f"{get_remote_base()}/training-plans"
    q_remote_dir = _quote_remote(remote_dir)
    ok, _, err = _ssh_run(host, user, port,
                          f"mkdir -p {q_remote_dir} && chmod 755 {q_remote_dir}")
    if not ok:
        print(f"  Failed to create /training-plans/ directory: {err}")
        return False

    # Stripe sends a paying skier to /training-plans/success/ (the checkout
    # server's success_url), so the plan page never ships without it.
    success_file = training_dir / "success" / "index.html"
    if not success_file.exists():
        print(f"  Plan success page not found: {success_file}")
        print("  Run: python wordpress/generate_success.py")
        return False

    if not _scp_upload(host, user, port, training_file, f"{remote_dir}/index.html"):
        return False
    q_success_dir = _quote_remote(f"{remote_dir}/success")
    ok, _, err = _ssh_run(host, user, port,
                          f"mkdir -p {q_success_dir} && chmod 755 {q_success_dir}")
    if not ok:
        print(f"  Failed to create /training-plans/success/ directory: {err}")
        return False
    if _scp_upload(host, user, port, success_file, f"{remote_dir}/success/index.html"):
        print("  Deployed training plans page to /training-plans/ and /training-plans/success/")
        return True
    return False


def sync_coaching():
    """Upload the coaching landing page (/coaching/) and intake form
    (/coaching/apply/) to SiteGround.

    Uses the same scp-per-file, count-successes pattern as sync_search()
    (repo pitfall #35: fail on partial deploys — return success ==
    len(files), not success > 0).
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    remote_base = get_remote_base()
    files = [
        (
            PROJECT_ROOT / "output" / "coaching" / "index.html",
            f"{remote_base}/coaching",
            f"{remote_base}/coaching/index.html",
            "wordpress/generate_coaching.py",
        ),
        (
            PROJECT_ROOT / "output" / "coaching" / "apply" / "index.html",
            f"{remote_base}/coaching/apply",
            f"{remote_base}/coaching/apply/index.html",
            "wordpress/generate_coaching_apply.py",
        ),
    ]

    missing = [(local, gen) for local, _, _, gen in files if not local.exists()]
    if missing:
        for local, gen in missing:
            print(f"  Coaching page not found: {local}")
            print(f"  Run: python {gen}")
        return False

    # Images go up before the page, so the live page never points at a
    # picture that isn't there yet. Any failure stops the deploy here.
    img_dir = PROJECT_ROOT / "output" / "coaching" / "img"
    images = sorted(img_dir.glob("*.webp"))
    if not images:
        print(f"  Coaching images not found in {img_dir}")
        print("  Run: python wordpress/generate_coaching.py")
        return False
    remote_img_dir = f"{remote_base}/coaching/img"
    q_remote_img_dir = _quote_remote(remote_img_dir)
    ok, _, err = _ssh_run(host, user, port,
                          f"mkdir -p {q_remote_img_dir} && chmod 755 {q_remote_img_dir}")
    if not ok:
        print(f"  Failed to create {remote_img_dir}: {err}")
        return False
    for image in images:
        if not _scp_upload(host, user, port, image, f"{remote_img_dir}/{image.name}"):
            print(f"  FAILED: coaching image upload {image.name}; page not deployed")
            return False
    print(f"  Uploaded {len(images)} coaching images to /coaching/img/")

    success = 0
    for local, remote_dir, remote_file, _ in files:
        q_remote_dir = _quote_remote(remote_dir)
        ok, _, err = _ssh_run(host, user, port,
                              f"mkdir -p {q_remote_dir} && chmod 755 {q_remote_dir}")
        if not ok:
            print(f"  Failed to create {remote_dir}: {err}")
            continue
        if _scp_upload(host, user, port, local, remote_file):
            success += 1

    if success == len(files):
        print("  Deployed coaching landing page (/coaching/) and intake form (/coaching/apply/)")
        return True

    print(f"  FAILED: partial coaching deploy {success}/{len(files)} files")
    return success == len(files)


def sync_consulting():
    """Upload the consulting landing page (/consulting/), intake form
    (/consulting/intake/), and confirmation page (/consulting/confirmed/)
    to SiteGround.

    Uses the same scp-per-file, count-successes pattern as sync_coaching()
    (repo pitfall #35: fail on partial deploys — return success ==
    len(files), not success > 0).
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    remote_base = get_remote_base()
    files = [
        (
            PROJECT_ROOT / "output" / "consulting" / "index.html",
            f"{remote_base}/consulting",
            f"{remote_base}/consulting/index.html",
            "wordpress/generate_consulting.py",
        ),
        (
            PROJECT_ROOT / "output" / "consulting" / "intake" / "index.html",
            f"{remote_base}/consulting/intake",
            f"{remote_base}/consulting/intake/index.html",
            "wordpress/generate_consult_intake.py",
        ),
        (
            PROJECT_ROOT / "output" / "consulting" / "confirmed" / "index.html",
            f"{remote_base}/consulting/confirmed",
            f"{remote_base}/consulting/confirmed/index.html",
            "wordpress/generate_consult_confirmed.py",
        ),
    ]

    missing = [(local, gen) for local, _, _, gen in files if not local.exists()]
    if missing:
        for local, gen in missing:
            print(f"  Consulting page not found: {local}")
            print(f"  Run: python {gen}")
        return False

    success = 0
    for local, remote_dir, remote_file, _ in files:
        q_remote_dir = _quote_remote(remote_dir)
        ok, _, err = _ssh_run(host, user, port,
                              f"mkdir -p {q_remote_dir} && chmod 755 {q_remote_dir}")
        if not ok:
            print(f"  Failed to create {remote_dir}: {err}")
            continue
        if _scp_upload(host, user, port, local, remote_file):
            success += 1

    if success == len(files):
        print("  Deployed consulting landing page (/consulting/), intake form "
              "(/consulting/intake/), and confirmation page (/consulting/confirmed/)")
        return True

    print(f"  FAILED: partial consulting deploy {success}/{len(files)} files")
    return success == len(files)


def _sync_static_page(name: str, remote_path: str):
    """Upload a single generated static page dir (output/{name}/index.html)."""
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    page_file = PROJECT_ROOT / "output" / name / "index.html"
    if not page_file.exists():
        print(f"  Page not found: {page_file}")
        print(f"  Run the matching wordpress/generate_*.py first")
        return False

    remote_dir = f"{get_remote_base()}/{remote_path}"
    q_remote_dir = _quote_remote(remote_dir)
    ok, _, err = _ssh_run(host, user, port,
                          f"mkdir -p {q_remote_dir} && chmod 755 {q_remote_dir}")
    if not ok:
        print(f"  Failed to create /{remote_path}/ directory: {err}")
        return False

    if _scp_upload(host, user, port, page_file, f"{remote_dir}/index.html"):
        print(f"  Deployed /{remote_path}/")
        return True
    return False


def sync_guide():
    """Upload the guide tree (pillar + chapters) to /guide/ via tar+ssh."""
    if not ensure_media():
        return False
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    guide_dir = PROJECT_ROOT / "output" / "guide"
    if not (guide_dir / "index.html").exists():
        print(f"  Guide not found: {guide_dir}")
        print("  Run: python3 scripts/generate_guide.py")
        return False

    remote_dir = f"{get_remote_base()}/guide"
    q_remote_dir = _quote_remote(remote_dir)
    ok, _, err = _ssh_run(host, user, port,
                          f"mkdir -p {q_remote_dir} && chmod 755 {q_remote_dir}")
    if not ok:
        print(f"  Failed to create /guide/ directory: {err}")
        return False

    if _tar_ssh_upload(host, user, port, guide_dir, remote_dir):
        _ssh_run(host, user, port, f"chmod -R 755 {q_remote_dir}")
        print("  Deployed guide (pillar + chapters) to /guide/")
        return True
    return False


def sync_questionnaire():
    """Upload plan questionnaire to /questionnaire/."""
    return _sync_static_page("questionnaire", "questionnaire")


def sync_goals():
    """Upload the season-goal lead page to /goals/."""
    return _sync_static_page("goals", "goals")


def sync_exit_interview():
    """Upload the athlete exit interview to /coaching/exit/."""
    return _sync_static_page("coaching-exit", "coaching/exit")


def sync_about():
    """Upload about page to /about/."""
    return _sync_static_page("about", "about")


def sync_weekly():
    """Upload the XC Ski Labs Weekly sign-up page to /weekly/."""
    return _sync_static_page("weekly", "weekly")


def sync_privacy():
    """Upload privacy policy to /privacy/."""
    return _sync_static_page("privacy", "privacy")


def sync_terms():
    """Upload terms of service to /terms/."""
    return _sync_static_page("terms", "terms")


def sync_methodology():
    """Upload scoring methodology to /methodology/."""
    return _sync_static_page("methodology", "methodology")


def sync_course():
    """Upload the course sales page to /course/ with its hero video and poster (the lessons are
    glide-labs-platform's, behind /learn/). Refuses when media the page references is missing."""
    media = [PROJECT_ROOT / "output" / "course" / name for name in ("v2-side.mp4", "v2-side.jpg")]
    for f in media:
        if not f.exists():
            print(f"  Hero media not found: {f}")
            print("  Run: python wordpress/generate_course.py")
            return False
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh
    remote_dir = f"{get_remote_base()}/course"
    q_remote_dir = _quote_remote(remote_dir)
    ok, _, err = _ssh_run(host, user, port, f"mkdir -p {q_remote_dir} && chmod 755 {q_remote_dir}")
    if not ok:
        print(f"  Failed to create /course/ directory: {err}")
        return False
    # Media before the page, so the page never goes up pointing at a file that is not there.
    # The video is about 10 MB: give it the time the tar uploads get.
    for f in media:
        if not _scp_upload(host, user, port, f, f"{remote_dir}/{f.name}", timeout=300):
            return False
        print(f"  Deployed /course/{f.name}")
    return _sync_static_page("course", "course")


def sync_thanks():
    """Upload payment success page to /thanks/."""
    return _sync_static_page("thanks", "thanks")


# favicon.svg and xc-logo.svg (the Sledge Stores marks) ride with the raster
# icons: every page references them, so they go up before any page does.
ICON_FILES = ("favicon.ico", "favicon-32.png", "apple-touch-icon.png", "favicon.svg", "xc-logo.svg")


def sync_icons():
    """Upload the raster icons browsers and iOS request from the site root
    (web/, built by scripts/build_icons.py from the Sledge Stores marks)."""
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh
    remote_base = get_remote_base()
    for name in ICON_FILES:
        local = PROJECT_ROOT / "web" / name
        if not local.exists():
            print(f"  Missing: {local} (run scripts/build_icons.py)")
            return False
        if not _scp_upload(host, user, port, local, f"{remote_base}/{name}"):
            return False
    print(f"  Deployed {', '.join('/' + n for n in ICON_FILES)}")
    return True


def sync_errors():
    """Upload web/.htaccess (www -> apex 301, ErrorDocument 404), output/404.html
    and web/.well-known/security.txt.

    The 404 page goes first so the ErrorDocument never points at a missing file.
    The live .htaccess, if any, is copied to .htaccess.bak-<timestamp> first.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh
    remote_base = get_remote_base()
    page = PROJECT_ROOT / "output" / "404.html"
    htaccess = PROJECT_ROOT / "web" / ".htaccess"
    for path in (page, htaccess):
        if not path.exists():
            print(f"  Missing: {path} (run wordpress/generate_404.py)")
            return False
    if not _scp_upload(host, user, port, page, f"{remote_base}/404.html"):
        return False
    ok, _, err = _ssh_run(
        host, user, port,
        f"cd {_quote_remote(remote_base)} && if [ -f .htaccess ]; then cp -p .htaccess .htaccess.bak-$(date +%Y%m%d%H%M%S); fi",
    )
    if not ok:
        print(f"  Could not back up the live .htaccess: {err}")
        return False
    if not _scp_upload(host, user, port, htaccess, f"{remote_base}/.htaccess"):
        return False
    security = PROJECT_ROOT / "web" / ".well-known" / "security.txt"
    ok, _, err = _ssh_run(host, user, port, f"mkdir -p {_quote_remote(f'{remote_base}/.well-known')}")
    if not ok or not _scp_upload(host, user, port, security, f"{remote_base}/.well-known/security.txt"):
        print(f"  FAILED: /.well-known/security.txt {err}")
        return False
    print("  Deployed /404.html, /.htaccess and /.well-known/security.txt")
    return True


def sync_feeds():
    """Upload race-dates.json, robots.txt and feed/races.xml (llms.txt: sync_llms)."""
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    output_dir = PROJECT_ROOT / "output"
    # llms.txt is not here: sync_llms owns it (regenerates, uploads, then
    # locks it 444), so uploading it again here was refused and failed the step.
    files = [
        (output_dir / "race-dates.json", f"{get_remote_base()}/race-dates.json"),
        (output_dir / "robots.txt", f"{get_remote_base()}/robots.txt"),
        (output_dir / "feed" / "races.xml", f"{get_remote_base()}/feed/races.xml"),
    ]
    missing = [str(local) for local, _ in files if not local.exists()]
    if missing:
        print("  Feed files missing:")
        for path in missing:
            print(f"   {path}")
        print("  Run: python scripts/generate_feeds.py")
        return False

    ok, _, err = _ssh_run(host, user, port, f"mkdir -p {_quote_remote(f'{get_remote_base()}/feed')}")
    if not ok:
        print(f"  Failed to create /feed/ directory: {err}")
        return False

    success = 0
    for local, remote in files:
        if _scp_upload(host, user, port, local, remote):
            success += 1

    if success == len(files):
        print("  Deployed feed files")
        return True
    print(f"  FAILED: partial feed deploy {success}/{len(files)} files")
    return False


def sync_llms(output_dir=None):
    """Regenerate then upload llms.txt, llms-full.txt, and the IndexNow key
    file to the site root.

    Regenerating here (rather than trusting whatever's on disk) keeps the
    "Last generated" date in llms.txt fresh at deploy time instead of going
    stale between manual generate_llms_txt.py runs.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    try:
        subprocess.run(
            [sys.executable, str(SCRIPT_DIR / "generate_llms_txt.py")],
            check=True, capture_output=True, text=True, timeout=60,
        )
        print("  Regenerated llms.txt + llms-full.txt")
    except subprocess.CalledProcessError as e:
        print(f"  llms.txt regeneration failed, uploading existing files: {e.stderr.strip()}")
    except Exception as e:
        print(f"  llms.txt regeneration failed, uploading existing files: {e}")

    out_dir = Path(output_dir) if output_dir else PROJECT_ROOT / "output"
    remote_base = get_remote_base()

    # /llms.txt is left chmod 444 on the server (see re-lock below) so a
    # server-side regenerator (AIOSEO) fails instead of clobbering our
    # content — same defense Gravel God runs. Unlock before our own upload.
    q_remote_llms = _quote_remote(f"{remote_base}/llms.txt")
    _ssh_run(host, user, port,
             f"chmod 644 {q_remote_llms} 2>/dev/null || true")

    import indexnow_ping
    files = [
        (out_dir / "llms.txt", f"{remote_base}/llms.txt"),
        (out_dir / "llms-full.txt", f"{remote_base}/llms-full.txt"),
        (
            PROJECT_ROOT / "web" / f"{indexnow_ping.INDEXNOW_KEY}.txt",
            f"{remote_base}/{indexnow_ping.INDEXNOW_KEY}.txt",
        ),
    ]

    success = 0
    for local, remote in files:
        if not local.exists():
            print(f"  Missing: {local}")
            if local.suffix == ".txt" and local.name in ("llms.txt", "llms-full.txt"):
                print("  Run: python scripts/generate_llms_txt.py first")
            continue
        if _scp_upload(host, user, port, local, remote):
            success += 1

    if success == len(files):
        # RE-LOCK: read-only is what actually keeps our content live —
        # nginx serves the physical file, so a writable llms.txt gets
        # displaced by the next server-side regeneration.
        _ssh_run(host, user, port,
                 f"chmod 444 {q_remote_llms} 2>/dev/null")
        print("  Deployed llms.txt + llms-full.txt + IndexNow key file to site root (llms.txt locked 444)")
        return True

    print(f"  FAILED: partial llms deploy {success}/{len(files)} files")
    return success == len(files)


def sync_markdown(markdown_dir=None):
    """Upload markdown race profiles to /race/{slug}.md via tar+ssh.

    Files are named {slug}.md in web/markdown/, so they upload as flat
    files straight into the existing /race/ slug-directory tree — this is
    what makes them resolvable at https://xcskilabs.com/race/{slug}.md.

    Returns the list of uploaded .md URLs on success (for IndexNow pinging),
    or None on failure.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    md_path = Path(markdown_dir) if markdown_dir else PROJECT_ROOT / "web" / "markdown"
    if not md_path.exists():
        print(f"  Markdown directory not found: {md_path}")
        print("  Run: python scripts/generate_markdown_profiles.py first")
        return None

    md_files = sorted(md_path.glob("*.md"))
    if not md_files:
        print(f"  No .md files found in {md_path}")
        return None

    remote_base = f"{get_remote_base()}/race"

    print(f"  Uploading {len(md_files)} markdown profiles via tar+ssh...")
    if not _tar_ssh_upload(host, user, port, md_path, remote_base):
        return None

    _ssh_run(host, user, port, f"chmod 644 {_quote_remote(remote_base)}/*.md 2>/dev/null")

    print(f"  Deployed {len(md_files)} markdown profiles to /race/*.md")
    return [f"{SITE_URL}/race/{f.stem}.md" for f in md_files]


def ping_indexnow(urls):
    """POST synced markdown URLs to IndexNow. Never fails the deploy — a
    ping failure (missing credentials, no synced URLs, network error) is
    a warning only."""
    if not urls:
        print("  --ping-indexnow had no synced URLs to ping (did --sync-markdown succeed?)")
        return False
    try:
        import indexnow_ping
        indexnow_ping.ping(urls)
        return True
    except Exception as e:
        print(f"  IndexNow ping failed (non-fatal): {e}")
        return False


def purge_cache():
    """Purge SiteGround caches via site-tools-client (static site — no wp-cli).

    Returns True on success, "manual" with instructions otherwise (non-fatal).
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    ok, stdout, stderr = _ssh_run(
        host, user, port,
        "site-tools-client domain update id=1 flush_cache=1 2>&1",
        timeout=30,
    )
    if ok and "msg=OK" in stdout:
        print("  SiteGround cache purged (site-tools-client)")
        return True

    print("  Cache purge requires manual action: go to SiteGround Site Tools → Speed → Caching → Flush Cache")
    return "manual"


def deploy_all():
    """Deploy everything and purge cache."""
    print("XC Ski Labs — Full Deploy")
    print("=" * 40)

    steps = [
        ("Technique Loops", sync_media),
        ("Icons", sync_icons),
        ("Homepage", sync_homepage),
        ("Search UI", sync_search),
        ("Race Pages", sync_pages),
        ("Training Plans", sync_training),
        ("Coaching", sync_coaching),
        ("Consulting", sync_consulting),
        ("Questionnaire", sync_questionnaire),
        ("Goals", sync_goals),
        ("Exit Interview", sync_exit_interview),
        ("About", sync_about),
        ("Weekly", sync_weekly),
        ("Privacy", sync_privacy),
        ("Terms", sync_terms),
        ("Methodology", sync_methodology),
        ("Guide", sync_guide),
        ("Course", sync_course),
        ("Thanks", sync_thanks),
        ("404 + .htaccess", sync_errors),
        ("Sitemap", sync_sitemap),
        ("Feeds", sync_feeds),
        ("LLMs + IndexNow Key", sync_llms),
        ("Markdown Mirrors", sync_markdown),
        ("Cache Purge", purge_cache),
    ]

    results = []
    for name, fn in steps:
        print(f"\n[{name}]")
        ok = fn()
        results.append((name, ok))
        if name == "Technique Loops" and not ok:
            print("  Stopping the deploy: no page is uploaded while the loops it shows are missing.")
            break
        if name == "Icons" and not ok:
            print("  Stopping the deploy: no page is uploaded while its favicon and logo are missing.")
            break

    print("\n" + "=" * 40)
    print("Deploy Summary:")
    for name, ok in results:
        status = "MANUAL — flush in Site Tools" if ok == "manual" else ("OK" if ok else "FAILED")
        print(f"  {name}: {status}")

    # Treat "manual" (cache purge failed over SSH) honestly as non-success.
    return all(bool(ok) and ok != "manual" for _, ok in results)


# ── CLI ───────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deploy XC Ski Labs race pages to SiteGround"
    )
    parser.add_argument(
        "--sync-pages", action="store_true",
        help="Upload race pages to /race/ via tar+ssh"
    )
    parser.add_argument(
        "--pages-dir", default=None,
        help="Path to pages directory (default: output/)"
    )
    parser.add_argument(
        "--sync-homepage", action="store_true",
        help="Upload homepage to site root via SCP"
    )
    parser.add_argument(
        "--homepage-file", default=None,
        help="Path to homepage HTML (default: output/index.html)"
    )
    parser.add_argument(
        "--sync-search", action="store_true",
        help="Upload search UI + index to /search/ via SCP"
    )
    parser.add_argument(
        "--sync-index", action="store_true",
        help="Upload race-index.json, then the search page that names its hash, to /search/"
    )
    parser.add_argument(
        "--sync-sitemap", action="store_true",
        help="Upload sitemap.xml to site root"
    )
    parser.add_argument(
        "--sync-training", action="store_true",
        help="Upload training plans page to /training-plans/"
    )
    parser.add_argument(
        "--sync-coaching", action="store_true",
        help="Upload coaching landing page (/coaching/) and intake form (/coaching/apply/)"
    )
    parser.add_argument(
        "--sync-consulting", action="store_true",
        help="Upload consulting landing page (/consulting/), intake form "
             "(/consulting/intake/), and confirmation page (/consulting/confirmed/)"
    )
    parser.add_argument(
        "--sync-media", action="store_true",
        help="Upload the technique loops (web/media/loops/) to /media/loops/"
    )
    parser.add_argument(
        "--sync-guide", action="store_true",
        help="Upload the guide (pillar + chapters) to /guide/"
    )
    parser.add_argument(
        "--sync-course", action="store_true",
        help="Upload the course sales page and hero media to /course/"
    )
    parser.add_argument(
        "--sync-questionnaire", action="store_true",
        help="Upload plan questionnaire to /questionnaire/"
    )
    parser.add_argument(
        "--sync-goals", action="store_true",
        help="Upload the season-goal lead page to /goals/"
    )
    parser.add_argument(
        "--sync-exit-interview", action="store_true",
        help="Upload the athlete exit interview to /coaching/exit/"
    )
    parser.add_argument(
        "--sync-about", action="store_true",
        help="Upload about page to /about/"
    )
    parser.add_argument(
        "--sync-weekly", action="store_true",
        help="Upload the XC Ski Labs Weekly sign-up page to /weekly/"
    )
    parser.add_argument(
        "--sync-privacy", action="store_true",
        help="Upload privacy policy to /privacy/"
    )
    parser.add_argument(
        "--sync-terms", action="store_true",
        help="Upload terms of service to /terms/"
    )
    parser.add_argument(
        "--sync-methodology", action="store_true",
        help="Upload scoring methodology to /methodology/"
    )
    parser.add_argument(
        "--sync-thanks", action="store_true",
        help="Upload payment success page to /thanks/"
    )
    parser.add_argument(
        "--sync-icons", action="store_true",
        help="Upload /favicon.ico, /favicon-32.png and /apple-touch-icon.png"
    )
    parser.add_argument(
        "--sync-errors", action="store_true",
        help="Upload /404.html and /.htaccess (www -> apex 301, ErrorDocument 404)"
    )
    parser.add_argument(
        "--sync-feeds", action="store_true",
        help="Upload race-dates.json, robots.txt, and feed/races.xml (llms.txt goes with --sync-llms)"
    )
    parser.add_argument(
        "--sync-llms", action="store_true",
        help="Regenerate then upload llms.txt, llms-full.txt, and the IndexNow key file to site root"
    )
    parser.add_argument(
        "--sync-markdown", action="store_true",
        help="Upload markdown race profiles to /race/{slug}.md via tar+ssh"
    )
    parser.add_argument(
        "--markdown-dir", default=None,
        help="Path to markdown profiles directory (default: web/markdown)"
    )
    parser.add_argument(
        "--ping-indexnow", action="store_true",
        help="After a successful --sync-markdown, POST the synced .md URLs to IndexNow "
             "(never fails the deploy — a ping failure only prints a warning)"
    )
    parser.add_argument(
        "--purge-cache", action="store_true",
        help="Purge all SiteGround caches"
    )
    parser.add_argument(
        "--deploy-all", action="store_true",
        help="Deploy everything (pages, search, training, coaching) + purge cache"
    )
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.deploy_all:
        return 0 if deploy_all() else 1

    ran = False
    all_ok = True
    if args.sync_pages:
        all_ok = bool(sync_pages(args.pages_dir)) and all_ok
        ran = True
    if args.sync_homepage:
        all_ok = bool(sync_homepage(args.homepage_file)) and all_ok
        ran = True
    if args.sync_search:
        all_ok = bool(sync_search()) and all_ok
        ran = True
    if args.sync_index:
        all_ok = bool(sync_index()) and all_ok
        ran = True
    if args.sync_sitemap:
        all_ok = bool(sync_sitemap()) and all_ok
        ran = True
    if args.sync_training:
        all_ok = bool(sync_training()) and all_ok
        ran = True
    if args.sync_coaching:
        all_ok = bool(sync_coaching()) and all_ok
        ran = True
    if args.sync_consulting:
        all_ok = bool(sync_consulting()) and all_ok
        ran = True
    if args.sync_media:
        all_ok = bool(sync_media()) and all_ok
        ran = True
    if args.sync_guide:
        all_ok = bool(sync_guide()) and all_ok
        ran = True
    if args.sync_course:
        all_ok = bool(sync_course()) and all_ok
        ran = True
    if args.sync_questionnaire:
        all_ok = bool(sync_questionnaire()) and all_ok
        ran = True
    if args.sync_goals:
        all_ok = bool(sync_goals()) and all_ok
        ran = True
    if args.sync_exit_interview:
        all_ok = bool(sync_exit_interview()) and all_ok
        ran = True
    if args.sync_about:
        all_ok = bool(sync_about()) and all_ok
        ran = True
    if args.sync_weekly:
        all_ok = bool(sync_weekly()) and all_ok
        ran = True
    if args.sync_privacy:
        all_ok = bool(sync_privacy()) and all_ok
        ran = True
    if args.sync_terms:
        all_ok = bool(sync_terms()) and all_ok
        ran = True
    if args.sync_methodology:
        all_ok = bool(sync_methodology()) and all_ok
        ran = True
    if args.sync_thanks:
        all_ok = bool(sync_thanks()) and all_ok
        ran = True
    if args.sync_icons:
        all_ok = bool(sync_icons()) and all_ok
        ran = True
    if args.sync_errors:
        all_ok = bool(sync_errors()) and all_ok
        ran = True
    if args.sync_feeds:
        all_ok = bool(sync_feeds()) and all_ok
        ran = True
    synced_markdown_urls = None
    if args.sync_llms:
        all_ok = bool(sync_llms()) and all_ok
        ran = True
    if args.sync_markdown:
        synced_markdown_urls = sync_markdown(args.markdown_dir)
        all_ok = bool(synced_markdown_urls) and all_ok
        ran = True
    if args.ping_indexnow:
        ping_indexnow(synced_markdown_urls)
        ran = True
    if args.purge_cache:
        purge_res = purge_cache()
        all_ok = (purge_res is True) and all_ok
        ran = True

    if not ran:
        parser.error(
            "Provide a sync flag (--sync-pages, --sync-homepage, etc.) or --deploy-all"
        )

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
