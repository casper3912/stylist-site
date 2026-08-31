#!/usr/bin/env python3
"""build.py — template.html + content.json (+ img-src/) → index.html, img/, robots.txt,
sitemap.xml, build-manifest.json. Deterministic: identical inputs ⇒ identical bytes.

    python3 build.py                       # preview build from content.json (or content.example.json)
    python3 build.py --release             # refuses placeholder text; colophon badge turns green
    python3 build.py --inline preview.html # ALSO emit one self-contained file with images as data: URIs (emailable)
    python3 build.py --content path.json   # explicit content file

Determinism notes (I6):
  • build sha = sha256(template ∥ content ∥ build.py) [:12]; no timestamps enter index.html except
    BUILD_DATE, which is SOURCE_DATE_EPOCH if set, else the newest mtime of the inputs — stable across
    rebuilds of unchanged inputs, and pinned by the GitHub Action.
  • image bytes depend on Pillow/libwebp versions; the Action pins Pillow. Manifest records each sha.
"""
import argparse
import base64
import hashlib
import html
import io
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

from PIL import Image, ImageOps

import validate_content

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template.html"
IMG_SRC = HERE / "img-src"
IMG_OUT = HERE / "img"

PRESETS = {
    # bg, surface, ink, muted, line, accent (decorative), accent_ink (text/buttons), accent_soft
    "rose-gold": ("#FBF7F4", "#FFFFFF", "#2A2225", "#6B5F63", "#EADFD9", "#C48B95", "#8E4A58", "#F6E9EA"),
    "sage":      ("#F6F8F5", "#FFFFFF", "#22292A", "#5F6B66", "#DCE4DD", "#8FB09B", "#3E6B54", "#E7F0E9"),
    "charcoal":  ("#F7F6F4", "#FFFFFF", "#1E1E22", "#5F5F66", "#E1DFDB", "#B08D57", "#2E2E34", "#EFEAE2"),
}

def escape(value):
    """html-escape anything user-supplied before it enters the page (I7)."""
    return html.escape(str(value), quote=True)


