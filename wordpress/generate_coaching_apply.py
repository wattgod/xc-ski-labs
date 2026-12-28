#!/usr/bin/env python3
"""
XC Ski Labs — Coaching Intake Form Generator

Generates a multi-section questionnaire for athletes applying for
1-on-1 XC ski coaching. Self-contained HTML with localStorage
save/resume, progress tracking, and conditional field visibility.

Usage:
    python wordpress/generate_coaching_apply.py
    python wordpress/generate_coaching_apply.py --output-dir output
"""

import html
import json
import os
import sys
from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
TOKENS_CSS = PROJECT_ROOT / "tokens" / "tokens.css"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.generate_race_pages import build_nav_header as build_canonical_nav_header
from scripts.consent import get_consent_banner_html, get_ga4_head  # noqa: E402

XL_GA4_HEAD = get_ga4_head()
XL_CONSENT_BANNER = get_consent_banner_html()
from scripts.endure_offer import get_endure_offer_html

TOTAL_SECTIONS = 12
# Applications go to the shared coaching-intake Cloudflare Worker
# (gravel-race-automation/workers/coaching-intake), the same endpoint Gravel God
# and Roadie Labs use. It reads the brand from the Origin header and opens a
# FIT_REVIEW case on the plan pipeline. Replaced FormSubmit.co on 2026-12-09
# (endure-brand-sites #27 is the live copy of this page).
COACHING_INTAKE_URL = "https://coaching-intake.gravelgodcoaching.workers.dev"


# ── Helpers ────────────────────────────────────────────────────

def esc(text) -> str:
    """HTML-escape a string. Safe for None/empty."""
    if text is None or text == "":
        return ""
    return html.escape(str(text))


def load_tokens_css() -> str:
    """Read shared Wax Bench tokens for static embedding."""
    return TOKENS_CSS.read_text(encoding="utf-8").strip()


# ── CSS ────────────────────────────────────────────────────────

