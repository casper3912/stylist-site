"""Unit + property tests for validate_content.py — the gate the GitHub Action runs on every client edit.

The proposition under test: every rule in the handoff's validation_rules rejects exactly the inputs it
names, with a plain-language message that names the field, and accepts content.example.json.
"""
import copy
import json
import sys
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import validate_content as vc  # noqa: E402

EXAMPLE = json.loads((ROOT / "content.example.json").read_text(encoding="utf-8"))


def _write(tmp_path, content):
    p = tmp_path / "content.json"
    p.write_text(json.dumps(content), encoding="utf-8")
    return p


def _errs(tmp_path, content, **kw):
    errs, _ = vc.validate(_write(tmp_path, content), **kw)
    return errs


# ── the example is the contract ─────────────────────────────────────────────
def test_example_is_valid(tmp_path):
    assert _errs(tmp_path, EXAMPLE) == []


def test_example_fails_release_gate_on_placeholders(tmp_path):
    errs = _errs(tmp_path, EXAMPLE, allow_placeholders=False)
    assert len(errs) == 1 and "GATE-1" in errs[0] and "CLIENT_NAME" in errs[0]


# ── each handoff rule, one at a time ────────────────────────────────────────
def _mut(fn):
    c = copy.deepcopy(EXAMPLE)
    fn(c)
    return c


@pytest.mark.parametrize("mutate, needle", [
    (lambda c: c["gallery"].__delitem__(slice(5, None)), "gallery"),                       # < 6 items
    (lambda c: [g.__setitem__("featured", False) for g in c["gallery"]], "featured"),      # < 3 featured
    (lambda c: c["gallery"][0].__setitem__("alt", ""), "alt"),                             # empty alt (schema minLength)
    (lambda c: c["booking"].__setitem__("url", "http://example.com/book"), "booking.url"), # not https
    (lambda c: c["seo"].__setitem__("description", "too short"), "seo.description"),
    (lambda c: c["seo"].__setitem__("description", "x" * 156), "seo.description"),
    (lambda c: c["services"][0].update(from_price=None, price_display=None), "price_display"),
    (lambda c: c["contact"].__setitem__("phone", "(317) 555-0100"), "phone"),
    (lambda c: c["contact"].__setitem__("phone", "3175550100"), "phone"),
    (lambda c: c["identity"].__setitem__("tagline", "x" * 81), "tagline"),
    (lambda c: c["reviews"][0].__setitem__("author", "Jessica Lawrence"), "author"),
    (lambda c: c["reviews"][0].__setitem__("date", "May 2026"), "date"),
    (lambda c: c["location"].__setitem__("zip", "4612"), "zip"),
    (lambda c: c["location"].__setitem__("state", "Indiana"), "state"),
    (lambda c: c["location"]["hours"].__delitem__("sun"), "sun"),
    (lambda c: c.__setitem__("bogus_top_level", 1), "bogus_top_level"),
    (lambda c: c["identity"].__setitem__("typo_field", "x"), "typo_field"),
    (lambda c: c["booking"].update(mode="embed", embed_snippet=None), "embed_snippet"),
    (lambda c: c["quote_form"].update(mode="formspree", endpoint=None), "endpoint"),
    (lambda c: c["flags"].update(analytics="plausible", analytics_id=None), "analytics_id"),
    (lambda c: c["theme"].__setitem__("accent_preset", "neon"), "accent_preset"),
    (lambda c: c["gallery"][0].__setitem__("src", "../etc/passwd"), "src"),
])
def test_each_rule_rejects_and_names_the_field(tmp_path, mutate, needle):
    errs = _errs(tmp_path, _mut(mutate))
    assert errs, "expected at least one error"
    assert any(needle in e for e in errs), f"no error mentions {needle!r}: {errs}"


def test_email_format_is_checked(tmp_path):
    """FormatChecker must be wired: 'hello' is a string, only the format check rejects it."""
    c = _mut(lambda c: c["contact"].__setitem__("email", "not-an-email"))
    errs = _errs(tmp_path, c)
    assert any("contact.email" in e for e in errs), errs


def test_vendor_domain_message_names_expected_and_actual_host(tmp_path):
    c = _mut(lambda c: c["booking"].update(vendor="glossgenius", url="https://evil.example/book"))
    msg = [e for e in _errs(tmp_path, c) if "domain" in e][0]
    assert "glossgenius.com" in msg and "evil.example" in msg


