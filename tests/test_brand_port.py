"""The live site runs the Sledge Stores book (docs/brand/sledge-stores).

tokens/tokens.css is built from the book's tokens.json and bundle.css by
scripts/build_brand_tokens.py; every page generator embeds it, and every page
loads the book's three families and the approved small mark as its favicon.
"""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_brand_tokens  # noqa: E402
from brand_head import BRAND_FONT_URL  # noqa: E402

BOOK = ROOT / "docs" / "brand" / "sledge-stores"
OUTPUT = ROOT / "output"
RETIRED_FACES = ("Sometype", "Source+Serif", "Source Serif", "family=Inter")


def test_tokens_css_is_built_from_the_book():
    assert build_brand_tokens.main(["--check"]) == 0


def test_course_brand_layer_has_no_site_names():
    """The /learn/ course vendors tokens/course-brand.css; its own blocks use
    .gl-* classes, so no legacy name or site shim may ride along."""
    css = build_brand_tokens.build_course_css()
    assert ".gl-" not in css and "--gl-" not in css and "html body" not in css
    assert ".xc-crate" in css and ".xc-list" in css and "--splash:" in css
    assert build_brand_tokens.COURSE_OUT.read_text(encoding="utf-8") == css


def test_every_book_colour_is_a_variable():
    css = (ROOT / "tokens" / "tokens.css").read_text(encoding="utf-8")
    tokens = build_brand_tokens.load_tokens()
    for tok in tokens["color"]["tokens"]:
        name = tok["name"]
        assert f"--xc-light-{name}: {tok['value']['light'].lower()};" in css
        assert f"--xc-dark-{name}: {tok['value']['dark'].lower()};" in css
        assert f"--{name}: var(--xc-light-{name});" in css


def test_hex_literals_live_only_in_the_raw_theme_values():
    css = (ROOT / "tokens" / "tokens.css").read_text(encoding="utf-8")
    for line in css.splitlines():
        if re.search(r"#[0-9a-fA-F]{3,8}\b", line):
            assert re.match(r"\s*--xc-(light|dark)-[a-z0-9-]+: #[0-9a-f]{6,8};$", line), line


def test_retired_print_palette_is_gone():
    css = (ROOT / "tokens" / "tokens.css").read_text(encoding="utf-8")
    for retired in ("#f0e8d8", "#202822", "#a83d2d", "#efc65f", "#315f70", "#654a68"):
        assert retired not in css.lower()


def test_component_previews_link_the_tokens():
    previews = sorted((BOOK / "components").glob("*/preview.html"))
    assert previews
    for preview in previews:
        html = preview.read_text(encoding="utf-8")
        assert 'href="../../../../../tokens/tokens.css"' in html, preview
        assert (preview.parent / "../../../../../tokens/tokens.css").resolve().exists()


def test_site_marks_are_the_book_marks():
    assert (ROOT / "web" / "favicon.svg").read_bytes() == (BOOK / "logos" / "xc-mark-small.svg").read_bytes()
    assert (ROOT / "web" / "xc-logo.svg").read_bytes() == (BOOK / "logos" / "xc-mark-wool.svg").read_bytes()


def test_deploy_uploads_the_favicon():
    deploy = (ROOT / "scripts" / "deploy.py").read_text(encoding="utf-8")
    assert '"favicon.svg"' in deploy


def _generator_sources():
    files = sorted((ROOT / "scripts").glob("generate_*.py")) + sorted((ROOT / "wordpress").glob("generate_*.py"))
    files.append(ROOT / "web" / "nordic-lab-search.html")
    return files


@pytest.mark.parametrize("path", _generator_sources(), ids=lambda p: p.name)
def test_generators_load_only_the_book_faces(path):
    src = path.read_text(encoding="utf-8")
    for face in RETIRED_FACES:
        assert face not in src, f"{path.name} still loads {face}"
    for url in re.findall(r"https://fonts\.googleapis\.com/css2\?[^\"'\s]*", src):
        assert url == BRAND_FONT_URL, f"{path.name}: {url}"
    assert 'href="/xc-logo.svg">' not in src or 'rel="icon"' not in src.split('href="/xc-logo.svg">')[0][-80:]


def _built_pages():
    if not OUTPUT.exists():
        return []
    return [p for p in OUTPUT.rglob("index.html") if p.parent.parent == OUTPUT or p.parent == OUTPUT]