def build_css() -> str:
    """Build the complete CSS for the coaching intake form."""
    return load_tokens_css() + """

*, *::before, *::after {
  box-sizing: border-box;
  border-radius: 0 !important;
  box-shadow: none !important;
}

body {
  margin: 0;
  padding: 0;
  background: var(--gl-paper);
  color: var(--gl-carbon);
  font-family: var(--gl-font-editorial);
  line-height: 1.6;
  -webkit-font-smoothing: antialiased;
}

/* ── Nav ──────────────────────────────────────── */

.gl-nav {
  background: var(--gl-carbon);
  border-bottom: 3px solid var(--gl-swix-red);
  padding: 14px 24px;
  display: flex;
  align-items: center;
  gap: 24px;
  flex-wrap: wrap;
}

.gl-nav-brand {
  font-family: var(--gl-font-data);
  font-size: 0.85rem;
  font-weight: 700;
  color: var(--gl-white);
  text-decoration: none;
  text-transform: uppercase;
  letter-spacing: 2px;
}

.gl-nav-links {
  display: flex;
  gap: 20px;
  margin-left: auto;
}

.gl-nav-links a {
  font-family: var(--gl-font-data);
  font-size: 0.75rem;
  color: var(--gl-muted);
  text-decoration: none;
  text-transform: uppercase;
  letter-spacing: 1px;
  transition: color 0.15s;
}

.gl-nav-links a:hover {
  color: var(--gl-white);
}

.gl-nav-links a.active {
  color: var(--gl-white);
  border-bottom: 2px solid var(--gl-swix-red);
  padding-bottom: 2px;
}

/* ── Page Layout ─────────────────────────────── */

.gl-page {
  max-width: 760px;
  margin: 0 auto;
  padding: 0 20px 80px;
}

/* ── Page Header ─────────────────────────────── */

.gl-page-header {
  padding: 48px 0 32px;
  border-bottom: 2px solid var(--gl-hairline);
  margin-bottom: 32px;
}

.gl-page-header h1 {
  font-family: var(--gl-font-editorial);
  font-size: 2rem;
  font-weight: 700;
  margin: 0 0 12px;
  line-height: 1.2;
}

.gl-page-header p {
  font-size: 1.05rem;
  color: var(--gl-muted);
  margin: 0;
  max-width: 600px;
  line-height: 1.6;
}

/* ── Progress Bar ────────────────────────────── */

.gl-progress-wrap {
  position: sticky;
  top: 0;
  z-index: 100;
  background: var(--gl-white);
  border-bottom: 2px solid var(--gl-hairline);
  padding: 12px 20px;
}

.gl-progress-inner {
  max-width: 760px;
  margin: 0 auto;
  display: flex;
  align-items: center;
  gap: 12px;
}

.gl-progress-label {
  font-family: var(--gl-font-data);
  font-size: 0.7rem;
  text-transform: uppercase;
  letter-spacing: 1px;
  color: var(--gl-muted);
  white-space: nowrap;
  min-width: 90px;
}

.gl-progress-track {
  flex: 1;
  height: 8px;
  background: var(--gl-hairline);
  border: 1px solid var(--gl-muted);
  overflow: hidden;
}

.gl-progress-fill {
  height: 100%;
  width: 0%;
  background: var(--gl-swix-red);
  transition: width 0.3s ease;
}

.gl-progress-pct {
  font-family: var(--gl-font-data);
  font-size: 0.7rem;
  color: var(--gl-muted);
  min-width: 32px;
  text-align: right;
}

/* ── Form Sections ───────────────────────────── */

.gl-section {
  margin-bottom: 40px;
  border: 2px solid var(--gl-carbon);
  background: white;
}

.gl-section-header {
  background: var(--gl-carbon);
  color: var(--gl-white);
  padding: 14px 20px;
  display: flex;
  align-items: center;
  gap: 12px;
}

.gl-section-num {
  font-family: var(--gl-font-data);
  font-size: 0.7rem;
  font-weight: 700;
  background: var(--gl-swix-red);
  color: white;
  padding: 3px 8px;
  text-transform: uppercase;
  letter-spacing: 1px;
}

.gl-section-title {
  font-family: var(--gl-font-editorial);
  font-size: 1.1rem;
  font-weight: 600;
}

.gl-section-body {
  padding: 24px 20px;
}

/* ── Form Fields ─────────────────────────────── */

.gl-field {
  margin-bottom: 20px;
}

.gl-field:last-child {
  margin-bottom: 0;
}

.gl-field label {
  display: block;
  font-family: var(--gl-font-data);
  font-size: 0.8rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  margin-bottom: 6px;
  color: var(--gl-carbon);
}

.gl-field label .req {
  color: var(--gl-swix-red);
  font-weight: 700;
}

.gl-field input[type="text"],
.gl-field input[type="email"],
.gl-field input[type="number"],
.gl-field input[type="date"],
.gl-field select,
.gl-field textarea {
  font-family: var(--gl-font-data);
  font-size: 0.85rem;
  border: 2px solid var(--gl-carbon);
  padding: 10px 12px;
  width: 100%;
  background: white;
  color: var(--gl-carbon);
  transition: outline 0.1s;
}

.gl-field input:focus,
.gl-field select:focus,
.gl-field textarea:focus {
  outline: 3px solid var(--gl-swix-red);
  outline-offset: -1px;
}

.gl-field textarea {
  min-height: 100px;
  resize: vertical;
}

.gl-field .gl-hint {
  font-family: var(--gl-font-data);
  font-size: 0.7rem;
  color: var(--gl-muted);
  margin-top: 4px;
}

.gl-field-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

.gl-field-row-3 {
  display: grid;
  grid-template-columns: 1fr 1fr 1fr;
  gap: 16px;
}

/* ── Radio & Checkbox Groups ─────────────────── */

.gl-radio-group,
.gl-checkbox-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 4px;
}

.gl-radio-group label,
.gl-checkbox-group label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-family: var(--gl-font-data);
  font-size: 0.8rem;
  font-weight: 400;
  text-transform: none;
  letter-spacing: 0;
  cursor: pointer;
  padding: 8px 12px;
  border: 1px solid var(--gl-hairline);
  transition: background 0.1s, border-color 0.1s;
}

.gl-radio-group label:hover,
.gl-checkbox-group label:hover {
  background: var(--gl-white);
  border-color: var(--gl-swix-red);
}

.gl-radio-group input[type="radio"],
.gl-checkbox-group input[type="checkbox"] {
  width: 16px;
  height: 16px;
  accent-color: var(--gl-swix-red);
  flex-shrink: 0;
}

/* Horizontal checkbox layout for compact lists */
.gl-checkbox-group.gl-checkbox-horizontal {
  flex-direction: row;
  flex-wrap: wrap;
  gap: 8px;
}

.gl-checkbox-group.gl-checkbox-horizontal label {
  flex: 0 0 auto;
}

/* ── Scale Rating ────────────────────────────── */

.gl-scale-group {
  display: flex;
  gap: 0;
  margin-top: 4px;
}

.gl-scale-group label {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 10px 4px;
  border: 1px solid var(--gl-hairline);
  border-right: none;
  font-family: var(--gl-font-data);
  font-size: 0.75rem;
  font-weight: 400;
  text-transform: none;
  letter-spacing: 0;
  cursor: pointer;
  text-align: center;
  transition: background 0.1s;
}

.gl-scale-group label:last-child {
  border-right: 1px solid var(--gl-hairline);
}

.gl-scale-group label:hover {
  background: var(--gl-white);
}

.gl-scale-group input[type="radio"] {
  accent-color: var(--gl-swix-red);
}

.gl-scale-labels {
  display: flex;
  justify-content: space-between;
  font-family: var(--gl-font-data);
  font-size: 0.65rem;
  color: var(--gl-muted);
  margin-top: 4px;
}

/* ── Conditional Fields ──────────────────────── */

.gl-conditional {
  display: none;
  margin-top: 12px;
  padding-left: 16px;
  border-left: 3px solid var(--gl-swix-red);
}

.gl-conditional.visible {
  display: block;
}

/* ── Submit ───────────────────────────────────── */

.gl-submit-wrap {
  margin-top: 40px;
  padding: 32px 0;
  border-top: 2px solid var(--gl-hairline);
  text-align: center;
}

.gl-submit-btn {
  font-family: var(--gl-font-data);
  font-size: 0.9rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 2px;
  background: var(--gl-swix-red);
  color: white;
  border: 3px solid var(--gl-carbon);
  padding: 16px 48px;
  cursor: pointer;
  transition: background 0.15s;
}

.gl-submit-btn:hover {
  background: var(--gl-red-deep);
}

.gl-submit-note {
  font-family: var(--gl-font-data);
  font-size: 0.7rem;
  color: var(--gl-muted);
  margin-top: 12px;
}

/* ── Save Indicator ──────────────────────────── */

.gl-save-indicator {
  position: fixed;
  bottom: 20px;
  right: 20px;
  font-family: var(--gl-font-data);
  font-size: 0.7rem;
  background: var(--gl-carbon);
  color: var(--gl-white);
  padding: 8px 14px;
  opacity: 0;
  transition: opacity 0.3s;
  pointer-events: none;
  z-index: 200;
}

.gl-save-indicator.show {
  opacity: 1;
}

/* ── Footer ──────────────────────────────────── */

.gl-footer {
  --gl-muted: var(--gl-caption-on-dark);
  background: var(--gl-carbon);
  color: var(--gl-muted);
  padding: 32px 24px;
  margin-top: 60px;
  border-top: 3px solid var(--gl-swix-red);
  text-align: center;
}

.gl-footer-brand {
  font-family: var(--gl-font-data);
  font-size: 0.75rem;
  font-weight: 700;
  color: var(--gl-white);
  text-transform: uppercase;
  letter-spacing: 2px;
}

.gl-footer-links {
  margin-top: 12px;
  display: flex;
  justify-content: center;
  gap: 20px;
}

.gl-footer-links a {
  font-family: var(--gl-font-data);
  font-size: 0.7rem;
  color: var(--gl-muted);
  text-decoration: none;
  text-transform: uppercase;
  letter-spacing: 1px;
}

.gl-footer-links a:hover {
  color: var(--gl-white);
}

.gl-footer-copy {
  font-family: var(--gl-font-data);
  font-size: 0.65rem;
  color: var(--gl-muted);
  margin-top: 16px;
}

/* ── Focus Visible (a11y) ────────────────────── */

a:focus-visible, button:focus-visible, input:focus-visible, select:focus-visible, textarea:focus-visible {
  outline: 3px solid var(--gl-swix-red);
  outline-offset: 2px;
}

/* ── Toast ───────────────────────────────────── */

.gl-toast {
  position: fixed;
  bottom: 60px;
  right: 20px;
  font-family: var(--gl-font-data);
  font-size: 0.75rem;
  background: var(--gl-swix-red);
  color: var(--gl-white);
  padding: 10px 16px;
  z-index: 300;
  opacity: 0;
  transition: opacity 0.3s;
  pointer-events: none;
}

.gl-toast.show {
  opacity: 1;
}

/* ── Success Message ─────────────────────────── */

.gl-success-message {
  text-align: center;
  padding: 60px 20px;
}

.gl-success-message h2 {
  font-family: var(--gl-font-editorial);
  font-size: 1.8rem;
  margin: 0 0 16px;
}

.gl-success-message p {
  font-size: 1.05rem;
  color: var(--gl-muted);
  max-width: 500px;
  margin: 0 auto 24px;
  line-height: 1.6;
}

.gl-success-message a {
  font-family: var(--gl-font-data);
  font-size: 0.85rem;
  color: var(--gl-swix-red);
  text-decoration: none;
  text-transform: uppercase;
  letter-spacing: 1px;
  border-bottom: 2px solid var(--gl-swix-red);
  padding-bottom: 2px;
}

/* ── Cookie Consent ──────────────────────────── */


/* ── Privacy Notice ──────────────────────────── */

.gl-privacy-notice {
  font-family: var(--gl-font-data);
  font-size: 0.7rem;
  color: var(--gl-muted);
  margin-bottom: 16px;
  line-height: 1.5;
}

.gl-privacy-notice a {
  color: var(--gl-swix-red);
  text-decoration: none;
  border-bottom: 1px solid var(--gl-swix-red);
}

/* ── Responsive ──────────────────────────────── */

@media (max-width: 640px) {
  .gl-page-header h1 { font-size: 1.5rem; }
  .gl-field-row, .gl-field-row-3 { grid-template-columns: 1fr; }
  .gl-scale-group label { font-size: 0.65rem; padding: 8px 2px; }
  .gl-nav { padding: 12px 16px; gap: 12px; }
  .gl-nav-links { gap: 12px; }
  .gl-section-body { padding: 20px 16px; }
  .gl-submit-btn { width: 100%; padding: 16px 24px; }
  .gl-checkbox-group.gl-checkbox-horizontal { flex-direction: column; }
}

@media (max-width: 400px) {
  .gl-page { padding: 0 12px 60px; }
  .gl-page-header { padding: 32px 0 24px; }
  .gl-page-header h1 { font-size: 1.3rem; }
  .gl-section-header { padding: 12px 14px; flex-wrap: wrap; }
  .gl-section-body { padding: 16px 14px; }
  .gl-nav-links { gap: 8px; }
  .gl-nav-links a { font-size: 0.65rem; }
  .gl-scale-group { flex-wrap: wrap; }
  .gl-scale-group label { flex: 0 0 calc(20% - 0px); border-right: 1px solid var(--gl-hairline); }
}

/* Shared site navigation */
.gl-nav {
  display: block;
  position: sticky;
  top: 0;
  z-index: 1000;
  padding: 0 20px;
}
.gl-nav-inner {
  max-width: var(--gl-measure);
  min-height: 52px;
  margin: 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.gl-nav-logo {
  color: var(--gl-white);
  font-family: var(--gl-font-data);
  font-size: 0.85rem;
  font-weight: 700;
  letter-spacing: 0.1em;
  text-decoration: none;
}
.gl-nav-logo em { color: var(--gl-swix-red); }
.gl-nav-links {
  display: flex;
  align-items: center;
  gap: 0;
  list-style: none;
  margin: 0;
  padding: 0;
}
.gl-nav-item { position: relative; }
.gl-nav-item > a {
  display: block;
  padding: 16px 14px;
  color: var(--gl-muted);
  font-family: var(--gl-font-data);
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-decoration: none;
  text-transform: uppercase;
}
.gl-nav-item > a:hover, .gl-nav-item > a.active { color: var(--gl-white); }
.gl-nav-dropdown {
  display: none;
  position: absolute;
  top: 100%;
  left: 0;
  min-width: 200px;
  padding: 8px 0;
  background: var(--gl-carbon);
  border: 2px solid var(--gl-swix-red);
}
.gl-nav-item:hover .gl-nav-dropdown { display: block; }
.gl-nav-dropdown a {
  display: block;
  padding: 10px 16px;
  color: var(--gl-muted);
  font-family: var(--gl-font-data);
  font-size: 0.65rem;
  font-weight: 700;
  letter-spacing: 0.05em;
  text-decoration: none;
  text-transform: uppercase;
}
.gl-nav-dropdown a:hover { background: var(--gl-swix-red); color: var(--gl-white); }
.gl-nav-hamburger {
  display: none;
  min-width: 44px;
  min-height: 44px;
  padding: 8px;
  background: transparent;
  border: 0;
  color: var(--gl-white);
  cursor: pointer;
  font-size: 1.5rem;
}
@media (max-width: 640px) {
  .gl-nav { padding: 0 16px; }
  .gl-nav-hamburger { display: block; }
  .gl-nav-links {
    display: none;
    position: absolute;
    top: 52px;
    left: 0;
    right: 0;
    flex-direction: column;
    align-items: stretch;
    gap: 0;
    padding: 16px 20px;
    background: var(--gl-carbon);
    border-bottom: 3px solid var(--gl-swix-red);
  }
  .gl-nav-links.open { display: flex; }
  .gl-nav-dropdown { display: block; position: static; border: 0; padding: 0 0 0 16px; }
  .gl-nav-item > a { padding: 12px 0; }
}
"""


