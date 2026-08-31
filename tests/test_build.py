"""Tests for build.py — the renderers, the palette guard, JSON-LD hours parsing, image hygiene,
and the whole-build invariants (determinism, size budget, placeholder gate).

Whole-build tests run the real build in the repo (it is what CI does); they are marked `slow`.
"""
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build as b  # noqa: E402

EXAMPLE = json.loads((ROOT / "content.example.json").read_text(encoding="utf-8"))
NO_SIZES: dict = {}


# ── palette / contrast ───────────────────────────────────────────────────────
def test_contrast_reference_values():
    assert round(b.contrast("#000000", "#FFFFFF"), 1) == 21.0
    assert round(b.contrast("#FFFFFF", "#FFFFFF"), 1) == 1.0
    assert b.contrast("#777777", "#FFFFFF") < 4.6  # the classic borderline grey


@pytest.mark.parametrize("preset", list(b.PRESETS))
def test_every_preset_meets_aa(preset):
    pal = b.palette({"accent_preset": preset})
    assert b.contrast(pal["C_ACCENT_INK"], pal["C_BG"]) >= 4.5
    assert b.contrast("#FFFFFF", pal["C_ACCENT_INK"]) >= 4.5
    assert b.contrast(pal["C_MUTED"], pal["C_BG"]) >= 4.5


def test_light_accent_override_is_refused():
    with pytest.raises(SystemExit) as e:
        b.palette({"accent_preset": "rose-gold", "accent_hex": "#FFCCCC"})
    assert "WCAG" in str(e.value)


@settings(max_examples=50, deadline=None)
@given(st.from_regex(r"\A#[0-9A-F]{6}\Z"))
def test_palette_never_returns_a_failing_accent(hexv):
    """Either the override is accepted (and passes AA) or the build exits — never a silent bad palette."""
    try:
        pal = b.palette({"accent_preset": "sage", "accent_hex": hexv})
    except SystemExit:
        assert b.contrast(hexv, b.PRESETS["sage"][0]) < 4.5 or b.contrast("#FFFFFF", hexv) < 4.5 or \
            b.contrast(hexv, b.PRESETS["sage"][7]) < 4.5
        return
    assert b.contrast(pal["C_ACCENT_INK"], pal["C_BG"]) >= 4.5 and b.contrast("#FFFFFF", pal["C_ACCENT_INK"]) >= 4.5


# ── renderers: escaping and content → DOM contracts ──────────────────────────
def test_escape_everything_user_supplied():
    c = copy.deepcopy(EXAMPLE)
    c["services"][0]["name"] = '<script>alert(1)</script> & "quotes"'
    c["about"]["headline"] = "<img src=x onerror=alert(1)>"
    c["reviews"][0]["quote"] = "</blockquote><b>x</b>"
    html = b.render_services(c, "") + b.render_about(c, NO_SIZES) + b.render_reviews(c)
    # Parse like a browser would: no <script>/<img> element and no on* attribute may come into existence.
    from html.parser import HTMLParser

    class Audit(HTMLParser):
        tags, attrs = [], []

        def handle_starttag(self, tag, attributes):
            self.tags.append(tag)
            self.attrs += [k for k, _ in attributes]
            if tag == "img":
                assert dict(attributes).get("src") != "x", "injected <img> came into existence"
    a = Audit()
    a.feed(html)
    assert "script" not in a.tags and "b" not in a.tags
    assert not any(k.startswith("on") for k in a.attrs)
    assert a.tags.count("blockquote") == len(EXAMPLE["reviews"])
    assert "&lt;script&gt;" in html and "&quot;quotes&quot;" in html


def test_services_group_order_and_links():
    html = b.render_services(EXAMPLE, 'target="_blank"')
    assert html.index("<h3>Hair</h3>") < html.index("<h3>Makeup</h3>") < html.index("<h3>Bridal</h3>")
    assert html.count("data-book") == sum(s["bookable"] for s in EXAMPLE["services"])
    assert html.count("data-quote") == sum(not s["bookable"] for s in EXAMPLE["services"])
    assert html.count(EXAMPLE["booking"]["url"]) == sum(s["bookable"] for s in EXAMPLE["services"])