# ── colour math (WCAG contrast guard on the palette) ───────────────────────
def _lum(hexs):
    r, g, b = (int(hexs[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(hex_a, hex_b):
    lum_a, lum_b = _lum(hex_a), _lum(hex_b)
    brighter, darker = max(lum_a, lum_b), min(lum_a, lum_b)
    return (brighter + 0.05) / (darker + 0.05)


def palette(theme):
    preset = (theme or {}).get("accent_preset", "rose-gold")
    bg, surface, ink, muted, line, accent, accent_ink, accent_soft = PRESETS[preset]
    if (theme or {}).get("accent_hex"):
        accent_ink = theme["accent_hex"].upper()
    contrast_checks = {
        "accent-ink on bg": contrast(accent_ink, bg),
        "white on accent-ink (buttons)": contrast("#FFFFFF", accent_ink),
        "muted on bg": contrast(muted, bg),
        "accent-ink on accent-accent_soft (today row)": contrast(accent_ink, accent_soft),
    }
    failing_pairs = {k: round(v, 2) for k, v in contrast_checks.items() if v < 4.5}
    if failing_pairs:
        sys.exit(f"palette fails WCAG AA (4.5:1) — {failing_pairs}. Pick a darker accent_hex or a preset.")
    return dict(C_BG=bg, C_SURFACE=surface, C_INK=ink, C_MUTED=muted, C_LINE=line,
                C_ACCENT=accent, C_ACCENT_INK=accent_ink, C_ACCENT_SOFT=accent_soft)


# ── images (WS3) ───────────────────────────────────────────────────────────
MAX_BYTES = 200 * 1024
WIDTHS = (800, 1600)


def _encode_webp(image, quality):
    buffer = io.BytesIO()
    image.save(buffer, "WEBP", quality=quality, method=6, exif=b"", icc_profile=None)
    return buffer.getvalue()


def process_image(src: Path, stem: str, manifest: dict, sizes: dict):
    """img-src/<stem>.* → img/<stem>.webp (≤1600 long edge) + img/<stem>-800.webp. EXIF stripped, orientation honored."""
    image: Image.Image = ImageOps.exif_transpose(Image.open(src))  # honor orientation BEFORE stripping
    image = image.convert("RGB")                    # drops alpha/ICC/EXIF; RGB is what a photo needs
    width, height = image.size
    outputs = {}
    for target in WIDTHS:
        long_edge = max(width, height)
        scale = min(1.0, target / long_edge)
        resized = image.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.Resampling.LANCZOS) if scale < 1 else image.copy()
        quality = 82
        encoded_bytes = _encode_webp(resized, quality)
        while len(encoded_bytes) > MAX_BYTES and quality > 40:
            quality -= 6
            encoded_bytes = _encode_webp(resized, quality)
        if len(encoded_bytes) > MAX_BYTES:
            sys.exit(f"{src.name} at {target}px is {len(encoded_bytes)} bytes even at quality={quality}; crop or downsize the source")
        out_name = f"{stem}.webp" if target == WIDTHS[-1] else f"{stem}-{target}.webp"
        (IMG_OUT / out_name).write_bytes(encoded_bytes)
        manifest[f"img/{out_name}"] = hashlib.sha256(encoded_bytes).hexdigest()
        outputs[target] = (out_name, resized.size, len(encoded_bytes))
    sizes[f"img/{stem}.webp"] = outputs
    # EXIF/GPS guard: re-open and assert nothing survived
    reopened = Image.open(IMG_OUT / f"{stem}.webp")
    assert not reopened.getexif(), f"EXIF survived in {stem}.webp"
    return outputs


def make_og(src_rel: str, manifest: dict):
    """1200×630 JPEG center-crop from the hero image. JPEG because OG scrapers don't all take WebP."""
    probe = IMG_SRC / Path(src_rel).stem
    candidates = [c for c in IMG_SRC.iterdir() if c.stem == probe.stem]
    if not candidates:
        return None
    image = ImageOps.exif_transpose(Image.open(candidates[0])).convert("RGB")
    image = ImageOps.fit(image, (1200, 630), Image.Resampling.LANCZOS, centering=(0.5, 0.4))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=82, optimize=True, progressive=True, exif=b"")
    encoded_bytes = buffer.getvalue()
    (IMG_OUT / "og.jpg").write_bytes(encoded_bytes)
    manifest["img/og.jpg"] = hashlib.sha256(encoded_bytes).hexdigest()
    return "img/og.jpg"


def build_images(content, manifest):
    IMG_OUT.mkdir(exist_ok=True)
    for stale_file in IMG_OUT.glob("*"):
        stale_file.unlink()
    sizes = {}
    wanted_paths = [photo["src"] for photo in content["gallery"]]
    if content["about"].get("portrait_path"):
        wanted_paths.append(content["about"]["portrait_path"])
    if content["identity"].get("logo_path"):
        wanted_paths.append(content["identity"]["logo_path"])
    source_by_stem = {p.stem: p for p in IMG_SRC.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".heic", ".tif", ".tiff")}
    for wanted_rel in wanted_paths:
        stem = Path(wanted_rel).stem
        if stem not in source_by_stem:
            sys.exit(f"content.json references {wanted_rel} but img-src/ has no {stem}.jpg/.png — drop the photo in img-src/ or fix the name")
        process_image(source_by_stem[stem], stem, manifest, sizes)
    featured = [photo for photo in content["gallery"] if photo["featured"]] or content["gallery"]
    og_path = make_og(featured[0]["src"], manifest)
    return sizes, og_path


# ── section renderers (WS2) ────────────────────────────────────────────────
LAZY = 'loading="lazy" decoding="async"'
def img_tag(rel, alt, sizes, css_class="", extra="", sizes_attr="(min-width: 760px) 50vw, 100vw"):
    encoded = sizes.get(rel)
    if not encoded:  # not processed (e.g., logo svg) — plain tag
        return f'<img src="{escape(rel)}" alt="{escape(alt)}" {extra}>'
    big_name, (big_width, big_height), _ = encoded[WIDTHS[-1]]
    small_name, (small_width, small_height), _ = encoded[WIDTHS[0]]
    srcset = f"img/{small_name} {small_width}w, img/{big_name} {big_width}w"
    return (f'<img src="img/{big_name}" srcset="{srcset}" sizes="{sizes_attr}" width="{big_width}" height="{big_height}" '
            f'alt="{escape(alt)}" data-full="img/{big_name}" {("class=" + chr(34) + css_class + chr(34)) if css_class else ""} {extra}>')