# ── Section Builders ───────────────────────────────────────────

def build_section(num: int, title: str, fields_html: str) -> str:
    """Wrap fields in a numbered section container."""
    return f"""
<div class="gl-section" data-section="{num}">
  <div class="gl-section-header">
    <span class="gl-section-num">{num:02d}</span>
    <span class="gl-section-title">{esc(title)}</span>
  </div>
  <div class="gl-section-body">
    {fields_html}
  </div>
</div>"""


def _text_field(name: str, label: str, required: bool = False,
                field_type: str = "text", hint: str = "",
                placeholder: str = "", extra_attrs: str = "") -> str:
    """Generate a text/email/number/date input field."""
    req_mark = ' <span class="req">*</span>' if required else ""
    req_attr = " required" if required else ""
    ph = f' placeholder="{esc(placeholder)}"' if placeholder else ""
    extra = f" {extra_attrs}" if extra_attrs else ""
    hint_html = f'\n    <div class="gl-hint">{esc(hint)}</div>' if hint else ""
    return f"""
    <div class="gl-field">
      <label for="{esc(name)}">{label}{req_mark}</label>
      <input type="{field_type}" id="{esc(name)}" name="{esc(name)}"{ph}{req_attr}{extra}>
      {hint_html}
    </div>"""


def _textarea_field(name: str, label: str, required: bool = False,
                    hint: str = "", placeholder: str = "",
                    rows: int = 4, maxlength: int = 2000) -> str:
    """Generate a textarea field."""
    req_mark = ' <span class="req">*</span>' if required else ""
    req_attr = " required" if required else ""
    ph = f' placeholder="{esc(placeholder)}"' if placeholder else ""
    hint_html = f'\n    <div class="gl-hint">{esc(hint)}</div>' if hint else ""
    return f"""
    <div class="gl-field">
      <label for="{esc(name)}">{label}{req_mark}</label>
      <textarea id="{esc(name)}" name="{esc(name)}" rows="{rows}" maxlength="{maxlength}"{ph}{req_attr}></textarea>
      {hint_html}
    </div>"""