def test_built_pages_use_the_favicon_and_fonts():
    pages = _built_pages()
    if not pages:
        pytest.skip("output/ not generated")
    for page in pages:
        html = page.read_text(encoding="utf-8")
        if "<head" not in html:
            continue
        rel = page.relative_to(OUTPUT)
        assert 'href="/favicon.svg"' in html, f"{rel}: no favicon"
        if "fonts.googleapis.com" in html:
            assert BRAND_FONT_URL.replace("&", "&amp;") in html or BRAND_FONT_URL in html, f"{rel}: other font URL"
        for face in RETIRED_FACES:
            assert face not in html, f"{rel}: loads {face}"


def test_component_rules_survive_the_import_strip():
    css = build_brand_tokens.build_css()
    section = css.split("/* Components: docs/brand/sledge-stores/components/bundle.css */", 1)[1]
    assert "@import" not in section
    assert "family=" not in section, "a fragment of the font URL leaked into the CSS"
    body = re.sub(r"/\*.*?\*/", "", section, flags=re.S).lstrip()
    assert body.startswith(".xc-page {"), body[:80]


def test_race_names_with_diacritics_use_libre_franklin():
    import generate_race_pages
    import generate_prep_kit
    assert "gl-name--diacritic" in generate_race_pages._hero_name_class("Jizerská 50")
    assert "gl-name--diacritic" not in generate_race_pages._hero_name_class("Vasaloppet")
    assert "gl-name--diacritic" in generate_prep_kit._diacritic_attr("Öppet Spår")
    assert generate_prep_kit._diacritic_attr("Vasaloppet") == ""


def test_marks_go_up_with_the_icons_before_any_page():
    deploy = (ROOT / "scripts" / "deploy.py").read_text(encoding="utf-8")
    icons = re.search(r"ICON_FILES = \(([^)]*)\)", deploy).group(1)
    assert '"favicon.svg"' in icons and '"xc-logo.svg"' in icons
    assert deploy.index('("Icons", sync_icons)') < deploy.index('("Homepage", sync_homepage)')
    assert 'if name == "Icons" and not ok:' in deploy


def test_focus_ring_and_button_underline_outrank_the_template_resets():
    css = build_brand_tokens.build_css()
    assert "html body :focus-visible { outline: var(--stroke-button) solid var(--focus) !important;" in css
    assert "html body :is(.gl-rung-btn.apply" in css
    assert ":where(.gl-rung-btn.apply" not in css


def test_no_body_hover_turns_klister():
    """klister maps to wool now; a hover on a wool or oat ground must not use it.
    Hovers inside the navy straps (nav) may, since there it is the strap text."""
    for rel in ("wordpress/generate_about.py", "wordpress/generate_training_plans.py",
                "wordpress/generate_course.py", "scripts/generate_race_pages.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        for m in re.finditer(r"([^{}]*:hover[^{]*)\{+([^}]*)\}", src):
            if "nav" in m.group(1):
                continue
            assert "klister" not in m.group(2), f"{rel}: {m.group(1).strip()[-60:]}"


def test_post_payment_pages_load_the_book_faces():
    src = (ROOT / "wordpress" / "generate_success.py").read_text(encoding="utf-8")
    assert "{BRAND_FONT_LINKS}" in src


def test_hyphenated_race_names_never_draw_a_second_hyphen():
    import generate_race_pages
    out = generate_race_pages._display_caps("3 Zinnen Ski-Marathon")
    assert "&#8209;&shy;" not in out
    assert "Ski&#8209;<wbr>Marathon" in out
    assert "Birkebeiner&shy;rennet" in generate_race_pages._display_caps("Birkebeinerrennet")


@pytest.mark.parametrize("name,expected", [
    ("Kungsledenrännet", "Kungsleden&shy;rännet"),
    ("Fossavatnsgangan", "Fossavatns&shy;gangan"),
    ("Pragelato-Sestriere", "Pragelato&#8209;<wbr>Sestriere"),
    ("A & B-Marathon", "A &amp; B&#8209;Marathon"),
])
def test_long_race_names_get_one_break_point(name, expected):
    import generate_race_pages
    assert generate_race_pages._display_caps(name) == expected


def test_powered_by_endurelabs_link_follows_every_logo():
    """Every nav's logo link is followed by a real, crawlable "Powered by
    Endurelabs" link to the Endure Labs home page (Matti, 2026-12-19)."""
    css = build_brand_tokens.build_css()
    assert ".gl-powered-by {" in css
    assert "::after" not in css.split(".gl-powered-by {")[0].rsplit("Lockup in the old nav markup", 1)[-1]
    for path in _generator_sources():
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r'<a\b[^>]*gl-nav-logo[^>]*>', text):
            end = text.index("</a>", m.end()) + 4
            assert text[end:].startswith(
                '<a href="https://endurelabs.app/" class="gl-powered-by">Powered by Endurelabs</a>'
            ), path.name
