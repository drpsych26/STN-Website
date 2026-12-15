#!/usr/bin/env python3
"""Offline integrity checks for the STN static website."""
from __future__ import annotations

from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
import sys

ROOT = Path(__file__).resolve().parents[1]
PAGES = (
    "index.html", "about.html", "approach.html", "services.html",
    "assessments.html", "safety.html", "legal.html", "terms.html", "privacy.html", "contact.html",
    "support.html", "partnerships.html", "404.html",
)


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: list[str] = []
        self.references: list[tuple[str, str]] = []
        self.images: list[dict[str, str | None]] = []
        self.forms: list[dict[str, str | None]] = []
        self.inputs: list[dict[str, str | None]] = []
        self.textareas: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        data = dict(attrs)
        if data.get("id"):
            self.ids.append(data["id"])
        if tag in {"a", "link"} and data.get("href"):
            self.references.append(("href", data["href"]))
        if tag in {"script", "img"} and data.get("src"):
            self.references.append(("src", data["src"]))
        if tag == "img":
            self.images.append(data)
        if tag == "form":
            self.forms.append(data)
        if tag == "input":
            self.inputs.append(data)
        if tag == "textarea":
            self.textareas.append(data)


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


parsers: dict[str, PageParser] = {}
for page in PAGES:
    path = ROOT / page
    if not path.is_file():
        fail(f"required page missing: {page}")
    parser = PageParser()
    parser.feed(path.read_text(encoding="utf-8"))
    parser.close()
    parsers[page] = parser

# Check every local file and fragment reference, including the root-absolute
# references intentionally used by GitHub Pages' 404 document.
for page, parser in parsers.items():
    for image in parser.images:
        if not (image.get("alt") or "").strip():
            fail(f"{page}: image has no accessible alt text")
    duplicates = sorted(key for key, count in Counter(parser.ids).items() if count > 1)
    if duplicates:
        fail(f"{page}: duplicate IDs: {', '.join(duplicates)}")
    for attribute, raw in parser.references:
        parts = urlsplit(raw)
        if parts.scheme or parts.netloc:
            continue
        if raw.startswith("javascript:") or raw.startswith("data:"):
            continue
        if not parts.path:
            if parts.fragment and parts.fragment not in parser.ids:
                fail(f"{page}: missing in-page anchor #{parts.fragment}")
            continue
        target = (ROOT / parts.path.lstrip("/")) if parts.path.startswith("/") else (ROOT / page).parent / parts.path
        if not target.exists():
            fail(f"{page}: missing local {attribute} target {raw}")
        if parts.fragment and target.suffix.lower() in {".html", ".htm"}:
            target_name = target.relative_to(ROOT).as_posix()
            target_parser = parsers.get(target_name)
            if target_parser is None:
                target_parser = PageParser()
                target_parser.feed(target.read_text(encoding="utf-8"))
            if parts.fragment not in target_parser.ids:
                fail(f"{page}: {raw} points to a missing fragment")

# Every public page has basic metadata and a single main landmark.
for page, parser in parsers.items():
    html = (ROOT / page).read_text(encoding="utf-8")
    if "<title>" not in html or 'name="description"' not in html:
        fail(f"{page}: title or meta description missing")
    if html.count("<main") != 1:
        fail(f"{page}: expected exactly one main landmark")
    if page != "404.html" and 'rel="canonical"' not in html:
        fail(f"{page}: canonical URL missing")

# The contact form is a general-enquiry channel, not a health-record intake.
contact = parsers["contact.html"]
if len(contact.forms) != 1:
    fail("contact.html: expected exactly one enquiry form")
form = contact.forms[0]
if form.get("method", "").lower() != "post":
    fail("contact.html: enquiry form must use POST")
action = urlsplit(form.get("action") or "")
if action.scheme != "https" or action.hostname != "formsubmit.co":
    fail("contact.html: form action must use the approved HTTPS FormSubmit endpoint")
if not any(field.get("name") == "_honey" for field in contact.inputs):
    fail("contact.html: spam honeypot is missing")
if any(field.get("name") == "address" for field in contact.inputs):
    fail("contact.html: unnecessary postal/residential address collection detected")
if not any(field.get("name") == "privacy_acknowledgement" and "required" in field for field in contact.inputs):
    fail("contact.html: required privacy acknowledgement is missing")
if "Do not include health information" not in (ROOT / "contact.html").read_text(encoding="utf-8"):
    fail("contact.html: explicit health-information warning is missing")
if "third-party form processor" not in (ROOT / "contact.html").read_text(encoding="utf-8"):
    fail("contact.html: third-party processing disclosure is missing")

print(f"PASS: {len(PAGES)} pages checked; local links/assets/fragments, image alt text, IDs, metadata, main landmarks and contact-form safeguards are valid.")