def render_hero(content, sizes, target):
    booking = content["booking"]
    policy = " ".join(x for x in (booking.get("deposit_policy_text"), booking.get("cancellation_policy_text")) if x)
    featured = [g for g in content["gallery"] if g["featured"]][0]
    quote_button = ""
    if content.get("quote_form", {}).get("enabled") and content["quote_form"]["mode"] != "none":
        quote_button = '<a class="btn btn-ghost" href="#quote">Request a bridal quote</a>'
    return f"""<section class="hero" id="hero">
  <div class="wrap">
    <div class="copy">
      <span class="eyebrow">{escape(content["location"]["city"])}, {escape(content["location"]["state"])} · {escape(content["identity"]["stylist_name"])}</span>
      <h1>{escape(content["identity"]["tagline"])}</h1>
      <p class="tagline">{escape(content["identity"].get("hero_lede") or content["about"]["paragraphs"][0])}</p>
      <div class="actions">
        <a class="btn btn-book" href="{escape(booking["url"])}" {target} data-cta="primary">Book an appointment</a>
        {quote_button}
      </div>
      {f'<p class="policy">{escape(policy)}</p>' if policy else ''}
    </div>
    <div class="art">{img_tag(featured["src"], featured["alt"], sizes, extra='fetchpriority="high"')}</div>
  </div>
</section>"""


def render_services(content, target):
    by_category = {}
    for service in content["services"]:
        by_category.setdefault(service["category"], []).append(service)
    category_order = [k for k in ("Hair", "Makeup", "Bridal") if k in by_category]
    parts = ['<section class="section services" id="services"><div class="wrap">',
           '<span class="eyebrow">Services &amp; pricing</span><h2>What I do</h2>',
           '<p class="lede">Prices are starting points — length, density and how much color we\'re doing all move the number. We\'ll confirm at your consultation before anything starts.</p>']
    for category in category_order:
        parts.append(f'<div class="group"><h3>{escape(category)}</h3><ul class="svc">')
        for service in by_category[category]:
            price_text = service.get("price_display") or (f"from ${service['from_price']:.0f}" if service.get("from_price") is not None else "")
            duration_text = f"{service['duration_min']} min" if service.get("duration_min") else ""
            row_inner = (f'<span class="name">{escape(service["name"])}</span><span class="price">{escape(price_text)}</span>'
                     f'<span class="desc">{escape(service["description"])}</span>'
                     + (f'<span class="meta">{escape(duration_text)}</span>' if duration_text else '<span class="meta"></span>'))
            if service["bookable"]:
                parts.append(f'<li><a href="{escape(content["booking"]["url"])}" {target} data-book>{row_inner}<span class="arrow">Book →</span></a></li>')
            else:
                parts.append(f'<li><a href="#quote" data-quote>{row_inner}<span class="arrow">Get a quote →</span></a></li>')
        parts.append('</ul></div>')
    parts.append('</div></section>')
    return "\n".join(parts)


def render_gallery(content, sizes):
    instagram_handle = content["contact"]["instagram"]
    tiles = []
    for photo in content["gallery"]:
        tile_class = "tile featured" if photo["featured"] else "tile"
        tiles.append(f'<button type="button" class="{tile_class}" aria-label="Open photo: {escape(photo["alt"])}">'
                     f'{img_tag(photo["src"], photo["alt"], sizes, extra=LAZY, sizes_attr="(min-width: 760px) 25vw, 50vw")}'
                     f'<span class="tag" aria-hidden="true">{escape(photo["category"])}</span></button>')
    return f"""<section class="section gallery" id="gallery"><div class="wrap">
  <span class="eyebrow">Recent work</span><h2>Hair, color &amp; makeup</h2>
  <div class="grid">{''.join(tiles)}</div>
  <div class="ig"><a class="btn btn-ghost" href="https://www.instagram.com/{escape(instagram_handle)}/" rel="noopener" target="_blank">See more on Instagram @{escape(instagram_handle)}</a></div>
</div></section>"""


def render_about(content, sizes):
    about = content["about"]
    paragraphs_html = "".join(f"<p>{escape(p)}</p>" for p in about["paragraphs"])
    credentials = list(about.get("credentials") or [])
    if about.get("years_experience"):
        credentials.insert(0, f"{about['years_experience']} years behind the chair")
    credentials_html = f'<ul class="creds">{"".join(f"<li>{escape(x)}</li>" for x in credentials)}</ul>' if credentials else ""
    portrait = (f'<div class="portrait">{img_tag(about["portrait_path"], "Portrait of " + content["identity"]["stylist_name"], sizes, extra=LAZY, sizes_attr="280px")}</div>'
                if about.get("portrait_path") else "")
    return f"""<section class="section about" id="about"><div class="wrap">
  {portrait}
  <div><span class="eyebrow">About</span><h2>{escape(about["headline"])}</h2>{paragraphs_html}{credentials_html}</div>
</div></section>"""


