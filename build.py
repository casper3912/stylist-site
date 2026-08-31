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

E = lambda s: html.escape(str(s), quote=True)  # noqa: E731


# ── colour math (WCAG contrast guard on the palette) ───────────────────────
def _lum(hexs):
    r, g, b = (int(hexs[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def palette(theme):
    preset = (theme or {}).get("accent_preset", "rose-gold")
    bg, surface, ink, muted, line, accent, accent_ink, soft = PRESETS[preset]
    if (theme or {}).get("accent_hex"):
        accent_ink = theme["accent_hex"].upper()
    checks = {
        "accent-ink on bg": contrast(accent_ink, bg),
        "white on accent-ink (buttons)": contrast("#FFFFFF", accent_ink),
        "muted on bg": contrast(muted, bg),
        "accent-ink on accent-soft (today row)": contrast(accent_ink, soft),
    }
    bad = {k: round(v, 2) for k, v in checks.items() if v < 4.5}
    if bad:
        sys.exit(f"palette fails WCAG AA (4.5:1) — {bad}. Pick a darker accent_hex or a preset.")
    return dict(C_BG=bg, C_SURFACE=surface, C_INK=ink, C_MUTED=muted, C_LINE=line,
                C_ACCENT=accent, C_ACCENT_INK=accent_ink, C_ACCENT_SOFT=soft)


# ── images (WS3) ───────────────────────────────────────────────────────────
MAX_BYTES = 200 * 1024
WIDTHS = (800, 1600)


def _encode_webp(im, quality):
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, method=6, exif=b"", icc_profile=None)
    return buf.getvalue()


def process_image(src: Path, stem: str, manifest: dict, sizes: dict):
    """img-src/<stem>.* → img/<stem>.webp (≤1600 long edge) + img/<stem>-800.webp. EXIF stripped, orientation honored."""
    im: Image.Image = ImageOps.exif_transpose(Image.open(src))  # honor orientation BEFORE stripping
    im = im.convert("RGB")                    # drops alpha/ICC/EXIF; RGB is what a photo needs
    w, h = im.size
    outs = {}
    for target in WIDTHS:
        long_edge = max(w, h)
        scale = min(1.0, target / long_edge)
        rim = im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.Resampling.LANCZOS) if scale < 1 else im.copy()
        q = 82
        data = _encode_webp(rim, q)
        while len(data) > MAX_BYTES and q > 40:
            q -= 6
            data = _encode_webp(rim, q)
        if len(data) > MAX_BYTES:
            sys.exit(f"{src.name} at {target}px is {len(data)} bytes even at q={q}; crop or downsize the source")
        name = f"{stem}.webp" if target == WIDTHS[-1] else f"{stem}-{target}.webp"
        (IMG_OUT / name).write_bytes(data)
        manifest[f"img/{name}"] = hashlib.sha256(data).hexdigest()
        outs[target] = (name, rim.size, len(data))
    sizes[f"img/{stem}.webp"] = outs
    # EXIF/GPS guard: re-open and assert nothing survived
    chk = Image.open(IMG_OUT / f"{stem}.webp")
    assert not chk.getexif(), f"EXIF survived in {stem}.webp"
    return outs


def make_og(src_rel: str, manifest: dict):
    """1200×630 JPEG center-crop from the hero image. JPEG because OG scrapers don't all take WebP."""
    p = IMG_SRC / Path(src_rel).stem
    cands = [c for c in IMG_SRC.iterdir() if c.stem == p.stem]
    if not cands:
        return None
    im = ImageOps.exif_transpose(Image.open(cands[0])).convert("RGB")
    im = ImageOps.fit(im, (1200, 630), Image.Resampling.LANCZOS, centering=(0.5, 0.4))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82, optimize=True, progressive=True, exif=b"")
    data = buf.getvalue()
    (IMG_OUT / "og.jpg").write_bytes(data)
    manifest["img/og.jpg"] = hashlib.sha256(data).hexdigest()
    return "img/og.jpg"


