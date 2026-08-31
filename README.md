# stylist-site

Single-file marketing site for a solo hairstylist + makeup artist, with a rented booking layer. Built from handoff `hairstylist-site-2026-08`. **Placeholder build — no real client content has entered this tree (GATE-1 not yet passed).**

## What's here

```
content.example.json   the only file the client ever edits (placeholders; becomes content.json at GATE-1)
content.schema.json    JSON Schema draft-07 for it
validate_content.py    schema + cross-field rules, plain-language errors
template.html          zero client text; CSS/JS/self-tests inline
build.py               template + content + img-src/ → index.html, img/*.webp, og.jpg, robots, sitemap, manifest
make_placeholders.py   synthetic photos so the pipeline runs before real ones arrive (two carry EXIF traps)
index.html + img/      the deployable site (57 KB HTML + 181 KB images)
preview.html           the same page with images inlined as data: URIs — one emailable file (~860 KB)
verify/                L0 check-constraints.mjs · L1 verify.js (jsdom) · L2 verify-visual.js (Playwright+axe) · L3 lighthouse.sh
docs/                  intake-form, vendor-recommendation, gbp-checklist, client-guide, oracle_gap_ledger
.github/workflows/     rebuild → verify all four layers → deploy to Pages, on every push to main
```

## Run it

```bash
pip install -r requirements.txt && npm ci && npx playwright install chromium
python3 make_placeholders.py          # once, until real photos land in img-src/
python3 build.py --inline preview.html
npm run verify                        # L0 → L1 → L2 → L3; exit 0 = all green
```

Release mode (`python3 build.py --release`) refuses any placeholder string and turns the colophon badge green; preview mode labels the badge **PREVIEW** so nobody mistakes it for a launch.

## Verification status (MEASURED, 2026-08-31, this container)

Second pass ran the owner's `personalAgentLoopTools` skills against the site (`verify/stylist-verify.json`, driven by his `flow` orchestrator): **16/16 steps pass** — validate → build → `agtest gate` (ruff + mypy + 66 pytest/hypothesis tests) → L0 → markup-lint → sandbox-probe → L1 → browser-oracle → L2 → a11y-audit → link-check (allow-fail until GATE-1) → Lighthouse → visual-diff (byte-identical to baseline) → secret-scan → bundle-verify. That pass found 9 more defects the house layers had missed (ledger #9–#17), all fixed. Mutation score on the validator: 63% (198/313, mutmut) — survivors are overwhelmingly message-wording mutants.

| Layer | What it certifies | Result |
|---|---|---|
| L0 check-constraints | hard_invariants I1–I7 as regexes over bytes + image files | 29/29 |
| L1 jsdom | embedded 42-test suite + 13 structural | 42/42 (1 skipped: placeholder gate, by design) + 13/13 |
| L2 Playwright | 390/375×667/768/1280 layout, CTA above fold, **zero network requests**, lightbox, mailto, axe ×2, reduced-motion, deterministic full-page capture | 26/26 |
| pytest + hypothesis | validator rules one by one, renderers/escaping, JSON-LD hours parser, EXIF/orientation/budget, whole-build determinism & gates | 66/66 |
| agentloop skills | markup-lint 0 problems · sandbox-probe 0 violations · a11y-audit 0 violations · secret-scan 0 · bundle-verify PASS · browser-oracle badge matched | all green |
| L3 Lighthouse mobile | Perf / A11y / Best-practices / SEO | **99 / 100 / 100 / 100** (LCP 1.2 s, CLS 0) |
| Determinism | two builds, identical inputs | identical `index.html` sha and manifest |
| EXIF | source with GPS + source with Orientation=6 | output: no EXIF, correctly rotated |