def render_reviews(content):
    if not content.get("reviews"):
        return ""
    source_label = {"google": "Google review", "facebook": "Facebook review", "client-supplied": "Client note"}
    quote_cards = "".join(
        f'<blockquote><span class="stars" role="img" aria-label="5 out of 5 stars">★★★★★</span><p>“{escape(review["quote"])}”</p>'
        f'<footer>— {escape(review["author"])} · {source_label[review["source"]]}, {escape(review["date"])}</footer></blockquote>'
        for review in content["reviews"])
    return f"""<section class="section reviews" id="reviews"><div class="wrap">
  <span class="eyebrow">Kind words</span><h2>From the chair</h2>
  <div class="quotes">{quote_cards}</div>
</div></section>"""


DAY_LABEL = dict(mon="Mon", tue="Tue", wed="Wed", thu="Thu", fri="Fri", sat="Sat", sun="Sun")


def render_where(content):
    location, contact = content["location"], content["contact"]
    hour_rows = "".join(f'<tr data-day="{day}"><th scope="row">{DAY_LABEL[day]}</th><td>{escape(location["hours"][day])}</td></tr>' for day in DAY_LABEL)
    suite_line = f'<strong>{escape(location["salon_or_suite_name"])}</strong><br>' if location.get("salon_or_suite_name") else ""
    parking_html = f'<p class="lede parking">{escape(location["parking_note"])}</p>' if location.get("parking_note") else ""
    pretty_phone = re.sub(r"^\+1(\d{3})(\d{3})(\d{4})$", "(\\1)\u00a0\\2\u2011\\3", contact["phone"])  # nbsp + non-breaking hyphen
    social_links = [f'<a href="https://www.instagram.com/{escape(contact["instagram"])}/" rel="noopener" target="_blank">Instagram</a>']
    if contact.get("facebook_url"):
        social_links.append(f'<a href="{escape(contact["facebook_url"])}" rel="noopener" target="_blank">Facebook</a>')
    if contact.get("tiktok"):
        social_links.append(f'<a href="https://www.tiktok.com/@{escape(contact["tiktok"])}" rel="noopener" target="_blank">TikTok</a>')
    return f"""<section class="section where" id="where"><div class="wrap">
  <div><span class="eyebrow">Find me</span><h2>Location &amp; contact</h2>
    <address class="addr">{suite_line}{escape(location["street"])}<br>{escape(location["city"])}, {escape(location["state"])} {escape(location["zip"])}<br>
      <a href="{escape(location["maps_url"])}" rel="noopener" target="_blank">Get directions</a></address>{parking_html}
    <ul class="contactlist">
      <li>Call or text: <a href="tel:{escape(contact["phone"])}">{escape(pretty_phone)}</a></li>
      <li>Email: <a href="mailto:{escape(contact["email"])}">{escape(contact["email"])}</a></li>
      <li>{' · '.join(social_links)}</li>
    </ul>
  </div>
  <div><h3 class="hours-h">Hours</h3>
    <table class="hours"><caption class="sr">Weekly hours</caption><tbody>{hour_rows}</tbody></table>
    <p class="hours-note">By appointment. The Book button shows live availability.</p>
  </div>
</div></section>"""


FIELD_DEFS = {
    "event_date": ('Event date', '<input id="q-event_date" name="event_date" type="date" required>'),
    "event_type": ('Event type', '<select id="q-event_type" name="event_type" required><option value="">Choose…</option><option>Wedding</option><option>Bridal party</option><option>Prom / formal</option><option>Photoshoot</option><option>Other</option></select>'),
    "party_size": ('How many people need hair or makeup?', '<input id="q-party_size" name="party_size" type="number" min="1" max="30" inputmode="numeric">'),
    "location": ('Where is it? (venue or city)', '<input id="q-location" name="location" type="text" autocomplete="off">'),
    "message": ('Anything else I should know?', '<textarea id="q-message" name="message"></textarea>'),
}