def build_images(content, manifest):
    IMG_OUT.mkdir(exist_ok=True)
    for stale in IMG_OUT.glob("*"):
        stale.unlink()
    sizes = {}
    wanted = [g["src"] for g in content["gallery"]]
    if content["about"].get("portrait_path"):
        wanted.append(content["about"]["portrait_path"])
    if content["identity"].get("logo_path"):
        wanted.append(content["identity"]["logo_path"])
    by_stem = {p.stem: p for p in IMG_SRC.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".heic", ".tif", ".tiff")}
    for rel in wanted:
        stem = Path(rel).stem
        if stem not in by_stem:
            sys.exit(f"content.json references {rel} but img-src/ has no {stem}.jpg/.png — drop the photo in img-src/ or fix the name")
        process_image(by_stem[stem], stem, manifest, sizes)
    featured = [g for g in content["gallery"] if g["featured"]] or content["gallery"]
    og = make_og(featured[0]["src"], manifest)
    return sizes, og


# ── section renderers (WS2) ────────────────────────────────────────────────
LAZY = 'loading="lazy" decoding="async"'
def img_tag(rel, alt, sizes, cls="", extra="", sizes_attr="(min-width: 760px) 50vw, 100vw"):
    info = sizes.get(rel)
    if not info:  # not processed (e.g., logo svg) — plain tag
        return f'<img src="{E(rel)}" alt="{E(alt)}" {extra}>'
    big_name, (bw, bh), _ = info[WIDTHS[-1]]
    small_name, (sw, sh), _ = info[WIDTHS[0]]
    srcset = f"img/{small_name} {sw}w, img/{big_name} {bw}w"
    return (f'<img src="img/{big_name}" srcset="{srcset}" sizes="{sizes_attr}" width="{bw}" height="{bh}" '
            f'alt="{E(alt)}" data-full="img/{big_name}" {("class=" + chr(34) + cls + chr(34)) if cls else ""} {extra}>')


def render_hero(c, sizes, target):
    b = c["booking"]
    policy = " ".join(x for x in (b.get("deposit_policy_text"), b.get("cancellation_policy_text")) if x)
    featured = [g for g in c["gallery"] if g["featured"]][0]
    quote_btn = ""
    if c.get("quote_form", {}).get("enabled") and c["quote_form"]["mode"] != "none":
        quote_btn = '<a class="btn btn-ghost" href="#quote">Request a bridal quote</a>'
    return f"""<section class="hero" id="hero">
  <div class="wrap">
    <div class="copy">
      <span class="eyebrow">{E(c["location"]["city"])}, {E(c["location"]["state"])} · {E(c["identity"]["stylist_name"])}</span>
      <h1>{E(c["identity"]["tagline"])}</h1>
      <p class="tagline">{E(c["identity"].get("hero_lede") or c["about"]["paragraphs"][0])}</p>
      <div class="actions">
        <a class="btn btn-book" href="{E(b["url"])}" {target} data-cta="primary">Book an appointment</a>
        {quote_btn}
      </div>
      {f'<p class="policy">{E(policy)}</p>' if policy else ''}
    </div>
    <div class="art">{img_tag(featured["src"], featured["alt"], sizes, extra='fetchpriority="high"')}</div>
  </div>
</section>"""


def render_services(c, target):
    groups = {}
    for s in c["services"]:
        groups.setdefault(s["category"], []).append(s)
    order = [k for k in ("Hair", "Makeup", "Bridal") if k in groups]
    out = ['<section class="section services" id="services"><div class="wrap">',
           '<span class="eyebrow">Services &amp; pricing</span><h2>What I do</h2>',
           '<p class="lede">Prices are starting points — length, density and how much color we\'re doing all move the number. We\'ll confirm at your consultation before anything starts.</p>']
    for cat in order:
        out.append(f'<div class="group"><h3>{E(cat)}</h3><ul class="svc">')
        for s in groups[cat]:
            price = s.get("price_display") or (f"from ${s['from_price']:.0f}" if s.get("from_price") is not None else "")
            meta = f"{s['duration_min']} min" if s.get("duration_min") else ""
            inner = (f'<span class="name">{E(s["name"])}</span><span class="price">{E(price)}</span>'
                     f'<span class="desc">{E(s["description"])}</span>'
                     + (f'<span class="meta">{E(meta)}</span>' if meta else '<span class="meta"></span>'))
            if s["bookable"]:
                out.append(f'<li><a href="{E(c["booking"]["url"])}" {target} data-book>{inner}<span class="arrow">Book →</span></a></li>')
            else:
                out.append(f'<li><a href="#quote" data-quote>{inner}<span class="arrow">Get a quote →</span></a></li>')
        out.append('</ul></div>')
    out.append('</div></section>')
    return "\n".join(out)


