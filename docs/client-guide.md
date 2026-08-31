# How to change your own website (no coding, phone is fine)

Your whole site is built from **one file called `content.json`**. Change a line in that file, save, and the site rebuilds itself and goes live in about two minutes. You never touch anything else.

> **The one rule:** only change the words *between the quote marks*. Don't delete commas, brackets, or the quote marks themselves. If you break something, the site won't go live with a broken version — it keeps the old one and shows you a plain-English error. Nothing you do here can take the site down.

---

## Open the file

1. Go to **github.com** and sign in.
2. Tap your repo (it's named after your site).
3. Tap **`content.json`**.
4. Tap the **pencil icon** (✏️, top right). On a phone, tap the **⋯** menu first, then **Edit in place**.

*[screenshot: repo page with content.json and pencil highlighted — Michael adds at handover]*

## Change a price

Find your service. It looks like this:

```
{ "category": "Hair", "name": "Women's cut & style", "from_price": 55, "price_display": "from $55", ...
```

- Change **both** numbers: `"from_price": 55` → `"from_price": 65` and `"price_display": "from $55"` → `"price_display": "from $65"`.
- `from_price` is the plain number Google reads. `price_display` is what people see, so it can say `"from $65"`, `"$65"`, `"consultation"`, or `"quoted"`.

## Change your hours

```
"hours": {
  "mon": "closed",
  "tue": "10:00 AM – 6:00 PM",
```

Change the text after the colon. Use `"closed"`, `"by appointment"`, or a range like `"9:00 AM – 3:00 PM"`. Keep the AM/PM — that's how Google learns your hours too.

## Change the booking link

Find `"booking"` near the top and change the `"url"` line:

```
"url": "https://book.squareup.com/appointments/your-link-here",
```

It has to start with `https://`. Every Book button on the site updates at once.

## Add a photo

1. On your phone, go back to the repo's main page and open the **`img-src`** folder.
2. Tap **Add file → Upload files**, pick the photo, tap **Commit changes**. Phone photos are fine — the site shrinks them and strips the location data automatically.
3. Back in `content.json`, find `"gallery"` and copy one existing line, then change it:

```
{ "src": "img/my-new-photo.webp", "alt": "Describe the photo in one line", "category": "hair", "featured": false },
```

- `src` is `img/` + your file's name with the ending changed to `.webp` (so `IMG_2041.jpg` → `img/IMG_2041.webp`; rename the file to something like `copper-balayage.jpg` first if you want a tidier name).
- `alt` is a one-line description — it's what screen readers and Google see. Required.
- `category` is `hair`, `makeup`, or `bridal`.
- `featured: true` makes it big and puts it near the top. Keep at least 3 featured.
- **Only upload photos of your own work, with the client's OK if they're recognizable.**

To remove a photo, delete its whole line (including the comma at the end) from `content.json`. You don't have to delete the file.

## Save

Scroll down, tap **Commit changes**. Leave the message as-is. Tap **Commit changes** again in the box that pops up.

## Did it work?

1. Tap the **Actions** tab. A yellow dot means it's building; a **green check** means it's live (about 2 minutes). Refresh your site.
2. A **red X** means something in `content.json` didn't check out. Tap it → tap the job → the error tells you which line, in plain words (e.g. *"services[3]: price_display is too long — max 30 characters"*). Fix that line, commit again. **The live site is unaffected until a build goes green.**

## Add a review

Under `"reviews"`, copy one line and edit it. Author is first name + last initial (`"Jessica L."`), date is `"2026-08"`, source is `"google"`, `"facebook"`, or `"client-supplied"`.

## Change the colors

Under `"theme"`, `"accent_preset"` can be `"rose-gold"`, `"sage"`, or `"charcoal"`.

---

**If anything else — a new section, a logo change, moving suites, switching booking apps — text Michael.** Those are five-minute jobs on my end and not worth you fighting with.