def render_quote(content):
    quote_form = content.get("quote_form") or {}
    if not quote_form.get("enabled") or quote_form.get("mode") == "none":
        return ""
    fields = quote_form.get("fields") or list(FIELD_DEFS)
    field_rows = []
    for field in fields:
        label, control_html = FIELD_DEFS[field]
        required_mark = ' <span class="req" aria-hidden="true">*</span>' if 'required' in control_html else ''
        field_rows.append(f'<label>{label}{required_mark}{control_html}</label>')
    if quote_form["mode"] == "formspree":
        form_open = f'<form id="quote-form" data-mode="formspree" method="POST" action="{escape(quote_form["endpoint"])}">'
        hint_text = "Sends straight to my inbox — no account or app needed."
    else:
        form_open = '<form id="quote-form" data-mode="mailto" method="post" action="#quote">'
        hint_text = "Tapping send opens your email app with everything filled in — just hit send."
    return f"""<section class="section quote" id="quote"><div class="wrap">
  <span class="eyebrow">Bridal &amp; events</span><h2>Request a quote</h2>
  <p class="lede">Weddings, bridal parties, proms and shoots are priced per event so I can plan travel and timing properly. Tell me the basics and I'll reply within a day.</p>
  {form_open}
    {''.join(field_rows)}
    <p class="hint">Required fields are marked <span class="req" aria-hidden="true">*</span><span class="sr">with an asterisk</span>. {hint_text}</p>
    <button class="btn btn-book" type="submit">Send quote request</button>
  </form>
</div></section>"""


def json_ld(content, og_abs):
    location, contact, seo = content["location"], content["contact"], content["seo"]
    day_map = dict(mon="Monday", tue="Tuesday", wed="Wednesday", thu="Thursday", fri="Friday", sat="Saturday", sun="Sunday")
    hours_spec = []
    for day, hours_text in location["hours"].items():
        match = re.match(r"\s*(\d{1,2}(?::\d{2})?)\s*(AM|PM)\s*[–-]\s*(\d{1,2}(?::\d{2})?)\s*(AM|PM)", hours_text, re.I)
        if not match:
            continue  # "closed" / "by appointment" — no hours_spec entry

        def to24(clock_text, meridiem):
            hour_value, _, minute_text = clock_text.partition(":")
            hour_value = int(hour_value) % 12 + (12 if meridiem.upper() == "PM" else 0)
            return f"{hour_value:02d}:{minute_text or '00'}"
        hours_spec.append({"@type": "OpeningHoursSpecification", "dayOfWeek": day_map[day], "opens": to24(match[1], match[2]), "closes": to24(match[3], match[4])})
    same_as = [f"https://www.instagram.com/{contact['instagram']}/"]
    if contact.get("facebook_url"):
        same_as.append(contact["facebook_url"])
    business = {
        "@type": seo.get("schema_type", "BeautySalon"),
        "@id": urljoin(seo["canonical_url"], "#business"),
        "name": content["identity"]["business_name"],
        "url": seo["canonical_url"],
        "image": og_abs,
        "telephone": contact["phone"],
        "email": contact["email"],
        "priceRange": seo.get("price_range", "$$"),
        "address": {"@type": "PostalAddress", "streetAddress": location["street"], "addressLocality": location["city"], "addressRegion": location["state"], "postalCode": location["zip"], "addressCountry": "US"},
        "openingHoursSpecification": hours_spec,
        "sameAs": same_as,
        "founder": {"@id": urljoin(seo["canonical_url"], "#stylist")},
        "makesOffer": [{"@type": "Offer", "itemOffered": {"@type": "Service", "name": s["name"], "description": s["description"]},
                        **({"price": s["from_price"], "priceCurrency": "USD"} if s.get("from_price") is not None else {})} for s in content["services"]],
    }
    if location.get("geo"):
        business["geo"] = {"@type": "GeoCoordinates", "latitude": location["geo"]["lat"], "longitude": location["geo"]["lng"]}
    person = {"@type": "Person", "@id": urljoin(seo["canonical_url"], "#stylist"), "name": content["identity"]["stylist_name"],
              "jobTitle": "Hairstylist & makeup artist", "worksFor": {"@id": business["@id"]}, "sameAs": same_as}
    return json.dumps({"@context": "https://schema.org", "@graph": [business, person]}, ensure_ascii=False, separators=(",", ":"))