def render_gallery(c, sizes):
    ig = c["contact"]["instagram"]
    tiles = []
    for g in c["gallery"]:
        cls = "tile featured" if g["featured"] else "tile"
        tiles.append(f'<button type="button" class="{cls}" aria-label="Open photo: {E(g["alt"])}">'
                     f'{img_tag(g["src"], g["alt"], sizes, extra=LAZY, sizes_attr="(min-width: 760px) 25vw, 50vw")}'
                     f'<span class="tag" aria-hidden="true">{E(g["category"])}</span></button>')
    return f"""<section class="section gallery" id="gallery"><div class="wrap">
  <span class="eyebrow">Recent work</span><h2>Hair, color &amp; makeup</h2>
  <div class="grid">{''.join(tiles)}</div>
  <div class="ig"><a class="btn btn-ghost" href="https://www.instagram.com/{E(ig)}/" rel="noopener" target="_blank">See more on Instagram @{E(ig)}</a></div>
</div></section>"""


def render_about(c, sizes):
    a = c["about"]
    paras = "".join(f"<p>{E(p)}</p>" for p in a["paragraphs"])
    creds = list(a.get("credentials") or [])
    if a.get("years_experience"):
        creds.insert(0, f"{a['years_experience']} years behind the chair")
    creds_html = f'<ul class="creds">{"".join(f"<li>{E(x)}</li>" for x in creds)}</ul>' if creds else ""
    portrait = (f'<div class="portrait">{img_tag(a["portrait_path"], "Portrait of " + c["identity"]["stylist_name"], sizes, extra=LAZY, sizes_attr="280px")}</div>'
                if a.get("portrait_path") else "")
    return f"""<section class="section about" id="about"><div class="wrap">
  {portrait}
  <div><span class="eyebrow">About</span><h2>{E(a["headline"])}</h2>{paras}{creds_html}</div>
</div></section>"""


def render_reviews(c):
    if not c.get("reviews"):
        return ""
    src_label = {"google": "Google review", "facebook": "Facebook review", "client-supplied": "Client note"}
    qs = "".join(
        f'<blockquote><span class="stars" role="img" aria-label="5 out of 5 stars">★★★★★</span><p>“{E(r["quote"])}”</p>'
        f'<footer>— {E(r["author"])} · {src_label[r["source"]]}, {E(r["date"])}</footer></blockquote>'
        for r in c["reviews"])
    return f"""<section class="section reviews" id="reviews"><div class="wrap">
  <span class="eyebrow">Kind words</span><h2>From the chair</h2>
  <div class="quotes">{qs}</div>
</div></section>"""


DAY_LABEL = dict(mon="Mon", tue="Tue", wed="Wed", thu="Thu", fri="Fri", sat="Sat", sun="Sun")


