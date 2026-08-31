// Oracle L2 — Playwright/Chromium. What jsdom cannot see: layout, viewport, real network, axe.
// Pattern inherited from ai-productivity-evidence-graph/verify/verify-visual.js + dndAlignmentWebsite/tests/a11y.spec.ts.
const { chromium } = require('playwright');
const { AxeBuilder } = require('@axe-core/playwright');
const fs = require('fs');
const path = require('path');

const target = path.resolve(process.argv[2] || path.join(__dirname, '..', 'index.html'));
const FILE = 'file://' + target;
const SHOTS = path.join(__dirname, 'shots');
fs.mkdirSync(SHOTS, { recursive: true });

// Lazy-loaded images make full-page screenshots non-deterministic (found by visual-diff: two captures of the
// same build differed in one gallery tile). Scroll through the page and wait for every image to settle first.
async function settle(page) {
  await page.evaluate(async () => {
    for (let y = 0; y < document.body.scrollHeight; y += 400) { window.scrollTo({ top: y, behavior: 'instant' }); await new Promise(r => setTimeout(r, 40)); }
    window.scrollTo({ top: 0, behavior: 'instant' }); // the page uses scroll-behavior:smooth; a plain scrollTo animates
    // eager-load whatever lazy images are still pending, then wait (bounded) for them to settle
    [...document.images].forEach(i => { if (!i.complete) i.loading = 'eager'; });
    await Promise.race([
      Promise.all([...document.images].map(i => i.complete ? null : new Promise(r => { i.onload = i.onerror = r; }))),
      new Promise(r => setTimeout(r, 4000)),
    ]);
  });
  await page.waitForTimeout(150);
}
const results = [];
const t = (name, pass, detail = '') => { results.push({ name, pass, detail }); console.log((pass ? 'PASS' : 'FAIL') + '  ' + name + (pass ? '' : '   [' + detail + ']')); };