def _select_field(name: str, label: str, options: list[tuple[str, str]],
                  required: bool = False, hint: str = "") -> str:
    """Generate a select dropdown. Options: list of (value, display) tuples."""
    req_mark = ' <span class="req">*</span>' if required else ""
    req_attr = " required" if required else ""
    opts = '<option value="">-- Select --</option>\n'
    for val, display in options:
        opts += f'      <option value="{esc(val)}">{esc(display)}</option>\n'
    hint_html = f'\n    <div class="gl-hint">{esc(hint)}</div>' if hint else ""
    return f"""
    <div class="gl-field">
      <label for="{esc(name)}">{label}{req_mark}</label>
      <select id="{esc(name)}" name="{esc(name)}"{req_attr}>
      {opts}
      </select>
      {hint_html}
    </div>"""


def _radio_group(name: str, label: str, options: list[tuple[str, str]],
                 required: bool = False, hint: str = "") -> str:
    """Generate a radio button group."""
    req_mark = ' <span class="req">*</span>' if required else ""
    radios = ""
    for val, display in options:
        req_attr = " required" if required else ""
        radios += f"""
        <label><input type="radio" name="{esc(name)}" value="{esc(val)}"{req_attr}> {esc(display)}</label>"""
    hint_html = f'\n    <div class="gl-hint">{esc(hint)}</div>' if hint else ""
    return f"""
    <div class="gl-field">
      <label>{label}{req_mark}</label>
      <div class="gl-radio-group">{radios}
      </div>
      {hint_html}
    </div>"""


def _checkbox_group(name: str, label: str, options: list[tuple[str, str]],
                    horizontal: bool = False, hint: str = "") -> str:
    """Generate a checkbox group."""
    h_class = " gl-checkbox-horizontal" if horizontal else ""
    checks = ""
    for val, display in options:
        checks += f"""
        <label><input type="checkbox" name="{esc(name)}" value="{esc(val)}"> {esc(display)}</label>"""
    hint_html = f'\n    <div class="gl-hint">{esc(hint)}</div>' if hint else ""
    return f"""
    <div class="gl-field">
      <label>{label}</label>
      <div class="gl-checkbox-group{h_class}">{checks}
      </div>
      {hint_html}
    </div>"""


def _scale_field(name: str, label: str, low_label: str = "Beginner",
                 high_label: str = "Expert", hint: str = "") -> str:
    """Generate a 1-5 scale rating field."""
    radios = ""
    for i in range(1, 6):
        radios += f"""
        <label><input type="radio" name="{esc(name)}" value="{i}"> {i}</label>"""
    hint_html = f'\n    <div class="gl-hint">{esc(hint)}</div>' if hint else ""
    return f"""
    <div class="gl-field">
      <label>{label}</label>
      <div class="gl-scale-group">{radios}
      </div>
      <div class="gl-scale-labels">
        <span>{esc(low_label)}</span>
        <span>{esc(high_label)}</span>
      </div>
      {hint_html}
    </div>"""


# ── Individual Sections ────────────────────────────────────────

def build_section_basic_info() -> str:
    """Section 1: Basic Info."""
    fields = f"""
    <div class="gl-field-row">
      {_text_field("name", "Full Name", required=True, placeholder="First Last")}
      {_text_field("email", "Email Address", required=True, field_type="email", placeholder="you@example.com")}
    </div>
    <div class="gl-field-row-3">
      {_text_field("age", "Age", field_type="number", placeholder="e.g. 35", extra_attrs='min="16" max="100"')}
      {_select_field("sex", "Sex", [("M", "Male"), ("F", "Female"), ("Other", "Other / Prefer not to say")])}
      {_text_field("weight", "Weight (kg)", field_type="number", placeholder="e.g. 72", hint="Used for power-to-weight calculations", extra_attrs='min="30" max="200"')}
    </div>
    {_text_field("height", "Height (cm)", field_type="number", placeholder="e.g. 178", hint="Helps with equipment and pole-length recommendations", extra_attrs='min="100" max="230"')}
"""
    return build_section(1, "Basic Info", fields)


def build_section_goals() -> str:
    """Section 2: Goals."""
    fields = f"""
    {_radio_group("primary_goal", "Primary Goal", [
        ("specific_race", "Prepare for a specific race"),
        ("general_fitness", "Improve general XC ski fitness"),
        ("technique", "Technique improvement"),
        ("return_from_injury", "Return from injury"),
    ], required=True)}

    <div class="gl-conditional" id="cond-race-name">
      {_text_field("target_race", "Target Race Name", placeholder="e.g. Vasaloppet, Birkebeinerrennet", hint="The race you are training for")}
    </div>

    {_text_field("target_date", "Target Date or Race Date", field_type="date", hint="When do you need to be in peak form?")}

    {_textarea_field("goal_details", "Describe Your Goal",
                     placeholder="What does success look like for you this season? Time target, finish goal, technique milestone, or something else entirely.",
                     rows=3)}
"""
    return build_section(2, "Goals", fields)