**Readability is a gated property** (from the owner's `code-readability-evidence` project): `verify/readability_surrogates_py.py` ports its Java surrogate checker to Python AST, the tier-1 refactor took wide-scope naming flags 35→0, max per-function vocabulary 103→50, nesting 5→3, def-use span −33% (McCabe, the negative control, +6%), and CI gates against `verify/readability-baseline.json`. The code-writing standard is the short lever list in `CONTRIBUTING.md`. Screenshots in `verify/shots/`. Gaps between layers are logged in `docs/oracle_gap_ledger.md` (17 entries, 2 found only by eye, 9 found only by the agentloop skills).

## Deviations from the handoff (all additive, all flagged)

- `identity.hero_lede` (optional, ≤160) — the About paragraph was too long for a hero lede on a 667px phone.
- `theme.accent_preset` ∈ {rose-gold, sage, charcoal} + `theme.accent_hex` override — build refuses a palette under 4.5:1.
- `flags.credit` (default **false**) — Q1 resolved: "site by" appears only when flagged.
- `seo.schema_type` ∈ {HairSalon, BeautySalon}, default **BeautySalon** (A6: makeup is co-primary; one type emitted, never both) and `seo.price_range`.
- `location.geo` optional lat/lng for JSON-LD.
- `og_image` is a 1200×630 **JPEG** generated from the first featured photo (OG scrapers don't all take WebP). `seo.og_image_path` is kept in the schema but the build's output wins.
- Booking links open in a new tab everywhere (`target=_blank rel=noopener`); the handoff's "same tab on mobile" would require UA sniffing, which is a worse trade than one extra tab.

## Claims register — drift found while re-verifying (SOURCED, checked 2026-08-31)

- **C3 is stale.** Fresha is no longer $0/mo for solos: **$19.95/mo "Independent"** plus the 20% (min $6) new-client marketplace fee. Vagaro is **$23.99/mo** (was ~$30). GlossGenius **$28/mo or $24/mo annual**; Square Appointments **$0** single-location. Sources in `docs/vendor-recommendation.md`.
- **A2 partially confirmed.** Square documents three integration paths (link, embed button, embed widget — the latter two paste HTML with a script). GlossGenius publishes a per-provider booking site and a help article titled "link your booking site to your personal website" whose metadata mentions iframe/popup. Link-out remains the default; embed stays opt-in and lazy.
- **A3 changed.** Meta restored **tokenless oEmbed on 2026-06-15** (single public posts, lower rate limits). Runtime embed still needs `instagram.com/embed.js`, so the self-hosted grid remains the default and the flag remains off.
- **A5 confirmed.** Formspree free tier: 50 submissions/month, 30-day history. Plain POST works; no script needed. `mailto` stays the default because it needs no account at all.
- **A6 resolved** as BeautySalon (both are `LocalBusiness` subtypes under HealthAndBeautyBusiness; choose by co-primary makeup).

## Reuse from prior projects (ASSESSED during the tooling review)

| Source | Reused | Left behind |
|---|---|---|
| `ai-productivity-evidence-graph` | `build.py` splice shape, `verify.js`/`verify-visual.js` harness shape, Action that rebuilds and diffs | D3 (not needed) |
| `dndAlignmentWebsite/tools/check-constraints.mjs` | region-scoped forbid-regex checker, ported as `verify/check-constraints.mjs` | equal-odds / QR oracles |
| `websiteRentals/pipeline/generator.py` | `escape`/`safe_url` idioms, schema-type selection, the Mystique Salon config as a copy reference | the generator itself: ships ads, tracking, cookie banner, service worker, booking iframes — incompatible with P2/P3 |
| `WebGenQA` | the config→generate→crawl→prove framing | bisimulation oracle: one lightbox is not enough state to justify it |

## Context from the originating post (no PII recorded)

The Facebook post is a two-sentence ask — hairstylist *and* makeup artist, Avon IN, wants to trade services — with half a dozen replies within twelve hours, two of them already posting mockup images. Two consequences baked in: `schema_type` defaults to **BeautySalon** (makeup is co-primary in her own words), and the differentiator is a working, verified preview rather than a mockup, which is what this repo is.

## Gates still ahead

GATE-1 real `content.json` + photos → GATE-2 client approves preview → GATE-3 DNS.

**Placeholder demo is live at https://casper3912.github.io/stylist-site/** (owner's account, preview mode, no client data — MEASURED 2026-08-31: served `index.html` sha256 equals `build-manifest.json`, badge reads `self-tests PASS 42/42 (1 skipped) · PREVIEW` in real Chrome on Windows). The client's own repo and domain remain gated as above.