(async () => {
  const browser = await chromium.launch();
  const content = JSON.parse(/id="site-content">([\s\S]*?)<\/script>/.exec(fs.readFileSync(target, 'utf8'))[1].replace(/<\\\//g, '</'));

  // ── mobile 390 ──────────────────────────────────────────────────────────
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  const requests = [], pageErrors = [];
  page.on('request', r => requests.push(r.url()));
  page.on('pageerror', e => pageErrors.push(e.message));
  page.on('console', m => { if (m.type() === 'error') pageErrors.push(m.text()); });
  await page.goto(FILE, { waitUntil: 'load' });
  await page.waitForTimeout(600);

  t('M01 no page errors in Chromium (390px)', pageErrors.length === 0, pageErrors.join(' | '));
  const suite = await page.evaluate(() => window.__runTests());
  t('M02 embedded suite passes in Chromium', suite.passed === suite.total && !suite.errors.length, suite.passed + '/' + suite.total + ' ' + suite.errors.join());
  const leak = await page.evaluate(() => ({ y: window.scrollY, h: location.hash, lb: document.getElementById('lightbox').hidden }));
  t('M03 suite is hermetic: no scroll/hash leak, lightbox closed', leak.y < 2 && leak.h === '' && leak.lb, JSON.stringify(leak));

  // I3: zero third-party requests. Everything must be file:// (self) or data:.
  const foreign = requests.filter(u => !u.startsWith('file://') && !u.startsWith('data:'));
  t('M04 zero network requests to any host with all flags off (I3)', foreign.length === 0, foreign.slice(0, 3).join(' '));
  const allSelf = requests.filter(u => u.startsWith('file://')).every(u => u.startsWith('file://' + path.dirname(target)));
  t('M05 every file:// request stays inside the site directory (I2)', allSelf);

  // CTA above the fold at 390px: the hero primary button AND the sticky bar button must both be in-viewport.
  const cta = await page.evaluate(() => {
    const r = el => { const b = el.getBoundingClientRect(); return { top: b.top, bottom: b.bottom, h: innerHeight, w: b.width, hgt: b.height }; };
    return { primary: r(document.querySelector('a[data-cta="primary"]')), bar: r(document.querySelector('#bar a[data-cta]')) };
  });
  t('M06 primary Book CTA visible without scrolling at 390px', cta.primary.top >= 0 && cta.primary.bottom <= cta.primary.h, JSON.stringify(cta.primary));
  t('M07 sticky Book bar inside viewport at 390px', cta.bar.top >= 0 && cta.bar.bottom <= cta.bar.h);
  t('M08 tap targets ≥ 44px: all visible Book CTAs', (await page.$$eval('a[data-cta]', els => els.map(e => e.getBoundingClientRect().height).filter(h => h > 0))).every(h => h >= 44));
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  t('M09 no horizontal overflow at 390px', overflow <= 0, overflow + 'px');
  await page.screenshot({ path: path.join(SHOTS, '390-top.png') });
  await settle(page);
  await page.screenshot({ path: path.join(SHOTS, '390-full.png'), fullPage: true });

  // small phone (iPhone SE class): primary CTA must still clear the sticky bar without scrolling
  const se = await browser.newContext({ viewport: { width: 375, height: 667 }, isMobile: true, hasTouch: true });
  const pse = await se.newPage(); await pse.goto(FILE); await pse.waitForTimeout(300);
  const seBox = await pse.evaluate(() => { const b = document.querySelector('a[data-cta="primary"]').getBoundingClientRect(); const bar = document.getElementById('bar').getBoundingClientRect(); return { bottom: b.bottom, barTop: bar.top }; });
  t('M06b primary CTA above the sticky bar at 375×667', seBox.bottom <= seBox.barTop, JSON.stringify(seBox));
  await se.close();

  // lightbox real-browser: open, image displayed with real pixels, Escape closes
  await page.locator('.grid .tile').nth(2).scrollIntoViewIfNeeded();
  await page.locator('.grid .tile').nth(2).click();
  // CI runner caught a race here (ledger #19): measure only once the full-size image has actually decoded.
  await page.waitForFunction(() => { const i = document.getElementById('lightbox-img'); return i.complete && i.naturalWidth > 1; }, null, { timeout: 5000 });
  const lbBox = await page.locator('#lightbox-img').boundingBox();
  t('M10 lightbox renders the photo with nonzero box', !!lbBox && lbBox.width > 100 && lbBox.height > 100, JSON.stringify(lbBox));
  await page.screenshot({ path: path.join(SHOTS, '390-lightbox.png') });
  await page.keyboard.press('Escape');
  t('M11 Escape closes lightbox, focus back on tile', await page.evaluate(() => document.getElementById('lightbox').hidden && document.activeElement.classList.contains('tile')));

  // quote form → mailto. Headless Chromium aborts mailto: navigation with ERR_ABORTED and no observable
  // event, so we (a) fill the real controls, (b) read the href the handler builds, (c) click submit and confirm
  // the default #quote navigation was prevented (URL hash stays empty).
  await page.fill('#q-event_date', '2026-10-03');
  await page.selectOption('#q-event_type', 'Wedding');
  await page.fill('#q-party_size', '6');
  await page.fill('#q-location', 'Avon, IN');
  await page.fill('#q-message', 'hello');
  const mailto = await page.evaluate(() => window.__quoteHref && window.__quoteHref());
  const dec = mailto ? decodeURIComponent(mailto) : '';
  t('M12 quote form builds mailto: to contact.email with every field', !!mailto && mailto.startsWith('mailto:' + encodeURIComponent(content.contact.email)) && ['2026-10-03', 'Wedding', 'party size: 6', 'Avon, IN', 'message: hello'].every(s => dec.includes(s)), String(mailto).slice(0, 90));
  try { await Promise.race([page.click('#quote-form button[type=submit]'), page.waitForTimeout(800)]); } catch (e) {}
  t('M12b submit is intercepted (no #quote hash navigation)', !page.url().includes('#quote'), page.url());
  try { await page.goto(FILE, { waitUntil: 'load' }); } catch (e) { await page.waitForTimeout(300); await page.goto(FILE, { waitUntil: 'load' }); }

  // axe on mobile
  const axeM = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  const seriousM = axeM.violations.filter(v => v.impact === 'critical' || v.impact === 'serious');
  t('M13 axe: zero serious/critical violations (390px)', seriousM.length === 0, seriousM.map(v => v.id + ':' + v.nodes.length).join(' '));
  const allM = axeM.violations;
  if (allM.length) console.log('      axe minor/moderate: ' + allM.map(v => `${v.impact}:${v.id}(${v.nodes.length})`).join(' '));

  // reduced motion context
  const ctxRM = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
  const prm = await ctxRM.newPage(); await prm.goto(FILE); await prm.waitForTimeout(300);
  const trans = await prm.evaluate(() => getComputedStyle(document.querySelector('.grid .tile img')).transitionDuration);
  t('M14 prefers-reduced-motion: gallery hover transition disabled', trans === '0s', trans);
  await ctxRM.close();
  await ctx.close();

  // ── tablet 768 / desktop 1280 ───────────────────────────────────────────
  for (const w of [768, 1280]) {
    const c = await browser.newContext({ viewport: { width: w, height: 900 } });
    const p = await c.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
    await p.goto(FILE); await p.waitForTimeout(400);
    t(`D01 no page errors at ${w}px`, errs.length === 0, errs.join());
    const barHidden = await p.evaluate(() => getComputedStyle(document.getElementById('bar')).display === 'none');
    const navShown = await p.evaluate(() => getComputedStyle(document.querySelector('.nav')).display !== 'none');
    t(`D02 at ${w}px: mobile bar hidden, top nav shown`, barHidden && navShown);
    const heroCols = await p.evaluate(() => getComputedStyle(document.querySelector('.hero .wrap')).gridTemplateColumns.split(' ').length);
    t(`D03 at ${w}px: hero is two-column`, heroCols === 2, heroCols + ' cols');
    const ov = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    t(`D04 no horizontal overflow at ${w}px`, ov <= 0, ov + 'px');
    await p.screenshot({ path: path.join(SHOTS, `${w}-top.png`) });
    await settle(p);
    await p.screenshot({ path: path.join(SHOTS, `${w}-full.png`), fullPage: true });
    const hdr = await p.evaluate(() => ({ top: document.querySelector('.top').getBoundingClientRect().top, y: window.scrollY }));
    t(`D05b at ${w}px: sticky header sits at top after settle (mid-page header in *-full.png is a fullPage capture artifact, not layout)`, hdr.y === 0 && hdr.top === 0, JSON.stringify(hdr));
    if (w === 1280) { const a = await p.screenshot({ fullPage: true }); const b = await p.screenshot({ fullPage: true }); t('D06 full-page screenshot is deterministic after settle (two captures identical)', Buffer.compare(a, b) === 0); }
    if (w === 1280) {
      const axeD = await new AxeBuilder({ page: p }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
      const s = axeD.violations.filter(v => v.impact === 'critical' || v.impact === 'serious');
      t('D05 axe: zero serious/critical violations (1280px)', s.length === 0, s.map(v => v.id + ':' + v.nodes.length).join(' '));
    }
    await c.close();
  }
  await browser.close();
  const failed = results.filter(r => !r.pass);
  console.log('----'); console.log(`VISUAL: ${results.length - failed.length}/${results.length}`);
  console.log(failed.length ? 'VERDICT: FAILURES PRESENT' : 'VERDICT: ALL GREEN');
  process.exit(failed.length ? 1 : 0);
})().catch(e => { console.error('HARNESS ERROR', e); process.exit(1); });
