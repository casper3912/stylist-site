// Oracle L1 — jsdom. Runs the page's own embedded suite plus structural assertions the suite
// cannot make about itself. Pattern inherited from ai-productivity-evidence-graph/verify/verify.js.
const { JSDOM } = require('jsdom');
const fs = require('fs');
const path = require('path');
const target = process.argv[2] || path.join(__dirname, '..', 'index.html');
const html = fs.readFileSync(target, 'utf8');
const dom = new JSDOM(html, { runScripts: 'dangerously', pretendToBeVisual: true, url: 'file://' + path.resolve(target) });
const w = dom.window;
const pageErrors = [];
w.addEventListener('error', e => pageErrors.push(e.message));

setTimeout(() => {
  try {
    if (typeof w.__runTests !== 'function') { console.error('FAIL: __runTests not exposed'); process.exit(1); }
    const res = w.__runTests();
    for (const r of res.results) console.log((r.skipped ? 'SKIP' : r.pass ? 'PASS' : 'FAIL') + '  ' + r.name + (r.pass ? (r.detail && r.skipped ? '   [' + r.detail + ']' : '') : '   [' + r.detail + ']'));
    for (const e of res.errors) console.log('HARNESS ERROR ' + e);
    console.log('----'); console.log(`SUITE: ${res.passed}/${res.total} (${res.skipped} skipped)`);
    const doc = w.document;
    const content = JSON.parse(doc.getElementById('site-content').textContent);
    const bytes = Buffer.byteLength(html);
    const extra = [
      ['no page errors in jsdom', pageErrors.length === 0, pageErrors.join(' | ')],
      ['standalone: no <link rel=stylesheet>', doc.querySelectorAll('link[rel=stylesheet]').length === 0],
      ['standalone: no external <script src>', doc.querySelectorAll('script[src]').length === 0],
      ['standalone: no <iframe> unless booking.mode=embed', content.booking.mode === 'embed' || doc.querySelectorAll('iframe').length === 0],
      ['size budget: index.html ≤ 120 KB (P7)', target.endsWith('preview.html') || bytes <= 120 * 1024, bytes + ' bytes'],
      ['every img references img/ by relative path or data: (I2)', [...doc.querySelectorAll('img')].every(i => !i.getAttribute('src') || /^(img\/|data:)/.test(i.getAttribute('src')))],
      ['test badge reports PASS', /PASS/.test(doc.getElementById('test-summary').textContent)],
      ['badge says PREVIEW iff build mode is preview', (/PREVIEW/.test(doc.getElementById('test-summary').textContent)) === (doc.body.getAttribute('data-build') === 'preview')],
      ['gallery count matches content.json', doc.querySelectorAll('.grid .tile').length === content.gallery.length],
      ['services count matches content.json', doc.querySelectorAll('.svc li').length === content.services.length],
      ['reviews count matches content.json', doc.querySelectorAll('.quotes blockquote').length === (content.reviews || []).length],
      ['OG image is absolute and under canonical origin', (() => { const og = doc.querySelector('meta[property="og:image"]').content; return og.startsWith(content.seo.canonical_url); })()],
      ['robots.txt + sitemap.xml exist beside index.html', fs.existsSync(path.join(path.dirname(target), 'robots.txt')) && fs.existsSync(path.join(path.dirname(target), 'sitemap.xml'))],
    ];
    let ok = res.passed === res.total && !res.errors.length;
    for (const [n, p, d] of extra) { console.log((p ? 'PASS' : 'FAIL') + '  EXT ' + n + (p ? '' : '   [' + (d || '') + ']')); ok = ok && p; }
    console.log(ok ? 'VERDICT: ALL GREEN' : 'VERDICT: FAILURES PRESENT');
    process.exit(ok ? 0 : 1);
  } catch (e) { console.error('HARNESS ERROR:', e.stack); process.exit(1); }
}, 800);