def test_reviews_section_absent_when_empty():
    c = copy.deepcopy(EXAMPLE)
    c["reviews"] = []
    assert b.render_reviews(c) == ""


def test_quote_section_absent_when_disabled():
    c = copy.deepcopy(EXAMPLE)
    c["quote_form"]["enabled"] = False
    assert b.render_quote(c) == ""
    c["quote_form"].update(enabled=True, mode="none")
    assert b.render_quote(c) == ""


def test_quote_form_modes():
    mail = b.render_quote(EXAMPLE)
    assert 'data-mode="mailto"' in mail and 'action="#quote"' in mail
    c = copy.deepcopy(EXAMPLE)
    c["quote_form"].update(mode="formspree", endpoint="https://formspree.io/f/abc")
    fs = b.render_quote(c)
    assert 'data-mode="formspree"' in fs and 'action="https://formspree.io/f/abc"' in fs and 'method="POST"' in fs
    assert "<script" not in fs


def test_hours_rows_in_week_order_with_data_day():
    html = b.render_where(EXAMPLE)
    days = re.findall(r'<tr data-day="(\w+)">', html)
    assert days == ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    assert "closed" in html and "by appointment" in html


def test_phone_renders_non_breaking():
    html = b.render_where(EXAMPLE)
    assert "(317) 555‑" in html  # nbsp + non-breaking hyphen (markup-lint tel-non-breaking)
    assert 'href="tel:+13175550100"' in html


# ── JSON-LD ──────────────────────────────────────────────────────────────────
def test_json_ld_shape_and_hours():
    ld = json.loads(b.json_ld(EXAMPLE, "https://example.com/img/og.jpg"))
    biz, person = ld["@graph"]
    assert biz["@type"] == "BeautySalon" and person["@type"] == "Person"
    assert biz["telephone"] == EXAMPLE["contact"]["phone"]
    spec = {s["dayOfWeek"]: (s["opens"], s["closes"]) for s in biz["openingHoursSpecification"]}
    assert spec == {"Tuesday": ("10:00", "18:00"), "Wednesday": ("10:00", "18:00"), "Thursday": ("10:00", "19:00"),
                    "Friday": ("09:00", "17:00"), "Saturday": ("09:00", "15:00")}
    assert "Monday" not in spec and "Sunday" not in spec  # closed / by appointment → no spec entry
    assert person["worksFor"]["@id"] == biz["@id"] and biz["founder"]["@id"] == person["@id"]


@pytest.mark.parametrize("txt, expect", [
    ("9:00 AM – 5:00 PM", ("09:00", "17:00")),
    ("9 AM - 5 PM", ("09:00", "17:00")),
    ("12:00 PM – 8:30 PM", ("12:00", "20:30")),
    ("12:00 AM – 1:00 AM", ("00:00", "01:00")),
    ("closed", None),
    ("by appointment", None),
])
def test_hours_parser_edge_cases(txt, expect):
    c = copy.deepcopy(EXAMPLE)
    c["location"]["hours"]["mon"] = txt
    ld = json.loads(b.json_ld(c, "https://x/og.jpg"))
    spec = {s["dayOfWeek"]: (s["opens"], s["closes"]) for s in ld["@graph"][0]["openingHoursSpecification"]}
    assert spec.get("Monday") == expect


def test_json_ld_one_type_never_both():
    for t in ("HairSalon", "BeautySalon"):
        c = copy.deepcopy(EXAMPLE)
        c["seo"]["schema_type"] = t
        ld = b.json_ld(c, "https://x/og.jpg")
        assert ld.count('"@type":"HairSalon"') + ld.count('"@type":"BeautySalon"') == 1


# ── images (WS3 / I5) ────────────────────────────────────────────────────────
@pytest.fixture
def img_env(tmp_path, monkeypatch):
    src, out = tmp_path / "img-src", tmp_path / "img"
    src.mkdir()
    out.mkdir()
    monkeypatch.setattr(b, "IMG_SRC", src)
    monkeypatch.setattr(b, "IMG_OUT", out)
    return src, out


def _photo(path, size, orientation=None, gps=False):
    im = Image.new("RGB", size, (200, 120, 130))
    ex = Image.Exif()
    if orientation:
        ex[0x0112] = orientation
    if gps:
        g = ex.get_ifd(0x8825)
        g[1], g[2], g[3], g[4] = "N", (39.0, 45.0, 48.0), "W", (86.0, 23.0, 54.0)
    im.save(path, quality=90, exif=ex.tobytes())


