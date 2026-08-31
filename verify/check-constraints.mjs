#!/usr/bin/env node
/**
 * check-constraints.mjs — the handoff's hard_invariants as executable assertions.
 * Ported from dndAlignmentWebsite/tools/check-constraints.mjs (region-scoped forbid regexes,
 * so `var src = …` in JS is not mistaken for an external fetch).
 *
 * Usage: node verify/check-constraints.mjs [index.html]
 */
import { readFileSync, existsSync, readdirSync, statSync } from "node:fs";
import { join, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const target = process.argv[2] ? resolve(process.argv[2]) : join(ROOT, "index.html");
const html = readFileSync(target, "utf8");
const bytes = Buffer.byteLength(html);
const content = JSON.parse(/id="site-content">([\s\S]*?)<\/script>/.exec(html)[1].replace(/<\\\//g, "</"));

const blank = (s) => s.replace(/[^\n]/g, " ");
const between = (open, close, hay) => {
  const re = new RegExp(`(${open})([\\s\\S]*?)(${close})`, "gi");
  const inner = [];
  const stripped = hay.replace(re, (_m, a, body, b) => { inner.push(body); return a + blank(body) + b; });
  return { inner: inner.join("\n"), stripped };
};
const styleCut = between("<style[^>]*>", "</style>", html);
const scriptCut = between("<script[^>]*>", "</script>", html);
const css = styleCut.inner;
const js = between("<script>", "</script>", html).inner;              // executable JS only
const markup = between("<style[^>]*>", "</style>", scriptCut.stripped).stripped;

const failures = [], warnings = [], passes = [];
const check = (name, ok, detail = "") => ok ? passes.push(name) : failures.push(`${name}${detail ? " — " + detail : ""}`);
const forbid = (name, re, why, hay) => {
  const hits = [...hay.matchAll(re)];
  if (!hits.length) return passes.push(name);
  const where = hits.slice(0, 3).map((h) => `line ${hay.slice(0, h.index).split("\n").length}: ${JSON.stringify(h[0].slice(0, 60))}`);
  failures.push(`${name} — ${why}\n      ${where.join("\n      ")}${hits.length > 3 ? `\n      …and ${hits.length - 3} more` : ""}`);
};

/* I1 — nothing in the repo touches appointments or money */
forbid("I1 no payment/booking SDK tokens in JS", /\b(stripe|Stripe\(|square\.js|braintree|paypal\.com\/sdk|checkout\.js)\b/g, "site must not touch payments", js);
forbid("I1 no appointment state in JS", /\b(appointment[s]?\s*=|localStorage|sessionStorage|indexedDB)\b/g, "site holds no appointment/customer state", js);

/* I2 / I3 — single file, zero network with flags off */
const embed = content.booking.mode === "embed";
forbid("I2 no <link rel=stylesheet|preload|prefetch>", /<link\b[^>]*rel=["'](stylesheet|preload|prefetch|modulepreload|manifest)["']/gi, "would fetch at load", markup);
forbid("I2 no <script src>", /<script\b[^>]*\ssrc\s*=/gi, "external script", markup);
if (!embed) forbid("I3 no <iframe> with embed off", /<iframe\b/gi, "nested browsing context", markup);
forbid("I2 img src only img/ or data:", /<img\b[^>]*\ssrc\s*=\s*["'](?!img\/|data:)/gi, "images live in /img by relative path", markup);
forbid("I3 no @import / @font-face / remote url() in CSS", /@import\b|@font-face\b|(?<![\w-])url\(\s*['"]?(?!['"]?data:|['"]?img\/)/gi, "CSS-triggered fetch", css);
forbid("I3 no fetch/XHR/beacon/WebSocket in JS", /\b(fetch\s*\(|XMLHttpRequest|sendBeacon|EventSource|new\s+WebSocket|importScripts)\b/g, "runtime network access", js);
forbid("I3 no service worker", /serviceWorker\b|new\s+(Shared)?Worker\b/g, "workers load external scripts", js);
if (content.flags.analytics === "none") forbid("P2 no analytics with flags.analytics=none", /gtag\(|googletagmanager|plausible\.io|analytics\.js/gi, "analytics is opt-in", html);
if (!content.flags.instagram_embed) forbid("P3 no instagram embed.js with flag off", /instagram\.com\/embed\.js/gi, "opt-in only", html);

/* I4 — placeholder hygiene is release-gated */
const release = /data-build="release"/.test(html);
const ph = ["CLIENT_NAME", "CLIENT_BUSINESS", "hello@example.com", "example.com/book"].filter((p) => html.includes(p));
if (release) check("I4 release build has no placeholder text", ph.length === 0, ph.join(", "));
else check("I4 preview build is labelled as preview (badge logic present)", /PREVIEW/.test(html));

/* I5 — no EXIF in shipped images (byte-level: WebP EXIF chunk / JPEG APP1 Exif marker) */
const imgDir = join(dirname(target), "img");
if (existsSync(imgDir)) {
  const bad = [];
  let count = 0, largest = 0;
  for (const f of readdirSync(imgDir)) {
    const p = join(imgDir, f); const b = readFileSync(p); count++;
    largest = Math.max(largest, statSync(p).size);
    if (f.endsWith(".webp") && b.includes(Buffer.from("EXIF"))) bad.push(f + " (EXIF chunk)");
    if (f.endsWith(".jpg") && b.includes(Buffer.from("Exif\0\0"))) bad.push(f + " (APP1 Exif)");
    if (statSync(p).size > 200 * 1024) bad.push(f + " (>200 KB)");
  }
  check(`I5 no EXIF in any of ${count} shipped images; P7 each ≤ 200 KB (largest ${largest.toLocaleString()} B)`, bad.length === 0, bad.join(", "));
}

/* I6 — build identity is stamped and matches the manifest */
const manifestPath = join(dirname(target), "build-manifest.json");
if (existsSync(manifestPath)) {
  const m = JSON.parse(readFileSync(manifestPath, "utf8"));
  const stamped = /id="build-sha">([0-9a-f]{12})</.exec(html)?.[1];
  check("I6 colophon build sha equals manifest build_sha", stamped === m.build_sha, `${stamped} vs ${m.build_sha}`);
  const { createHash } = await import("node:crypto");
  if (target.endsWith("index.html")) check("I6 manifest index.html sha256 equals file on disk", m.files["index.html"] === createHash("sha256").update(html).digest("hex"));
}

/* I7 — every client-facing string came from content.json (spot check: prices) */
for (const s of content.services) check(`I7 service "${s.name}" rendered with its price_display`, html.includes(s.price_display));

/* P6 — one CTA */
const ctaHrefs = [...html.matchAll(/<a[^>]*data-cta="[^"]+"[^>]*href="([^"]+)"|<a[^>]*href="([^"]+)"[^>]*data-cta="/g)].map((m) => m[1] || m[2]);
check("P6 all data-cta anchors share booking.url", ctaHrefs.length >= 3 && ctaHrefs.every((h) => h === content.booking.url), JSON.stringify([...new Set(ctaHrefs)]));

/* P7 — size budget */
if (target.endsWith("preview.html")) passes.push(`P7 size budget waived for inline preview (${bytes.toLocaleString()} B)`);
else if (bytes > 120 * 1024) failures.push(`P7 index.html ${bytes} B exceeds 120 KB`);
else passes.push(`P7 index.html ${bytes.toLocaleString()} B (${(120 * 1024 - bytes).toLocaleString()} under budget)`);

/* self-test wiring */
check("self-test suite exposed as window.__runTests", /window\.__runTests\s*=/.test(js));
check("colophon badge + report present", /id="test-summary"/.test(html) && /id="test-report"/.test(html));
check("prefers-reduced-motion in CSS", (css.match(/prefers-reduced-motion/g) || []).length >= 2);

console.log(`constraints: ${target}  (${bytes.toLocaleString()} bytes)\n`);
console.log(`  ✓ ${passes.length} passing`);
for (const w of warnings) console.log(`  ⚠ ${w}`);
for (const f of failures) console.log(`  ✗ ${f}`);
if (failures.length) { console.log(`\n${failures.length} invariant(s) violated.`); process.exit(1); }
console.log("\nAll invariants hold.");
