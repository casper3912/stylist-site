#!/usr/bin/env python3
"""validate_content.py — check content.json against content.schema.json plus the
cross-field rules from the handoff (artifact_schemas.content.json.validation_rules).

    python3 validate_content.py content.json            # exit 0 = valid
    python3 validate_content.py content.json --quiet

Errors are written in plain language on purpose: this runs in the GitHub Action
and the stylist will read them on her phone.
"""
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
SCHEMA = HERE / "content.schema.json"

# Domains each vendor actually hosts booking pages on. ASSUMED for booksy/fresha;
# square/glossgenius from vendor docs read 2026-08-31 (see docs/vendor-recommendation.md).
VENDOR_HOSTS = {
    "square": ("squareup.com", "square.site"),
    "glossgenius": ("glossgenius.com",),
    "fresha": ("fresha.com",),
    "vagaro": ("vagaro.com",),
    "booksy": ("booksy.com",),
    "other": None,
    "none": None,
}

PLACEHOLDERS = ["CLIENT_NAME", "CLIENT_BUSINESS", "hello@example.com", "example.com", "+13175550100", "(317) 555-0100"]


def friendly(err):
    """Turn a jsonschema error into a one-line sentence naming the field."""
    where = ".".join(str(p) for p in err.absolute_path) or "(top level)"
    msg = err.message
    if err.validator == "additionalProperties":
        msg = "there's a field here the site doesn't know about — check spelling: " + msg
    elif err.validator == "required":
        msg = "missing a required field: " + msg
    elif err.validator == "pattern":
        hints = {
            "phone": "phone must look like +13175550100 (country code, digits only)",
            "zip": "ZIP must be 5 digits",
            "state": "state must be the 2-letter code, e.g. IN",
            "author": "review author must be first name + last initial, e.g. Jessica L.",
            "date": "date must be YYYY-MM, e.g. 2026-05",
            "src": "image paths must look like img/name.webp",
        }
        last = str(err.absolute_path[-1]) if err.absolute_path else ""
        msg = hints.get(last, msg)
    elif err.validator == "minItems":
        msg = f"needs at least {err.validator_value} entries, has {len(err.instance)}"
    elif err.validator in ("maxLength", "minLength"):
        val = str(err.instance)
        short = val if len(val) <= 40 else val[:37] + "..."
        limit = err.validator_value
        msg = (f"'{short}' is too long — max {limit} characters, it's {len(val)}" if err.validator == "maxLength"
               else f"'{short}' is too short — needs at least {limit} characters")
    return f"  • {where}: {msg}"


def cross_field_rules(c, allow_placeholders):
    errs = []
    g = c.get("gallery", [])
    if sum(1 for x in g if x.get("featured")) < 3:
        errs.append("  • gallery: mark at least 3 photos as featured: true")
    # alt text (min 8 chars) and gallery length (min 6) are enforced by the schema.
    for i, s in enumerate(c.get("services", [])):
        if s.get("from_price") is None and not s.get("price_display"):
            errs.append(f"  • services[{i}] ({s.get('name')}): give a from_price or a price_display like 'consultation'")
    b = c.get("booking", {})
    if b.get("mode") == "link":  # https is enforced by the schema; the vendor domain is not
        u = urlparse(b.get("url", ""))
        hosts = VENDOR_HOSTS.get(b.get("vendor"))
        if hosts and not any(u.netloc == h or u.netloc.endswith("." + h) for h in hosts):
            errs.append(f"  • booking.url should be on the {b.get('vendor')} domain ({', '.join(hosts)}), got {u.netloc}")
    if b.get("mode") == "embed" and not b.get("embed_snippet"):
        errs.append("  • booking.mode is 'embed' but embed_snippet is empty — paste the vendor's embed code or switch mode to 'link'")
    # seo.description 70–155 and phone E.164 are enforced by the schema (minLength/maxLength, pattern).
    q = c.get("quote_form", {})
    if q.get("enabled") and q.get("mode") == "formspree" and not q.get("endpoint"):
        errs.append("  • quote_form.mode is 'formspree' but endpoint is empty")
    f = c.get("flags", {})
    if f.get("analytics", "none") != "none" and not f.get("analytics_id"):
        errs.append("  • flags.analytics is set but analytics_id is empty")
    if not allow_placeholders:
        blob = json.dumps(c)
        hits = [p for p in PLACEHOLDERS if p in blob]
        if hits:
            errs.append("  • placeholder text is still present: " + ", ".join(hits) + " (GATE-1: real content required)")
    return errs


def validate(path, allow_placeholders=True):
    import jsonschema

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    try:
        content = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"  • {path} isn't valid JSON: line {e.lineno}, column {e.colno} — {e.msg}. "
                "Usually a missing comma or quote mark near there."], None
    v = jsonschema.Draft7Validator(schema, format_checker=jsonschema.FormatChecker())
    errs = [friendly(e) for e in sorted(v.iter_errors(content), key=lambda e: list(e.absolute_path))]
    errs += cross_field_rules(content, allow_placeholders)
    return errs, content


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    quiet = "--quiet" in argv
    strict = "--no-placeholders" in argv
    path = argv[1]
    errs, _ = validate(path, allow_placeholders=not strict)
    if errs:
        print(f"content.json has {len(errs)} problem(s):")
        print("\n".join(errs))
        return 1
    if not quiet:
        print(f"{path}: valid")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