def test_orientation_honored_then_stripped(img_env):
    src, out = img_env
    _photo(src / "p.jpg", (1500, 1200), orientation=6)
    outs = b.process_image(src / "p.jpg", "p", {}, {})
    assert outs[1600][1] == (1200, 1500)  # rotated to portrait
    assert not Image.open(out / "p.webp").getexif()


def test_gps_stripped(img_env):
    src, out = img_env
    _photo(src / "g.jpg", (800, 600), gps=True)
    assert dict(Image.open(src / "g.jpg").getexif().get_ifd(0x8825))  # trap is armed
    b.process_image(src / "g.jpg", "g", {}, {})
    data = (out / "g.webp").read_bytes()
    assert b"EXIF" not in data and not Image.open(out / "g.webp").getexif()


def test_two_sizes_and_budget(img_env):
    src, out = img_env
    _photo(src / "big.jpg", (4000, 3000))
    m = {}
    outs = b.process_image(src / "big.jpg", "big", m, {})
    assert outs[800][1][0] == 800 and outs[1600][1][0] == 1600
    for f in out.iterdir():
        assert f.stat().st_size <= b.MAX_BYTES
    assert set(m) == {"img/big.webp", "img/big-800.webp"}


def test_small_source_is_not_upscaled(img_env):
    src, _ = img_env
    _photo(src / "s.jpg", (600, 400))
    outs = b.process_image(src / "s.jpg", "s", {}, {})
    assert outs[1600][1] == (600, 400) and outs[800][1] == (600, 400)


def test_og_is_1200x630_jpeg_without_exif(img_env):
    src, out = img_env
    _photo(src / "hero.jpg", (1200, 1500), gps=True)
    rel = b.make_og("img/hero.webp", {})
    im = Image.open(out / "og.jpg")
    assert rel == "img/og.jpg" and im.size == (1200, 630) and im.format == "JPEG" and not im.getexif()


# ── whole build ──────────────────────────────────────────────────────────────
def _run(*args, env=None):
    e = dict(os.environ, SOURCE_DATE_EPOCH="1700000000")
    if env:
        e.update(env)
    return subprocess.run([sys.executable, str(ROOT / "build.py"), *args], cwd=ROOT, capture_output=True, text=True, env=e)


@pytest.mark.slow
def test_build_is_deterministic_and_within_budget():
    r1 = _run()
    assert r1.returncode == 0, r1.stdout + r1.stderr
    m1 = json.loads((ROOT / "build-manifest.json").read_text())
    h1 = hashlib.sha256((ROOT / "index.html").read_bytes()).hexdigest()
    r2 = _run()
    assert r2.returncode == 0
    m2 = json.loads((ROOT / "build-manifest.json").read_text())
    h2 = hashlib.sha256((ROOT / "index.html").read_bytes()).hexdigest()
    assert m1 == m2 and h1 == h2 == m1["files"]["index.html"]
    assert m1["index_bytes"] <= 120 * 1024
    assert all(v <= 200 * 1024 for v in (
        (ROOT / k).stat().st_size for k in m1["images"]))


@pytest.mark.slow
def test_release_build_refuses_placeholders():
    r = _run("--release")
    assert r.returncode == 1 and "GATE-1" in r.stdout


@pytest.mark.slow
def test_no_unfilled_slots_and_no_trailing_whitespace():
    assert _run().returncode == 0
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"__[A-Z_]{3,}__", html)
    assert not any(line != line.rstrip() for line in html.split("\n"))
    markup = re.sub(r"<script[\s\S]*?</script>", "", html)  # the JS suite mentions "<h1>" in a test name
    assert len(re.findall(r"<h1[\s>]", markup)) == 1


@pytest.mark.slow
def test_inline_preview_has_no_file_references():
    assert _run("--inline", "preview.html").returncode == 0
    prev = (ROOT / "preview.html").read_text(encoding="utf-8")
    assert 'src="img/' not in prev and "srcset=\"img/" not in prev
    assert "data:image/webp;base64," in prev and "emailable preview" in prev