def favicon_svg(letter, accent_ink):
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='14' fill='{accent_ink}'/>"
           f"<text x='32' y='42' font-family='Georgia,serif' font-size='34' text-anchor='middle' fill='%23fff'>{html.escape(letter)}</text></svg>")
    return svg.replace("#", "%23").replace("<", "%3C").replace(">", "%3E").replace('"', "'")


# ── assembly ───────────────────────────────────────────────────────────────
def build_stamp(content_path):
    """Deterministic identity for this build: sha over the three inputs, date from
    SOURCE_DATE_EPOCH (CI pins it to the commit time) or the newest input mtime — never the wall clock (I6)."""
    template_text = TEMPLATE.read_text(encoding="utf-8")
    source_epoch = int(os.environ.get("SOURCE_DATE_EPOCH")
                       or max(path.stat().st_mtime for path in (TEMPLATE, content_path, Path(__file__))))
    build_date = time.strftime("%Y-%m-%d", time.gmtime(source_epoch))
    build_sha = hashlib.sha256(template_text.encode() + content_path.read_bytes()
                               + Path(__file__).read_bytes()).hexdigest()[:12]
    return template_text, build_date, build_sha


def navigation(content):
    """(anchor, label) pairs — only for sections that will actually render."""
    entries = [("services", "Services"), ("gallery", "Work"), ("about", "About")]
    if content.get("reviews"):
        entries.append(("reviews", "Reviews"))
    entries.append(("where", "Find me"))
    if content.get("quote_form", {}).get("enabled") and content["quote_form"]["mode"] != "none":
        entries.append(("quote", "Bridal quotes"))
    return entries