def build_section_experience() -> str:
    """Section 3: Experience."""
    fields = f"""
    {_text_field("years_skiing", "Years of XC Skiing", field_type="number", placeholder="e.g. 5", extra_attrs='min="0" max="60"')}

    {_radio_group("discipline_pref", "Discipline Preference", [
        ("classic", "Classic"),
        ("skate", "Skate / Freestyle"),
        ("both", "Both"),
    ])}

    {_radio_group("racing_experience", "Racing Experience", [
        ("none", "None — I ski recreationally"),
        ("citizen", "Citizen racer — I enter events but don't train specifically for them"),
        ("competitive", "Competitive — I train with race goals and track results"),
        ("elite", "Elite / Former elite — national or international level"),
    ])}

    {_text_field("longest_race", "Longest Race Completed",
                 placeholder="e.g. Vasaloppet 90km, Birkebeinerrennet 54km",
                 hint="Distance and name, if applicable")}
"""
    return build_section(3, "Experience", fields)


def build_section_fitness() -> str:
    """Section 4: Current Fitness."""
    fields = f"""
    <div class="gl-field-row">
      {_text_field("weekly_hours", "Weekly Training Hours", field_type="number",
                   placeholder="e.g. 8", hint="Average hours per week, all sports", extra_attrs='min="1" max="40"')}
      {_text_field("weekly_km", "Weekly Skiing Distance (km)", field_type="number",
                   placeholder="e.g. 60", hint="During snow season, approximate", extra_attrs='min="0" max="500"')}
    </div>

    <div class="gl-field-row">
      {_text_field("vo2max", "VO2max (if known)", field_type="number",
                   placeholder="e.g. 55", hint="From a lab test or wearable estimate", extra_attrs='min="20" max="90"')}
      {_text_field("ftp", "FTP / Threshold Power (W)", field_type="number",
                   placeholder="e.g. 220", hint="From roller-ski erg or cycling, if known", extra_attrs='min="50" max="500"')}
    </div>

    {_checkbox_group("other_sports", "Other Sports You Train Regularly", [
        ("running", "Running"),
        ("cycling", "Cycling"),
        ("swimming", "Swimming"),
        ("strength", "Strength / Gym"),
        ("rowing", "Rowing / Paddling"),
        ("mountaineering", "Mountaineering / Hiking"),
        ("other", "Other"),
    ], horizontal=True)}

    {_textarea_field("fitness_notes", "Anything Else About Your Current Fitness",
                     placeholder="Recent improvements, setbacks, how you feel day-to-day, etc.",
                     rows=3)}
"""
    return build_section(4, "Current Fitness", fields)


def build_section_technique() -> str:
    """Section 5: Technique."""
    fields = f"""
    {_scale_field("classic_technique", "Classic Technique Self-Assessment",
                  low_label="Beginner", high_label="Expert",
                  hint="1 = learning the basics, 5 = biomechanically efficient at race pace")}

    {_scale_field("skate_technique", "Skate Technique Self-Assessment",
                  low_label="Beginner", high_label="Expert",
                  hint="1 = can barely V2, 5 = smooth and powerful across all gears")}

    {_radio_group("double_pole_strength", "Double Pole Strength", [
        ("weak", "Weak — I fatigue quickly and avoid flat sections"),
        ("moderate", "Moderate — I can sustain it but it is not a strength"),
        ("strong", "Strong — double pole is one of my best techniques"),
    ])}

    {_checkbox_group("technique_improve", "Areas You Want to Improve", [
        ("v1", "V1 (skate uphill)"),
        ("v2", "V2 (skate primary)"),
        ("v2a", "V2 Alternate"),
        ("diagonal", "Diagonal Stride"),
        ("double_pole", "Double Pole"),
        ("kick_dp", "Kick Double Pole"),
        ("downhill", "Downhill Technique / Tucking"),
        ("transitions", "Technique Transitions"),
    ], horizontal=True)}
"""
    return build_section(5, "Technique", fields)


def build_section_equipment() -> str:
    """Section 6: Equipment."""
    fields = f"""
    {_checkbox_group("skis_owned", "Skis You Own", [
        ("classic_race", "Classic Race"),
        ("classic_training", "Classic Training"),
        ("skate_race", "Skate Race"),
        ("skate_training", "Skate Training"),
        ("roller_skis_classic", "Roller Skis (Classic)"),
        ("roller_skis_skate", "Roller Skis (Skate)"),
    ], horizontal=True)}

    <div class="gl-field-row">
      {_radio_group("hr_monitor", "Heart Rate Monitor", [
          ("yes", "Yes"),
          ("no", "No"),
      ])}
      {_radio_group("power_meter", "Power Meter (ski or erg)", [
          ("yes", "Yes"),
          ("no", "No"),
      ])}
    </div>

    {_text_field("gps_watch", "GPS Watch Brand / Model",
                 placeholder="e.g. Garmin Fenix 7, COROS PACE 3, Polar Vantage",
                 hint="We can tailor workout exports to your device")}
"""
    return build_section(6, "Equipment", fields)


def build_section_training_access() -> str:
    """Section 7: Training Access."""
    fields = f"""
    {_text_field("snow_months", "Snow Access (months per year)", field_type="number",
                 placeholder="e.g. 5", hint="How many months can you ski on natural or artificial snow?", extra_attrs='min="0" max="12"')}

    <div class="gl-field-row-3">
      {_radio_group("roller_ski_access", "Roller Ski Access", [
          ("yes", "Yes — safe roads or paths available"),
          ("no", "No — no safe roller skiing options"),
      ])}
      {_radio_group("gym_access", "Gym Access", [
          ("yes", "Yes"),
          ("no", "No"),
      ])}
      {_radio_group("ski_tunnel", "Ski Tunnel Access", [
          ("yes", "Yes"),
          ("no", "No"),
      ])}
    </div>

    {_radio_group("terrain", "Typical Training Terrain", [
        ("flat", "Flat — mostly level skiing"),
        ("hilly", "Hilly — moderate climbs and descents"),
        ("mountainous", "Mountainous — significant elevation changes"),
    ])}
"""
    return build_section(7, "Training Access", fields)