def render_where(c):
    L, ct = c["location"], c["contact"]
    rows = "".join(f'<tr data-day="{d}"><th scope="row">{DAY_LABEL[d]}</th><td>{E(L["hours"][d])}</td></tr>' for d in DAY_LABEL)
    suite = f'<strong>{E(L["salon_or_suite_name"])}</strong><br>' if L.get("salon_or_suite_name") else ""
    parking = f'<p class="lede parking">{E(L["parking_note"])}</p>' if L.get("parking_note") else ""
    pretty = re.sub(r"^\+1(\d{3})(\d{3})(\d{4})$", "(\\1)\u00a0\\2\u2011\\3", ct["phone"])  # nbsp + non-breaking hyphen
    socials = [f'<a href="https://www.instagram.com/{E(ct["instagram"])}/" rel="noopener" target="_blank">Instagram</a>']
    if ct.get("facebook_url"):
        socials.append(f'<a href="{E(ct["facebook_url"])}" rel="noopener" target="_blank">Facebook</a>')
    if ct.get("tiktok"):
        socials.append(f'<a href="https://www.tiktok.com/@{E(ct["tiktok"])}" rel="noopener" target="_blank">TikTok</a>')
    return f"""<section class="section where" id="where"><div class="wrap">
  <div><span class="eyebrow">Find me</span><h2>Location &amp; contact</h2>
    <address class="addr">{suite}{E(L["street"])}<br>{E(L["city"])}, {E(L["state"])} {E(L["zip"])}<br>
      <a href="{E(L["maps_url"])}" rel="noopener" target="_blank">Get directions</a></address>{parking}
    <ul class="contactlist">
      <li>Call or text: <a href="tel:{E(ct["phone"])}">{E(pretty)}</a></li>
      <li>Email: <a href="mailto:{E(ct["email"])}">{E(ct["email"])}</a></li>
      <li>{' · '.join(socials)}</li>
    </ul>
  </div>
  <div><h3 class="hours-h">Hours</h3>
    <table class="hours"><caption class="sr">Weekly hours</caption><tbody>{rows}</tbody></table>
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


def render_quote(c):
    q = c.get("quote_form") or {}
    if not q.get("enabled") or q.get("mode") == "none":
        return ""
    fields = q.get("fields") or list(FIELD_DEFS)
    rows = []
    for f in fields:
        label, ctl = FIELD_DEFS[f]
        req = ' <span class="req" aria-hidden="true">*</span>' if 'required' in ctl else ''
        rows.append(f'<label>{label}{req}{ctl}</label>')
    if q["mode"] == "formspree":
        form_open = f'<form id="quote-form" data-mode="formspree" method="POST" action="{E(q["endpoint"])}">'
        hint = "Sends straight to my inbox — no account or app needed."
    else:
        form_open = '<form id="quote-form" data-mode="mailto" method="post" action="#quote">'
        hint = "Tapping send opens your email app with everything filled in — just hit send."
    return f"""<section class="section quote" id="quote"><div class="wrap">
  <span class="eyebrow">Bridal &amp; events</span><h2>Request a quote</h2>
  <p class="lede">Weddings, bridal parties, proms and shoots are priced per event so I can plan travel and timing properly. Tell me the basics and I'll reply within a day.</p>
  {form_open}
    {''.join(rows)}
    <p class="hint">Required fields are marked <span class="req" aria-hidden="true">*</span><span class="sr">with an asterisk</span>. {hint}</p>
    <button class="btn btn-book" type="submit">Send quote request</button>
  </form>
