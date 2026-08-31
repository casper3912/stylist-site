#!/usr/bin/env bash
# Oracle L3 — Lighthouse mobile against a local static server (Lighthouse cannot audit file://).
# Thresholds from handoff P7 / WS7: Performance ≥ 90, Accessibility ≥ 95, Best Practices ≥ 90, SEO ≥ 90.
set -euo pipefail
cd "$(dirname "$0")/.."
PORT=${PORT:-8765}
python3 -m http.server "$PORT" --bind 127.0.0.1 >/dev/null 2>&1 & SRV=$!
trap 'kill $SRV 2>/dev/null || true' EXIT
sleep 1
CHROME_PATH=${CHROME_PATH:-$(node -e "console.log(require('playwright').chromium.executablePath())")} \
npx lighthouse "http://127.0.0.1:$PORT/index.html" --quiet --chrome-flags="--headless=new --no-sandbox" \
  --form-factor=mobile --screenEmulation.mobile --throttling-method=simulate \
  --only-categories=performance,accessibility,best-practices,seo \
  --output=json --output-path=verify/lighthouse-mobile.json
python3 - <<'PY'
import json, sys
r = json.load(open("verify/lighthouse-mobile.json"))
need = {"performance": 90, "accessibility": 95, "best-practices": 90, "seo": 90}
ok = True
for k, v in r["categories"].items():
    s = round(v["score"] * 100); flag = "PASS" if s >= need[k] else "FAIL"; ok &= s >= need[k]
    print(f"{flag}  lighthouse {k}: {s} (≥ {need[k]})")
a = r["audits"]; print(f"      LCP {a['largest-contentful-paint']['displayValue']} · CLS {a['cumulative-layout-shift']['displayValue']} · TBT {a['total-blocking-time']['displayValue']}")
print("VERDICT:", "ALL GREEN" if ok else "FAILURES PRESENT"); sys.exit(0 if ok else 1)
PY