def fill_slots(content, sizes, og_abs, accent, build_date, build_sha, release):
    """Every __SLOT__ value the template needs, all client text through escape()."""
    seo, identity = content["seo"], content["identity"]
    target = 'target="_blank" rel="noopener"'  # vendor opens in a new tab on desktop; phones ignore _blank-in-app anyway
    nav_entries = navigation(content)
    wordmark = (f'<img src="{escape(identity["logo_path"])}" alt="" height="34"> <span>{escape(identity["wordmark_text"])}</span>'
                if identity.get("logo_path") else escape(identity["wordmark_text"]))
    credit = ('<span>site by <a href="https://github.com/casper3912" rel="noopener">Michael Martin</a></span>'
              if content["flags"].get("credit") else "")
    return {
        "SEO_TITLE": escape(seo["title"]), "SEO_DESCRIPTION": escape(seo["description"]),
        "CANONICAL": escape(seo["canonical_url"]), "OG_IMAGE_ABS": escape(og_abs),
        "FAVICON_SVG": favicon_svg(identity["wordmark_text"][:1].upper(), accent["C_ACCENT_INK"]),
        "JSON_LD": json_ld(content, og_abs).replace("</", "<\\/"),
        "BUSINESS_NAME": escape(identity["business_name"]), "STYLIST_NAME": escape(identity["stylist_name"]),
        "WORDMARK": wordmark, "NAV_LINKS": "".join(f'<a href="#{anchor}">{label}</a>' for anchor, label in nav_entries),
        "BOOKING_URL": escape(content["booking"]["url"]), "BOOKING_TARGET": target,
        "PHONE_E164": escape(content["contact"]["phone"]),
        "HERO": render_hero(content, sizes, target), "SERVICES": render_services(content, target),
        "GALLERY": render_gallery(content, sizes), "ABOUT": render_about(content, sizes),
        "REVIEWS": render_reviews(content), "WHERE": render_where(content), "QUOTE": render_quote(content),
        "FINAL_LINE": f"Online booking is open 24/7 — pick a time that works and I'll see you in {escape(content['location']['city'])}.",
        "CITY_STATE": f"{escape(content['location']['city'])}, {escape(content['location']['state'])}",
        "FOOTER_LINKS": " · ".join(f'<a href="#{anchor}">{label}</a>' for anchor, label in nav_entries),
        "CREDIT": credit, "BUILD_SHA": build_sha, "BUILD_DATE": build_date, "BUILD_YEAR": build_date[:4],
        "BUILD_MODE": "release" if release else "preview",
        "CONTENT_JSON": json.dumps(content, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"),
        "ACCENT_INK": accent["C_ACCENT_INK"], **accent,
    }


def assemble_page(template_text, slots):
    """Splice slots into the template; a leftover __SLOT__ is an error, never a passthrough."""
    page = template_text
    for slot_name, slot_value in slots.items():
        page = page.replace(f"__{slot_name}__", slot_value)
    page = "\n".join(line.rstrip() for line in page.split("\n"))  # no trailing whitespace (markup-lint), deterministic
    leftover = sorted(set(re.findall(r"__[A-Z_]{3,}__", page)))
    if leftover:
        sys.exit(f"unfilled template slots: {leftover}")
    return page


def write_seo_files(canonical, build_date, manifest):
    (HERE / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {urljoin(canonical, 'sitemap.xml')}\n", encoding="utf-8")
    (HERE / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f'  <url><loc>{escape(canonical)}</loc><lastmod>{build_date}</lastmod></url>\n</urlset>\n', encoding="utf-8")
    for filename in ("robots.txt", "sitemap.xml"):
        manifest[filename] = hashlib.sha256((HERE / filename).read_bytes()).hexdigest()


def write_manifest(build_sha, build_date, mode, page_bytes, manifest):
    image_bytes = sum((IMG_OUT / Path(key).name).stat().st_size for key in manifest if key.startswith("img/"))
    summary = {"build_sha": build_sha, "build_date": build_date, "mode": mode, "index_bytes": page_bytes,
               "image_bytes_total": image_bytes,
               "images": {key: value for key, value in manifest.items() if key.startswith("img/")},
               "files": manifest}
    (HERE / "build-manifest.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def write_inline_preview(page, manifest, inline_out):
    """One emailable file: every img/ reference swapped for a data: URI."""
    preview = page
    for image_path in sorted({key for key in manifest if key.startswith("img/")}, key=len, reverse=True):
        image_bytes = (HERE / image_path).read_bytes()
        mime = "image/jpeg" if image_path.endswith(".jpg") else "image/webp"
        preview = preview.replace(image_path, f"data:{mime};base64," + base64.b64encode(image_bytes).decode())
    preview = preview.replace('<span class="badge" id="test-summary"',
                              '<span class="badge" id="inline-note">emailable preview — images inlined</span> <span class="badge" id="test-summary"')
    inline_out.write_text(preview, encoding="utf-8", newline="\n")
    print(f"inline preview  {inline_out.name}: {len(preview.encode()):,} bytes (single file, images embedded)")


def build(content_path: Path, release: bool, inline_out: Path | None):
    errors, content = validate_content.validate(content_path, allow_placeholders=not release)
    if errors:
        print(f"{content_path.name} has {len(errors)} problem(s):\n" + "\n".join(errors))
        sys.exit(1)
    template_text, build_date, build_sha = build_stamp(content_path)
    manifest: dict[str, str] = {}
    sizes, og_rel = build_images(content, manifest)
    canonical = content["seo"]["canonical_url"]
    og_abs = urljoin(canonical, og_rel or content["seo"]["og_image_path"])
    accent = palette(content.get("theme"))

    slots = fill_slots(content, sizes, og_abs, accent, build_date, build_sha, release)
    page = assemble_page(template_text, slots)

    (HERE / "index.html").write_text(page, encoding="utf-8", newline="\n")
    manifest["index.html"] = hashlib.sha256(page.encode("utf-8")).hexdigest()
    write_seo_files(canonical, build_date, manifest)
    page_bytes = len(page.encode("utf-8"))
    summary = write_manifest(build_sha, build_date, slots["BUILD_MODE"], page_bytes, manifest)
    if inline_out:
        write_inline_preview(page, manifest, inline_out)

    print(f"built index.html: {page_bytes:,} bytes ({'OK' if page_bytes <= 120 * 1024 else 'OVER 120 KB BUDGET'}), "
          f"sha256 {manifest['index.html'][:16]}…  build {build_sha} [{slots['BUILD_MODE']}]")
    print(f"images: {len(summary['images'])} files, {summary['image_bytes_total']:,} bytes total; "
          f"largest {max((HERE / key).stat().st_size for key in summary['images']):,} bytes")
    if page_bytes > 120 * 1024:
        sys.exit(1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--content", default=None)
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--inline", default=None, help="also write a single-file preview with images inlined")
    a = ap.parse_args()
    cp = Path(a.content) if a.content else (HERE / "content.json" if (HERE / "content.json").exists() else HERE / "content.example.json")
    build(cp, a.release, Path(a.inline) if a.inline else None)
