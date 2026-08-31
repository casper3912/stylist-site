# Your website — the one-time questionnaire

Hi! This is everything I need to build your site. Answer what you can right in a text or email — bullet points are fine, no need to be polished. Anything you skip I'll leave off the site (nothing shows up half-filled). It usually takes people 20–30 minutes plus the time to dig up photos.

**What you're getting:** one fast, phone-first page with your services & prices, your photos, a bit about you, reviews, where to find you, your hours, and a big **Book** button that opens your booking app. Plus a short "how to change a price yourself" guide so you never have to wait on me for small edits.

**What's not included** (so there are no surprises): a blog, online shop, gift cards, a login area, or multiple stylists/locations. If you want any of those later, that's a separate conversation.

---

## 1. Your name & brand

1. Your name as you want it on the site:
2. Business name (if different from your name):
3. A one-line tagline, if you have one (under 80 characters — e.g. "Color specialist & bridal makeup, Avon IN"):
4. Do you have a logo file? (Send it if so. If not, I'll set your business name in a clean typeface — that's the default.)
5. Brand colors or fonts you already use on Instagram/cards? (If not, pick one: **rose-gold**, **sage**, or **charcoal** — or tell me "you pick".)

## 2. How people reach you

6. Phone number for the site (this is the number that gets tapped to call/text):
7. Email for the site:
8. Instagram handle:
9. Facebook page link (if any):
10. TikTok (if any):

## 3. Where you work & when

11. Do you work from a **salon**, a **suite** (e.g. Sola/Phenix), or **mobile / on-location** only?
12. Salon or suite building name (if any):
13. Street address to publish — if you rent a suite, it's fine to give just the building's address:
14. City / State / ZIP:
15. Parking or "how to find me" note (e.g. "Suite 12, enter through the side door"):
16. Hours, one line per day (write "closed" or "by appointment" where it applies):
    - Mon:
    - Tue:
    - Wed:
    - Thu:
    - Fri:
    - Sat:
    - Sun:

## 4. Booking

17. Which booking app do you use today? (Square, GlossGenius, Vagaro, Fresha, Booksy, something else, or **none yet**)
18. If you have one: paste your **booking link** here (the web address clients book at):
19. If you have none: read the one-page *Picking your booking tool* note I sent and tell me which one you'd like. I'll help you set it up.
20. Do you take a **deposit** or have a **cancellation policy** you want stated next to the Book button? Paste the wording you already use:

## 5. Services & prices

21. Fill in a row per service. "From $X" is fine. Leave price blank and write "consultation" if you quote it in person.

| Category (Hair / Makeup / Bridal) | Service name | Price (or "from $X" / "consultation") | Roughly how long | One-line description (optional) | Bookable online? (Y/N) |
|---|---|---|---|---|---|
| Hair | | | | | |
| Hair | | | | | |
| Hair | | | | | |
| Makeup | | | | | |
| Bridal | | | | | |

## 6. Makeup & bridal — how you quote it

22. Is makeup booked like a haircut (client picks a time slot), or do you **quote each event** (bridal parties, proms, photoshoots)? Or both?
23. For bridal parties: how do you price it — per person, a flat package, travel fee? A sentence is plenty.
24. Do you want a **"Request a quote"** form on the site for events? (It sends you an email with the event date, type, party size, and location. Default: yes.)

## 7. Photos

25. Send **8–15 photos** of your work — phone photos are fine, I'll resize and optimize them. Mix of hair, makeup, and bridal if you do all three. Before/afters are great.
26. Pick the **3 you're proudest of** — those go at the top.
27. One photo of **you** for the About section (optional but recommended).
28. ☐ **Please tick this:** *"Every photo I'm sending is my own work, and any client who's recognizable in it is OK with it being on my website."* (I have to ask — I don't publish photos without this.)

## 8. About you

29. Two or three sentences about you and what you love doing — the kind of thing you'd tell a new client in the chair:
30. Licenses, certifications, training worth naming (e.g. "Indiana licensed cosmetologist", brand certifications):
31. Years doing this:

## 9. Reviews

32. Paste 3–5 reviews from happy clients (Google, Facebook, texts you've saved — first name and last initial is how they'll appear, e.g. "Jessica L."):
33. OR tell me: "You can pull them from my Google / Facebook page" and I'll grab them and show you before publishing.

## 10. Your web address

34. Three domain name ideas, in order of preference (e.g. `hairbyjane.com`, `janedoebeauty.com`, `janedoeavon.com`). I'll check what's available. **You'll register it in your own name** (about $12/yr) so it's always yours.

## 11. Odds and ends

35. Do you want visitor statistics (how many people visit)? Default is **no** — it keeps the site faster and avoids cookie banners. Say yes if you want it.
36. Would you like a small "site by Michael Martin" line at the very bottom? Totally optional — say no and it won't be there.
37. Any deadline you're working toward (a wedding season, a promo)?
38. Anything else you want on the page that I haven't asked about?

---

*Michael's checklist — every question above maps to a `content.json` field; nothing is asked that the site doesn't use.*

| Q | content.json |
|---|---|
| 1–5 | `identity.*`, `theme.accent_preset`, `identity.logo_path` |
| 6–10 | `contact.*` |
| 11–16 | `location.*`, `location.hours` |
| 17–20 | `booking.*` |
| 21 | `services[]` |
| 22–24 | `services[].bookable`, `quote_form.*` |
| 25–28 | `gallery[]` (+ P10 consent), `about.portrait_path` |
| 29–31 | `about.*` |
| 32–33 | `reviews[]` |
| 34 | `seo.canonical_url`, CNAME |
| 35 | `flags.analytics` |
| 36 | `flags.credit` |
| 37–38 | scope conversation, not content |