def build_section_schedule() -> str:
    """Section 8: Schedule."""
    fields = f"""
    {_checkbox_group("preferred_days", "Preferred Training Days", [
        ("mon", "Monday"),
        ("tue", "Tuesday"),
        ("wed", "Wednesday"),
        ("thu", "Thursday"),
        ("fri", "Friday"),
        ("sat", "Saturday"),
        ("sun", "Sunday"),
    ], horizontal=True)}

    {_radio_group("time_preference", "Time of Day Preference", [
        ("morning", "Morning (before work)"),
        ("midday", "Midday"),
        ("evening", "Evening (after work)"),
        ("flexible", "Flexible / No preference"),
    ])}

    {_text_field("max_hours", "Maximum Hours Per Week", field_type="number",
                 placeholder="e.g. 10", hint="The most you can realistically commit", extra_attrs='min="1" max="40"')}

    {_textarea_field("schedule_constraints", "Travel or Work Constraints",
                     placeholder="Frequent travel, shift work, childcare windows, seasonal availability, etc.",
                     rows=3)}
"""
    return build_section(8, "Schedule", fields)


def build_section_health() -> str:
    """Section 9: Health."""
    fields = f"""
    {_textarea_field("injuries", "Current or Past Injuries",
                     placeholder="Describe any injuries, surgeries, or chronic conditions that affect training. Include timeframes if relevant.",
                     rows=3, hint="This stays confidential and helps us design safe progressions")}

    {_textarea_field("allergies", "Allergies",
                     placeholder="Food, environmental, or medication allergies",
                     rows=2)}

    {_textarea_field("medications", "Medications That Affect Training",
                     placeholder="Beta blockers, asthma inhalers, thyroid medication, etc. — anything that could affect heart rate or performance",
                     rows=2, hint="Optional but important for accurate HR zone prescription")}
"""
    return build_section(9, "Health", fields)


def build_section_nutrition() -> str:
    """Section 10: Nutrition."""
    fields = f"""
    {_radio_group("nutrition_approach", "Current Nutrition Approach", [
        ("none", "No particular approach — I eat what I want"),
        ("casual", "Casual attention — I try to eat well around training"),
        ("structured", "Structured — I track macros or follow a plan"),
    ])}

    {_textarea_field("race_fueling", "Race Fueling Experience",
                     placeholder="What do you eat/drink before and during long races or training? Any issues with bonking, stomach problems, etc.?",
                     rows=3)}

    {_radio_group("hydration", "Hydration Habits During Training", [
        ("minimal", "Minimal — I often forget or skip it"),
        ("moderate", "Moderate — I drink when thirsty"),
        ("diligent", "Diligent — I plan hydration with electrolytes"),
    ])}
"""
    return build_section(10, "Nutrition", fields)


def build_section_coaching_prefs() -> str:
    """Section 11: Coaching Preferences."""
    fields = f"""
    {_radio_group("coaching_tier", "Preferred Coaching Level", [
        ("min", "Min ($199 every 4 weeks)"),
        ("mid", "Mid ($299 every 4 weeks)"),
        ("max", "Max ($1,200 every 4 weeks)"),
    ], required=True,
       hint="Not sure? Pick the closest fit. Every application is reviewed before anything is billed.")}

    {_checkbox_group("comm_preference", "Communication Preference", [
        ("email", "Email"),
        ("app", "Training app (TrainingPeaks, Intervals.icu, etc.)"),
        ("video", "Video calls"),
        ("chat", "Chat / Messaging"),
    ], hint="Select all that work for you")}

    {_radio_group("feedback_freq", "Preferred Feedback Frequency", [
        ("daily", "Daily check-ins"),
        ("weekly", "Weekly review and adjustment"),
        ("biweekly", "Every two weeks"),
    ])}

    {_textarea_field("prev_coaching", "Previous Coaching Experience",
                     placeholder="Have you worked with a coach before? What worked, what didn't? What are you looking for this time?",
                     rows=3)}
"""
    return build_section(11, "Coaching Preferences", fields)


def build_section_anything_else() -> str:
    """Section 12: Anything Else."""
    fields = f"""
    {_textarea_field("anything_else", "Anything Else We Should Know",
                     placeholder="Motivation, fears, past experiences, what you love about skiing, what frustrates you, specific questions — anything that helps us understand you as an athlete.",
                     rows=6)}
"""
    return build_section(12, "Anything Else", fields)


# ── Progress Bar ───────────────────────────────────────────────

def build_progress_bar() -> str:
    """Build the sticky progress bar."""
    return """
<div class="gl-progress-wrap">
  <div class="gl-progress-inner">
    <span class="gl-progress-label">Progress</span>
    <div class="gl-progress-track">
      <div class="gl-progress-fill" id="progressFill"></div>
    </div>
    <span class="gl-progress-pct" id="progressPct">0%</span>
  </div>
</div>"""


# ── Navigation ─────────────────────────────────────────────────

def build_nav() -> str:
    """Build the site navigation bar."""
    return build_canonical_nav_header(active="coaching") + """
<script>
(function(){
  var toggle=document.querySelector('[data-nav-toggle]');
  var links=document.querySelector('.gl-nav-links');
  if(toggle&&links){toggle.addEventListener('click',function(){var open=links.classList.toggle('open');toggle.setAttribute('aria-expanded',open?'true':'false')});}
})();
</script>"""


# ── Footer ─────────────────────────────────────────────────────

def build_footer() -> str:
    """Build the page footer."""
    return """
<footer class="gl-footer">
  <div class="gl-footer-brand">XC Ski Labs</div>
  <div class="gl-footer-links">
    <a href="/">Home</a>
    <a href="/search/">Search</a>
    <a href="/training-plans/">Training Plans</a>
    <a href="/coaching/">Coaching</a>
    <a href="/privacy/">Privacy</a>
    <a href="/terms/">Terms</a>
  </div>
  <div class="gl-footer-copy">&copy; 2026 XC Ski Labs. All rights reserved.</div>
</footer>""".replace("</footer>", get_endure_offer_html() + "</footer>")


# ── Cookie Consent ─────────────────────────────────────────────

def build_cookie_consent() -> str:
    """Shared consent banner and Privacy choices strip (scripts/consent.py)."""
    return get_consent_banner_html()