def test_vendor_domain_rule(tmp_path):
    c = _mut(lambda c: c["booking"].update(vendor="square", url="https://evil.example/book"))
    errs = _errs(tmp_path, c)
    assert any("square" in e and "domain" in e for e in errs)
    ok = _mut(lambda c: c["booking"].update(vendor="square", url="https://book.squareup.com/appointments/abc"))
    assert _errs(tmp_path, ok) == []


def test_vendor_other_skips_domain_rule(tmp_path):
    c = _mut(lambda c: c["booking"].update(vendor="other", url="https://anything.example/x"))
    assert _errs(tmp_path, c) == []


def test_invalid_json_is_a_plain_sentence(tmp_path):
    p = tmp_path / "content.json"
    p.write_text('{"identity": {,}', encoding="utf-8")
    errs, content = vc.validate(p)
    assert content is None and len(errs) == 1
    assert "isn't valid JSON" in errs[0] and "line 1" in errs[0] and "comma" in errs[0]


def test_messages_are_plain_language(tmp_path):
    """No raw jsonschema jargon leaks: every message starts with a bullet and names a path."""
    c = _mut(lambda c: (c["identity"].__setitem__("tagline", "x" * 90), c["contact"].__setitem__("phone", "nope")))
    for e in _errs(tmp_path, c):
        assert e.startswith("  • ")
        assert "is not valid under" not in e and "does not match" not in e


def test_cli_exit_codes(tmp_path, capsys):
    assert vc.main(["validate_content.py", str(ROOT / "content.example.json")]) == 0
    assert vc.main(["validate_content.py", str(ROOT / "content.example.json"), "--no-placeholders"]) == 1
    assert vc.main(["validate_content.py"]) == 2
    bad = _write(tmp_path, _mut(lambda c: c["contact"].__setitem__("phone", "x")))
    assert vc.main(["validate_content.py", str(bad)]) == 1
    out = capsys.readouterr().out
    assert "problem(s)" in out and "phone" in out
    assert "usage" in out.lower() or "validate_content.py content.json" in out  # no-arg call printed the doc


def test_cli_quiet_suppresses_the_valid_line(capsys):
    assert vc.main(["validate_content.py", str(ROOT / "content.example.json"), "--quiet"]) == 0
    assert capsys.readouterr().out.strip() == ""
    assert vc.main(["validate_content.py", str(ROOT / "content.example.json")]) == 0
    assert capsys.readouterr().out.strip().endswith(": valid")


# ── properties ───────────────────────────────────────────────────────────────
@settings(max_examples=60, deadline=None)
@given(st.text(min_size=70, max_size=155, alphabet=st.characters(codec="utf-8")))
def test_any_description_in_range_passes(tmp_path_factory, desc):
    c = _mut(lambda c: c["seo"].__setitem__("description", desc))
    errs, _ = vc.validate(_write(tmp_path_factory.mktemp("d"), c))
    assert not any("seo.description" in e for e in errs)


@settings(max_examples=60, deadline=None)
@given(st.from_regex(r"\A\+[1-9][0-9]{7,14}\Z"))
def test_any_e164_phone_passes(tmp_path_factory, phone):
    c = _mut(lambda c: c["contact"].__setitem__("phone", phone))
    errs, _ = vc.validate(_write(tmp_path_factory.mktemp("p"), c))
    assert not any("phone" in e for e in errs)


@settings(max_examples=40, deadline=None)
@given(st.text(max_size=20).filter(lambda s: not __import__("re").fullmatch(r"\+[1-9][0-9]{7,14}", s)))
def test_any_non_e164_phone_fails(tmp_path_factory, phone):
    c = _mut(lambda c: c["contact"].__setitem__("phone", phone))
    errs, _ = vc.validate(_write(tmp_path_factory.mktemp("q"), c))
    assert any("phone" in e for e in errs)


@settings(max_examples=30, deadline=None)
@given(st.integers(min_value=0, max_value=5), st.integers(min_value=0, max_value=8))
def test_gallery_thresholds(tmp_path_factory, n_items_short, n_featured):
    """Fewer than 6 items → error; fewer than 3 featured → error; both thresholds independent."""
    c = copy.deepcopy(EXAMPLE)
    c["gallery"] = c["gallery"][:n_items_short] if n_items_short else c["gallery"][:6]
    for i, g in enumerate(c["gallery"]):
        g["featured"] = i < n_featured
    errs, _ = vc.validate(_write(tmp_path_factory.mktemp("g"), c))
    has_len_err = any("gallery" in e and "at least 6" in e for e in errs)
    has_feat_err = any("featured" in e for e in errs)
    assert has_len_err == (len(c["gallery"]) < 6)
    assert has_feat_err == (sum(g["featured"] for g in c["gallery"]) < 3)