</div></section>"""


def json_ld(c, og_abs):
    L, ct, seo = c["location"], c["contact"], c["seo"]
    day_map = dict(mon="Monday", tue="Tuesday", wed="Wednesday", thu="Thursday", fri="Friday", sat="Saturday", sun="Sunday")
    spec = []
    for d, txt in L["hours"].items():
        m = re.match(r"\s*(\d{1,2}(?::\d{2})?)\s*(AM|PM)\s*[–-]\s*(\d{1,2}(?::\d{2})?)\s*(AM|PM)", txt, re.I)
        if not m:
            continue  # "closed" / "by appointment" — no spec entry

        def to24(t, ap):
            hh, _, mm = t.partition(":")
            hh = int(hh) % 12 + (12 if ap.upper() == "PM" else 0)
            return f"{hh:02d}:{mm or '00'}"
        spec.append({"@type": "OpeningHoursSpecification", "dayOfWeek": day_map[d], "opens": to24(m[1], m[2]), "closes": to24(m[3], m[4])})
    same_as = [f"https://www.instagram.com/{ct['instagram']}/"]
    if ct.get("facebook_url"):
        same_as.append(ct["facebook_url"])
    biz = {
        "@type": seo.get("schema_type", "BeautySalon"),
        "@id": urljoin(seo["canonical_url"], "#business"),
        "name": c["identity"]["business_name"],
        "url": seo["canonical_url"],
        "image": og_abs,
        "telephone": ct["phone"],
        "email": ct["email"],
        "priceRange": seo.get("price_range", "$$"),
        "address": {"@type": "PostalAddress", "streetAddress": L["street"], "addressLocality": L["city"], "addressRegion": L["state"], "postalCode": L["zip"], "addressCountry": "US"},
        "openingHoursSpecification": spec,
        "sameAs": same_as,
        "founder": {"@id": urljoin(seo["canonical_url"], "#stylist")},
        "makesOffer": [{"@type": "Offer", "itemOffered": {"@type": "Service", "name": s["name"], "description": s["description"]},
                        **({"price": s["from_price"], "priceCurrency": "USD"} if s.get("from_price") is not None else {})} for s in c["services"]],
    }
    if L.get("geo"):
        biz["geo"] = {"@type": "GeoCoordinates", "latitude": L["geo"]["lat"], "longitude": L["geo"]["lng"]}
    person = {"@type": "Person", "@id": urljoin(seo["canonical_url"], "#stylist"), "name": c["identity"]["stylist_name"],
              "jobTitle": "Hairstylist & makeup artist", "worksFor": {"@id": biz["@id"]}, "sameAs": same_as}
    return json.dumps({"@context": "https://schema.org", "@graph": [biz, person]}, ensure_ascii=False, separators=(",", ":"))


def favicon_svg(letter, accent_ink):
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='14' fill='{accent_ink}'/>"
           f"<text x='32' y='42' font-family='Georgia,serif' font-size='34' text-anchor='middle' fill='%23fff'>{html.escape(letter)}</text></svg>")
    return svg.replace("#", "%23").replace("<", "%3C").replace(">", "%3E").replace('"', "'")


# ── assembly ───────────────────────────────────────────────────────────────
def build(content_path: Path, release: bool, inline_out: Path | None):
    errs, c = validate_content.validate(content_path, allow_placeholders=not release)
    if errs:
        print(f"{content_path.name} has {len(errs)} problem(s):\n" + "\n".join(errs))
        sys.exit(1)
    tpl = TEMPLATE.read_text(encoding="utf-8")
    manifest: dict[str, str] = {}
    sizes, og_rel = build_images(c, manifest)
    seo = c["seo"]
    canonical = seo["canonical_url"]
    og_abs = urljoin(canonical, og_rel or seo["og_image_path"])
    target = 'target="_blank" rel="noopener"'  # opens the vendor in a new tab on desktop; phones ignore _blank-in-same-app anyway
    pal = palette(c.get("theme"))

    src_epoch = int(os.environ.get("SOURCE_DATE_EPOCH") or max(p.stat().st_mtime for p in (TEMPLATE, content_path, Path(__file__))))
    build_date = time.strftime("%Y-%m-%d", time.gmtime(src_epoch))
    sha_in = hashlib.sha256(tpl.encode() + content_path.read_bytes() + Path(__file__).read_bytes()).hexdigest()[:12]

    nav = [("services", "Services"), ("gallery", "Work"), ("about", "About")]
    if c.get("reviews"):
        nav.append(("reviews", "Reviews"))
    nav.append(("where", "Find me"))
    if c.get("quote_form", {}).get("enabled") and c["quote_form"]["mode"] != "none":
        nav.append(("quote", "Bridal quotes"))
    footer_links = [f'<a href="#{i}">{t}</a>' for i, t in nav]

    wordmark = (f'<img src="{E(c["identity"]["logo_path"])}" alt="" height="34"> <span>{E(c["identity"]["wordmark_text"])}</span>'
                if c["identity"].get("logo_path") else E(c["identity"]["wordmark_text"]))
    credit = ('<span>site by <a href="https://github.com/casper3912" rel="noopener">Michael Martin</a></span>'
              if c["flags"].get("credit") else "")
    final_line = f"Online booking is open 24/7 — pick a time that works and I'll see you in {E(c['location']['city'])}."

    slots = {
        "SEO_TITLE": E(seo["title"]), "SEO_DESCRIPTION": E(seo["description"]), "CANONICAL": E(canonical),
        "OG_IMAGE_ABS": E(og_abs), "FAVICON_SVG": favicon_svg(c["identity"]["wordmark_text"][:1].upper(), pal["C_ACCENT_INK"]),
        "JSON_LD": json_ld(c, og_abs).replace("</", "<\\/"),
        "BUSINESS_NAME": E(c["identity"]["business_name"]), "STYLIST_NAME": E(c["identity"]["stylist_name"]),
        "WORDMARK": wordmark, "NAV_LINKS": "".join(f'<a href="#{i}">{t}</a>' for i, t in nav),
        "BOOKING_URL": E(c["booking"]["url"]), "BOOKING_TARGET": target, "PHONE_E164": E(c["contact"]["phone"]),
        "HERO": render_hero(c, sizes, target), "SERVICES": render_services(c, target), "GALLERY": render_gallery(c, sizes),
        "ABOUT": render_about(c, sizes), "REVIEWS": render_reviews(c), "WHERE": render_where(c), "QUOTE": render_quote(c),
        "FINAL_LINE": final_line, "CITY_STATE": f"{E(c['location']['city'])}, {E(c['location']['state'])}",
        "FOOTER_LINKS": " · ".join(footer_links), "CREDIT": credit,
        "BUILD_SHA": sha_in, "BUILD_DATE": build_date, "BUILD_YEAR": build_date[:4], "BUILD_MODE": "release" if release else "preview",
        "CONTENT_JSON": json.dumps(c, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"),
        "ACCENT_INK": pal["C_ACCENT_INK"], **pal,
    }
    out = tpl
    for k, v in slots.items():
        out = out.replace(f"__{k}__", v)
    out = "\n".join(line.rstrip() for line in out.split("\n"))  # no trailing whitespace (markup-lint), deterministic
    leftover = sorted(set(re.findall(r"__[A-Z_]{3,}__", out)))
    if leftover:
        sys.exit(f"unfilled template slots: {leftover}")

    (HERE / "index.html").write_text(out, encoding="utf-8", newline="\n")
    manifest["index.html"] = hashlib.sha256(out.encode("utf-8")).hexdigest()
    (HERE / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {urljoin(canonical, 'sitemap.xml')}\n", encoding="utf-8")
    (HERE / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f'  <url><loc>{E(canonical)}</loc><lastmod>{build_date}</lastmod></url>\n</urlset>\n', encoding="utf-8")
    for f in ("robots.txt", "sitemap.xml"):
        manifest[f] = hashlib.sha256((HERE / f).read_bytes()).hexdigest()

    html_bytes = len(out.encode("utf-8"))
    img_bytes = sum((IMG_OUT / Path(k).name).stat().st_size for k in manifest if k.startswith("img/"))
    summary = {"build_sha": sha_in, "build_date": build_date, "mode": slots["BUILD_MODE"], "index_bytes": html_bytes,
               "image_bytes_total": img_bytes, "images": {k: v for k, v in manifest.items() if k.startswith("img/")},
               "files": manifest}
    (HERE / "build-manifest.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if inline_out:
        inl = out
        for k in sorted({k for k in manifest if k.startswith("img/")}, key=len, reverse=True):
            data = (HERE / k).read_bytes()
            mime = "image/jpeg" if k.endswith(".jpg") else "image/webp"
            inl = inl.replace(k, f"data:{mime};base64," + base64.b64encode(data).decode())
        inl = inl.replace('<span class="badge" id="test-summary"', '<span class="badge" id="inline-note">emailable preview — images inlined</span> <span class="badge" id="test-summary"')
        inline_out.write_text(inl, encoding="utf-8", newline="\n")
        print(f"inline preview  {inline_out.name}: {len(inl.encode()):,} bytes (single file, images embedded)")

    print(f"built index.html: {html_bytes:,} bytes ({'OK' if html_bytes <= 120 * 1024 else 'OVER 120 KB BUDGET'}), sha256 {manifest['index.html'][:16]}…  build {sha_in} [{slots['BUILD_MODE']}]")
    print(f"images: {len(summary['images'])} files, {img_bytes:,} bytes total; largest {max((HERE / k).stat().st_size for k in summary['images']):,} bytes")
    if html_bytes > 120 * 1024:
        sys.exit(1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--content", default=None)
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--inline", default=None, help="also write a single-file preview with images inlined")
    a = ap.parse_args()
    cp = Path(a.content) if a.content else (HERE / "content.json" if (HERE / "content.json").exists() else HERE / "content.example.json")
    build(cp, a.release, Path(a.inline) if a.inline else None)
