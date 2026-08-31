# Google Business Profile — setup checklist

*For Michael to walk the stylist through, phone in hand, ~30 minutes. The agent produced this list; it did not create or touch the listing (WS6).*

**Why this matters more than the website (INFERRED, A7):** when someone in Avon searches "hair stylist near me" or "bridal makeup Avon", Google shows the map pack — three business listings — above every website. A solo stylist with no listing is invisible there no matter how good her site is. The website's job in that funnel is to be the URL on the listing and to carry the structured data that confirms the same name, address and phone (NAP).

## Before you start

- [ ] Decide the **exact** business name, address and phone you'll use everywhere. It must match the website footer and `content.json` character for character (same suite number, same phone formatting isn't required, but same number is).
- [ ] Suite renters: Google allows a suite address. If she'd rather not publish it, choose **"I deliver goods and services to my customers"** and hide the address — but then the site's `content.json` should also drop the street (keep city).
- [ ] She needs a Google account she'll keep (not a shared salon one).

## Claim & verify (business.google.com)

- [ ] Sign in → "Manage now" → search the business name. If a listing already exists (old salon, previous owner), **claim it** rather than creating a duplicate.
- [ ] Business type: **Service** with a storefront address (suite) *or* service-area business (mobile).
- [ ] Primary category: **Hair salon**. Secondary categories: **Make-up artist**, and **Beauty salon** if she wants to appear for both.
- [ ] Verification: Google usually asks for a video walkthrough or a postcard now. Do whichever it offers; postcards take 5–14 days, so start this step first.

## Fill in the profile (this is the part most people skip)

- [ ] **Hours** — copy from `content.json` exactly. Mark "by appointment" days as open with the range she actually takes bookings, or closed; Google has no "by appointment" state.
- [ ] **Website** — the live URL from WS8.
- [ ] **Appointment link** — Google has a dedicated field ("Booking" / "Appointment links"). Paste `booking.url`. This is the highest-value field on the whole listing.
- [ ] **Phone** — same number as the site's tel: link.
- [ ] **Services** — add each service from `content.json` with its "from" price. Google shows these under the listing.
- [ ] **Description** (750 chars) — reuse `seo.description` plus the About paragraph.
- [ ] **Photos** — upload the same 8–15 gallery images (originals, not the WebP; Google re-encodes anyway), a logo/wordmark, and a "cover" photo. Listings with 10+ photos get noticeably more calls (SOURCED claim from Google's own GBP help; treat as directional).
- [ ] **Attributes** — "Women-owned", "Appointment required", "By appointment only" as applicable.
- [ ] **Products** — skip. Out of scope.

## Reviews

- [ ] In the profile dashboard → "Ask for reviews" → copy the short review link.
- [ ] Save it in her phone's notes; text it to every happy client for the first two months. The first 5–10 reviews are what move a new listing into the map pack.
- [ ] Any review she wants on the website goes into `content.json → reviews[]` with `"source": "google"` — first name and last initial only.

## After it's live

- [ ] Search the business name on Google in an incognito window; confirm the listing, the website link and the Book button all work on a phone.
- [ ] Run https://search.google.com/test/rich-results on the live URL — the JSON-LD `BeautySalon` + `Person` should show no errors. (Owner runs this post-deploy; it needs a public URL.)
- [ ] Check NAP consistency one last time: listing ↔ website footer ↔ Facebook page ↔ Instagram bio.
- [ ] Optional: add the site to Google Search Console (verify via the DNS record or an HTML file in the repo) so she can see which searches bring people in. Zero cost, zero scripts on the page.

## What the agent deliberately did not do

No listing was created, no account was made in anyone's name, and no review text was fabricated. Every item above is a step she performs in her own account.
