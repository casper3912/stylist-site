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
    where = ".".join(str(part) for part in err.absolute_path) or "(top level)"
    return f"  • {where}: {friendly_message(err)}"


PATTERN_HINTS = {
    "phone": "phone must look like +13175550100 (country code, digits only)",
    "zip": "ZIP must be 5 digits",
    "state": "state must be the 2-letter code, e.g. IN",
    "author": "review author must be first name + last initial, e.g. Jessica L.",
    "date": "date must be YYYY-MM, e.g. 2026-05",
    "src": "image paths must look like img/name.webp",
}


def friendly_message(err):
    """One flat early-return per validator kind (Ajami 2019: flat beats nested)."""
    if err.validator == "additionalProperties":
        return "there's a field here the site doesn't know about — check spelling: " + err.message
    if err.validator == "required":
        return "missing a required field: " + err.message
    if err.validator == "pattern":
        last_field = str(err.absolute_path[-1]) if err.absolute_path else ""
        return PATTERN_HINTS.get(last_field, err.message)
    if err.validator == "minItems":
        return f"needs at least {err.validator_value} entries, has {len(err.instance)}"
    if err.validator in ("maxLength", "minLength"):
        value = str(err.instance)
        shown = value if len(value) <= 40 else value[:37] + "..."
        if err.validator == "maxLength":
            return f"'{shown}' is too long — max {err.validator_value} characters, it's {len(value)}"
        return f"'{shown}' is too short — needs at least {err.validator_value} characters"
    return err.message


def cross_field_rules(content, allow_placeholders):
    problems = []
    gallery = content.get("gallery", [])
    if sum(1 for photo in gallery if photo.get("featured")) < 3:
        problems.append("  • gallery: mark at least 3 photos as featured: true")
    # alt text (min 8 chars) and gallery length (min 6) are enforced by the schema.
    for index, service in enumerate(content.get("services", [])):
        if service.get("from_price") is None and not service.get("price_display"):
            problems.append(f"  • services[{index}] ({service.get('name')}): give a from_price or a price_display like 'consultation'")
    booking = content.get("booking", {})
    if booking.get("mode") == "link":  # https is enforced by the schema; the vendor domain is not
        booking_url = urlparse(booking.get("url", ""))
        vendor_hosts = VENDOR_HOSTS.get(booking.get("vendor"))
        if vendor_hosts and not any(booking_url.netloc == host or booking_url.netloc.endswith("." + host) for host in vendor_hosts):
            problems.append(f"  • booking.url should be on the {booking.get('vendor')} domain ({', '.join(vendor_hosts)}), got {booking_url.netloc}")
    if booking.get("mode") == "embed" and not booking.get("embed_snippet"):
        problems.append("  • booking.mode is 'embed' but embed_snippet is empty — paste the vendor'service embed code or switch mode to 'link'")
    # seo.description 70–155 and phone E.164 are enforced by the schema (minLength/maxLength, pattern).
    quote_form = content.get("quote_form", {})
    if quote_form.get("enabled") and quote_form.get("mode") == "formspree" and not quote_form.get("endpoint"):
        problems.append("  • quote_form.mode is 'formspree' but endpoint is empty")
    flags = content.get("flags", {})
    if flags.get("analytics", "none") != "none" and not flags.get("analytics_id"):
        problems.append("  • flags.analytics is set but analytics_id is empty")
    if not allow_placeholders:
        serialized = json.dumps(content)
        leftover_placeholders = [p for p in PLACEHOLDERS if p in serialized]
        if leftover_placeholders:
            problems.append("  • placeholder text is still present: " + ", ".join(leftover_placeholders) + " (GATE-1: real content required)")
    return problems


def validate(path, allow_placeholders=True):
    import jsonschema

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    try:
        content = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"  • {path} isn't valid JSON: line {e.lineno}, column {e.colno} — {e.msg}. "
                "Usually a missing comma or quote mark near there."], None
    validator = jsonschema.Draft7Validator(schema, format_checker=jsonschema.FormatChecker())
    problems = [friendly(e) for e in sorted(validator.iter_errors(content), key=lambda e: list(e.absolute_path))]
    problems += cross_field_rules(content, allow_placeholders)
    return problems, content


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    quiet = "--quiet" in argv
    strict = "--no-placeholders" in argv
    path = argv[1]
    problems, _ = validate(path, allow_placeholders=not strict)
    if problems:
        print(f"content.json has {len(problems)} problem(s):")
        print("\n".join(problems))
        return 1
    if not quiet:
        print(f"{path}: valid")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
