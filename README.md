# 🚀 Shopify Reviews Scraper

Shopify Reviews Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Shopify reviews data for free.

## ✨ What Can I Get?

- ⭐ **Every product review of any Shopify store** on Judge.me (791K+ brands), Loox (130K+), Yotpo (35K+), Okendo (18K+) or Stamped — rating, title, text, photos, videos, verified badge, reviewer details & the store's reply
- 📊 **Rating summaries — rhode's 103,800+ reviews in one call** — average rating, star histogram, review topics, recommend & reply counts, reviewer demographics
- 💬 **51,000+ merchant reviews for Judge.me alone** — every review of any Shopify app: rating, text, store name, country, time using the app & the developer's reply
- 🧩 **Full listings of 16,000+ Shopify apps** — pricing plans, rating histogram, developer website & address, launch date, languages & integrations; search them or browse 444 review apps by category

## ⭐ Example: A Full Page of Shopify Product Reviews

```json
{
  "review_app": "okendo",
  "store": { "name": "rhode", "domain": "www.rhodeskin.com", "myshopify_domain": "rhodeskin.myshopify.com" },
  "product": { "id": "7646912708846", "name": "peptide lip treatment unscented", "link": "https://www.rhodeskin.com/products/peptide-lip-treatment" },
  "average_rating": 4.49,
  "review_count": 17826,
  "reviews": [
    {
      "id": "982a5c6a-2e81-480d-87bf-17cfcf99a931",
      "rating": 5,
      "title": "BEST THING TO EVER TOUCH MY LIPS",
      "text": "I will 100% recommend this product time after time I struggle with eczema and my lips tend to get soooo dry on…",
      "date": "2026-06-16T14:37:12Z",
      "is_verified_buyer": true,
      "is_recommended": true,
      "helpful_count": 4,
      "reviewer": { "name": "Monique E.", "attributes": [{ "name": "Age Range", "value": "25 - 34" }, { "name": "What is your skin type?", "value": "Combination" }] },
      "images": ["https://media-dynamic.okendo.io/images/c1425370-2bd7-4f51-9691-b5e1139324d4/613c997d-0a79-4d22-bcc2-9698c1f37f3c.jpg?d=3200x3200"],
      "answers": [{ "question": "How nourishing is this product?", "value": 5 }],
      "product": { "name": "peptide lip treatment watermelon slice", "link": "https://www.rhodeskin.com/products/peptide-lip-treatment-watermelon-slice" }
    },
    {
      "rating": 3,
      "title": "Lip treatment",
      "text": "A bit disappointing. Sticky, with unpleasant taste. Although indicated without scent, it has some strange taste and smell.",
      "reply": { "text": "Hi Maxim, thank you for taking the time to leave review! We appreciate…", "date": "2026-06-05T17:05:23Z", "author": "rhode" }
    }
  ]
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Shopify Reviews Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/shopify-reviews-scraper
cd shopify-reviews-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

No browser and no proxy needed: Shopify Reviews Scraper reads each store's review app (Judge.me, Okendo, Yotpo, Stamped or Loox) and the Shopify App Store over plain HTTP, and they all answer your own connection. Want a proxy anyway? Set `SHOPIFY_REVIEWS_PROXY=http://user:pass@host:port`.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/products/reviews?product=https://www.rhodeskin.com/products/peptide-lip-treatment"
```

```json
{
  "count": 17826,
  "per_page": 100,
  "total_pages": 179,
  "review_app": "okendo",
  "store": { "name": "rhode", "domain": "www.rhodeskin.com" },
  "product": { "id": "7646912708846", "name": "peptide lip treatment unscented" },
  "average_rating": 4.49,
  "review_count": 17826,
  "reviews": [
    {
      "id": "982a5c6a-2e81-480d-87bf-17cfcf99a931",
      "rating": 5,
      "title": "BEST THING TO EVER TOUCH MY LIPS",
      "text": "I will 100% recommend this product time after time I struggle with eczema and my lips tend…",
      "date": "2026-06-16T14:37:12Z",
      "is_verified_buyer": true,
      "reviewer": { "name": "Monique E.", "attributes": [{ "name": "Age Range", "value": "25 - 34" }] }
    }
  ]
}
```

All 10 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

10 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Product Reviews | `/products/reviews` | Every review of a product, whichever review app its store runs |
| Product Review Summary | `/products/summary` | Average, star histogram, topics and reviewer demographics |
| Store Reviews / Store Review Summary | `/stores/reviews`, `/stores/summary` | Every review of a store, each with its product, and its rating |
| App Reviews | `/apps/reviews` | Merchant reviews of any Shopify app, with the developer's reply |
| App Details | `/apps/details` | Pricing plans, rating, developer, website (website contacts: hosted only) |
| App Search Suggestions / Search Apps | `/apps/suggestions`, `/apps/search` | 16,000+ apps by keyword, category, feature and badge |
| Developer Apps | `/developers/apps` | Every app a developer lists, with rating and pricing |
| Category Apps | `/categories/apps` | The apps of any App Store category, 24 per page |

## 🔍 Exploring Parameters

The same API is published on RapidAPI, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Subscribe to the free plan](https://rapidapi.com/OmkarCloud/api/best-shopify-reviews-scraper-free-1000-calls/pricing) — 1,000 calls/month, no credit card.
2. [Try the endpoints in the playground](https://rapidapi.com/OmkarCloud/api/best-shopify-reviews-scraper-free-1000-calls/playground) — every param is pre-filled, so you see real data in one click.
3. Copy the generated code and replace `https://best-shopify-reviews-scraper-free-1000-calls.p.rapidapi.com` with `http://localhost:8000`. It will now run against your local API.

```python
import requests

# generated by the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/products/reviews",
    params={"product": "https://www.rhodeskin.com/products/peptide-lip-treatment"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Shopify Reviews Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/shopify-reviews-scraper-github-whatsapp)

[![Ask Us by Email about Shopify Reviews Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Shopify%20Reviews%20Scraper%20API&body=I%20need%20help%20using%20the%20Shopify%20Reviews%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/shopify-reviews-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/shopify-reviews-scraper)