# ── JavaScript ─────────────────────────────────────────────────

def build_form_js() -> str:
    """Build the JavaScript for localStorage persistence, progress, and conditional fields."""
    return """
<script>
(function() {
  'use strict';

  var STORAGE_KEY = 'xcskilabs_coaching_form';
  var TOTAL_SECTIONS = """ + str(TOTAL_SECTIONS) + """;
  var form = document.getElementById('coachingForm');
  var progressFill = document.getElementById('progressFill');
  var progressPct = document.getElementById('progressPct');
  var saveIndicator = document.getElementById('saveIndicator');

  // ── localStorage Save / Restore ─────────────────────────

  function getFormData() {
    var data = {};
    var elements = form.elements;
    for (var i = 0; i < elements.length; i++) {
      var el = elements[i];
      if (!el.name || el.name.startsWith('_')) continue;

      if (el.type === 'checkbox') {
        if (!data[el.name]) data[el.name] = [];
        if (el.checked) data[el.name].push(el.value);
      } else if (el.type === 'radio') {
        if (el.checked) data[el.name] = el.value;
      } else {
        data[el.name] = el.value;
      }
    }
    return data;
  }

  function restoreFormData() {
    var raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return;
    try {
      var data = JSON.parse(raw);
    } catch(e) { return; }

    var elements = form.elements;
    for (var i = 0; i < elements.length; i++) {
      var el = elements[i];
      if (!el.name || el.name.startsWith('_')) continue;

      if (el.type === 'checkbox') {
        var vals = data[el.name];
        if (Array.isArray(vals)) {
          el.checked = vals.indexOf(el.value) !== -1;
        }
      } else if (el.type === 'radio') {
        el.checked = (data[el.name] === el.value);
      } else if (data[el.name] !== undefined) {
        el.value = data[el.name];
      }
    }
  }

  function saveFormData() {
    var data = getFormData();
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
    } catch(e) {
      showToast('Storage full — please submit now');
    }
    showSaveIndicator();
  }

  function showSaveIndicator() {
    saveIndicator.classList.add('show');
    clearTimeout(saveIndicator._timeout);
    saveIndicator._timeout = setTimeout(function() {
      saveIndicator.classList.remove('show');
    }, 1200);
  }

  // ── Progress Tracking ───────────────────────────────────

  function updateProgress() {
    var sections = document.querySelectorAll('.gl-section');
    var filled = 0;

    for (var s = 0; s < sections.length; s++) {
      var section = sections[s];
      var inputs = section.querySelectorAll('input, select, textarea');
      var hasContent = false;

      for (var j = 0; j < inputs.length; j++) {
        var inp = inputs[j];
        if (inp.type === 'hidden') continue;
        if (inp.type === 'checkbox' || inp.type === 'radio') {
          if (inp.checked) { hasContent = true; break; }
        } else {
          if (inp.value && inp.value.trim() !== '') { hasContent = true; break; }
        }
      }

      if (hasContent) filled++;
    }

    var pct = Math.round((filled / TOTAL_SECTIONS) * 100);
    progressFill.style.width = pct + '%';
    progressPct.textContent = pct + '%';
  }

  // ── Conditional Visibility ──────────────────────────────

  function updateConditionals() {
    // Show race name field only when goal is "specific_race"
    var goalRadios = form.querySelectorAll('input[name="primary_goal"]');
    var raceNameCond = document.getElementById('cond-race-name');
    var showRaceName = false;

    for (var i = 0; i < goalRadios.length; i++) {
      if (goalRadios[i].checked && goalRadios[i].value === 'specific_race') {
        showRaceName = true;
        break;
      }
    }

    if (raceNameCond) {
      if (showRaceName) {
        raceNameCond.classList.add('visible');
      } else {
        raceNameCond.classList.remove('visible');
      }
    }
  }

  // ── Event Listeners ─────────────────────────────────────

  form.addEventListener('input', function() {
    saveFormData();
    updateProgress();
    updateConditionals();
  });

  form.addEventListener('change', function() {
    saveFormData();
    updateProgress();
    updateConditionals();
  });

  // ── Submit to the shared coaching-intake Worker ─────────
  // The Worker reads the brand from the Origin header. The draft stays in
  // localStorage until the Worker confirms, so a failed send loses nothing.
  var COACHING_INTAKE_URL = '""" + COACHING_INTAKE_URL + """';
  var memorySubmissionId = '';
  function getSubmissionId() {
    var existing = memorySubmissionId;
    try { existing = localStorage.getItem('coaching_intake_submission_id') || existing; } catch (e) {}
    if (existing) { memorySubmissionId = existing; return existing; }
    var id = (window.crypto && typeof window.crypto.randomUUID === 'function')
      ? window.crypto.randomUUID()
      : '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, function(c) {
          return (c ^ window.crypto.getRandomValues(new Uint8Array(1))[0] & 15 >> c / 4).toString(16);
        });
    memorySubmissionId = id;
    try { localStorage.setItem('coaching_intake_submission_id', id); } catch (e) {}
    return id;
  }
  function analyticsConsentState() {
    if (/(^|; )xl_consent=accepted/.test(document.cookie)) return 'granted';
    if (/(^|; )xl_consent=declined/.test(document.cookie)) return 'denied';
    return window.xlConsentRequiresOptIn === false ? 'granted' : 'denied';
  }
  function intakePayload() {
    var fd = new FormData(form);
    var multi = {};
    Array.prototype.forEach.call(form.querySelectorAll('input[type="checkbox"]'), function(el) { multi[el.name] = true; });
    var data = {};
    fd.forEach(function(value, key) {
      if (multi[key]) return;
      data[key] = value;
    });
    Object.keys(multi).forEach(function(key) { data[key] = fd.getAll(key); });
    data.tier = data.coaching_tier || '';
    data.submission_id = getSubmissionId();
    data.analytics_consent = analyticsConsentState();
    return data;
  }
  function submitFailed(btn, message) {
    saveFormData();
    var note = document.querySelector('.gl-submit-note');
    if (note) {
      note.textContent = message + ' Your answers are still saved in this browser. Try again, or email ';
      var mail = document.createElement('a');
      mail.href = 'mailto:hello@xcskilabs.com?subject=' + encodeURIComponent('XC Ski Labs coaching application');
      mail.textContent = 'hello@xcskilabs.com';
      note.appendChild(mail);
      note.appendChild(document.createTextNode('.'));
      note.setAttribute('role', 'alert');
    }
    if (btn) { btn.disabled = false; btn.textContent = 'Submit Application'; }
  }

  form.addEventListener('submit', function(e) {
    e.preventDefault();
    var btn = document.getElementById('submitBtn');
    var data = intakePayload();
    if (data.website) return;
    var age = parseInt(data.age, 10);
    if (age && age < 18) {
      submitFailed(btn, 'Under 18? We set those applications up with a parent or guardian.');
      return;
    }
    if (btn) { btn.disabled = true; btn.textContent = 'SUBMITTING...'; }
    fetch(COACHING_INTAKE_URL, {
      method: 'POST',
      headers: { 'Accept': 'application/json', 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    }).then(function(response) {
      return response.json().catch(function() { return {}; }).then(function(result) {
        if (!response.ok || !result.success) throw new Error(result.error || ('Server returned ' + response.status));
        return result;
      });
    }).then(function() {
      try { localStorage.removeItem('coaching_intake_submission_id'); } catch (err) {}
      memorySubmissionId = '';
      if (typeof gtag === 'function') gtag('event', 'coaching_apply_submitted', { tier: data.tier, transport_type: 'beacon' });
      window.location.href = '/coaching/apply/?submitted=true';
    }).catch(function() {
      if (typeof gtag === 'function') gtag('event', 'coaching_apply_error', { stage: 'submit' });
      submitFailed(btn, "That didn't go through.");
    });
  });

  // Back-navigation from the success screen restores this page from the
  // bfcache with the button still disabled; reset it.
  window.addEventListener('pageshow', function() {
    var btn = document.getElementById('submitBtn');
    if (btn) {
      btn.disabled = false;
      btn.textContent = 'Submit Application';
    }
  });

  // ── Toast ───────────────────────────────────────────────

  function showToast(message) {
    var toast = document.getElementById('glToast');
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add('show');
    clearTimeout(toast._timeout);
    toast._timeout = setTimeout(function() {
      toast.classList.remove('show');
    }, 4000);
  }

  // ── Submitted Check ────────────────────────────────────

  if (window.location.search.indexOf('submitted=true') !== -1) {
    try { localStorage.removeItem(STORAGE_KEY); } catch(e) {}
    var formEl = document.getElementById('coachingForm');
    var headerEl = document.querySelector('.gl-page-header');
    var progressEl = document.querySelector('.gl-progress-wrap');
    if (formEl) formEl.style.display = 'none';
    if (headerEl) headerEl.style.display = 'none';
    if (progressEl) progressEl.style.display = 'none';

    var successDiv = document.createElement('div');
    successDiv.className = 'gl-success-message';
    successDiv.innerHTML = '<h2>Application Received</h2><p>Thank you for applying. We review applications within 48 hours and will reply by email.</p><a href="/">Back to Home</a>';
    var page = document.querySelector('.gl-page');
    if (page) page.appendChild(successDiv);
    return;
  }

  // ── Init ────────────────────────────────────────────────

  restoreFormData();
  var tierParam = (new URLSearchParams(window.location.search).get('tier') || '').toLowerCase();
  if (tierParam === 'min' || tierParam === 'mid' || tierParam === 'max') {
    var tierRadio = form.querySelector('input[name="coaching_tier"][value="' + tierParam + '"]');
    if (tierRadio) tierRadio.checked = true;
  }
  updateProgress();
  updateConditionals();

})();
</script>"""


# ── Page Generator ─────────────────────────────────────────────

def generate_page(output_dir: Path = None) -> Path:
    """Generate the coaching intake form page."""
    if output_dir is None:
        output_dir = OUTPUT_DIR

    out_path = output_dir / "coaching" / "apply" / "index.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    sections = [
        build_section_basic_info(),
        build_section_goals(),
        build_section_experience(),
        build_section_fitness(),
        build_section_technique(),
        build_section_equipment(),
        build_section_training_access(),
        build_section_schedule(),
        build_section_health(),
        build_section_nutrition(),
        build_section_coaching_prefs(),
        build_section_anything_else(),
    ]

    page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Coaching Application | XC Ski Labs</title>
  <meta name="description" content="Apply for 1-on-1 XC ski coaching with XC Ski Labs. Detailed intake form covering goals, experience, technique, and training access.">
  <meta name="robots" content="noindex, nofollow">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Big+Shoulders+Stencil+Display:wght@700;900&family=Big+Shoulders+Text:wght@600;800&family=Libre+Franklin:ital,wght@0,400;0,600;1,400&display=swap" rel="stylesheet">
  <style>{build_css()}</style>
  {XL_GA4_HEAD}
</head>
<body>

{build_nav()}

{build_progress_bar()}

<main class="gl-page">

  <div class="gl-page-header">
    <h1>Coaching Application</h1>
    <p>Tell us about yourself, your skiing, and your goals. The more detail you provide, the better we can tailor your coaching experience. Your responses are saved automatically and will be here if you need to come back.</p>
  </div>

  <form id="coachingForm" data-intake="coaching-intake">
    <input type="text" name="website" style="display:none" tabindex="-1" autocomplete="off" aria-hidden="true">

    {"".join(sections)}

    <div class="gl-submit-wrap">
      <p class="gl-privacy-notice">By submitting this form, you agree to our <a href="/privacy/">Privacy Policy</a>. Your data is used solely for coaching purposes.</p>
      <button type="submit" class="gl-submit-btn" id="submitBtn">Submit Application</button>
      <div class="gl-submit-note">We review applications within 48 hours and will reply by email.</div>
    </div>
  </form>

</main>

<div class="gl-save-indicator" id="saveIndicator">Draft saved</div>
<div class="gl-toast" id="glToast"></div>

{build_footer()}

{build_cookie_consent()}

{build_form_js()}

</body>
</html>"""

    out_path.write_text(page_html, encoding="utf-8")
    return out_path


# ── CLI ────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate XC Ski Labs coaching intake form")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR,
                        help="Output directory (default: project output/)")
    args = parser.parse_args()

    out = generate_page(output_dir=args.output_dir)
    print(f"Generated: {out}")
    print(f"  Size: {out.stat().st_size:,} bytes")
