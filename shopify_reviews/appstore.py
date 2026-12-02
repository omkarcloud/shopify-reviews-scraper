"""Shopify App Store pages (apps.shopify.com) -> clean dicts.

Pure functions, no I/O. The pages are server-rendered HTML: an app's
reviews, an app's listing, and the app cards of a search, a category and
a developer page. Dates are read in English ("November 27, 2026"): the
store writes them in the language of the request's Accept-Language.

Fixtures (shopify_reviews/fixtures/appstore_*, captured 2026-11-28 and
2026-12-02).
"""
import html as html_lib
import json
import math
import re

from scraper_utils.dates import iso_date
from scraper_utils.links import with_params
from scraper_utils.text import clean, html_to_text
from scraper_utils.values import first_float, rating as _rating, to_int
from shopify_reviews.refs import APP_STORE, app_link, app_reviews_link, category_link, developer_link

REVIEWS_PER_PAGE = 10
CARDS_PER_PAGE = 24
NOT_FOUND_TITLE = "That page doesn’t exist"

_NOISE_RE = re.compile(r"<(svg|script|style)\b.*?</\1>", re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_STYLE_ATTR_RE = re.compile(r"""\s(?:class|style)=(?:"[^"]*"|'[^']*')""")
_ARROW_ATTR_RE = re.compile(r"""\s[a-zA-Z-]+=(?:"[^"]*-(?:>|&gt;)[^"]*"|'[^']*-(?:>|&gt;)[^']*')""")
_DATE_RE = r"[A-Z][a-z]+ \d{1,2}, \d{4}"


def _tidy(text):
    """The page without its icons, scripts and styles, whitespace collapsed."""
    text = _NOISE_RE.sub("", text or "")
    text = _ARROW_ATTR_RE.sub("", text)     # data-action="click->x#y": its ">" would end the tag for the patterns below
    text = _STYLE_ATTR_RE.sub("", text)     # every tag carries a long class list
    return re.sub(r"\s+", " ", text)


def _plain(fragment):
    """An HTML fragment -> one line of text; None for empty."""
    return clean(_TAG_RE.sub(" ", fragment)) if fragment else None


def _tokens(fragment):
    """The texts of a fragment, one per element."""
    return [t for t in (clean(x) for x in _TAG_RE.split(fragment or "")) if t]


def _number(text):
    """'50,942' / '(1,453)' -> int."""
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None


def _unescape(link):
    return html_lib.unescape(link) if link else None


def _without_tracking(link):
    """A link out of the App Store without the store's own tracking params."""
    if not link:
        return None
    return with_params(_unescape(link), utm_source=None, utm_medium=None, utm_campaign=None, _bt=None,
                       surface_detail=None, surface_type=None, surface_inter_position=None,
                       surface_intra_position=None, surface_version=None, search_id=None, ot=None, locale=None,
                       st_source=None)


def _merchants_think(region):
    """The "What merchants think" paragraph (the store's own summary of an app's reviews)."""
    i = region.find("What merchants think")
    j = region.find("</h5>", i)
    if i < 0 or j < 0:
        return None
    return next((t for t in _tokens(region[j:j + 4000])[:6] if len(t) > 80), None)


def is_not_found(text):
    """True for the App Store's own "Oh no! That page doesn't exist." page."""
    title = re.search(r"<title>([^<]*)", text or "")
    return bool(title and NOT_FOUND_TITLE in html_lib.unescape(title.group(1)))


# ---- an app's reviews ----------------------------------------------------------------

def _histogram(page, handle):
    counts = {int(stars): int(count) for count, stars in re.findall(
        r'aria-label="(\d+) total reviews"[^>]*href="/[^"/]+/reviews\?ratings%5B%5D=(\d)"', page)}
    return [{"rating": s, "count": counts.get(s, 0)} for s in (5, 4, 3, 2, 1)] if counts else None


def _review(block, handle):
    rid = re.search(r'data-review-content-id="(\d+)"', block)
    stars = re.search(r'aria-label="(\d) out of 5 stars"', block)
    body, _, reply = block.partition("data-merchant-review-reply")
    head = body.split("data-truncate-review")[0]
    date = re.search(_DATE_RE, _TAG_RE.sub(" ", head))
    edited = re.search(rf"Edited ({_DATE_RE})", _TAG_RE.sub(" ", head))
    text = re.search(r"data-truncate-content-copy[^>]*>(.*?)</div>", body, re.S)
    store = re.search(r'<span[^>]*title="([^"]*)"', body)
    facts = _tokens(body.split("data-review-share-link")[-1].split("</button>", 1)[-1])
    usage = next((f for f in facts if "using the app" in f), None)
    country = next((f for f in facts if f != usage), None)
    replied = re.search(rf"> ?([^<>]*?) replied ({_DATE_RE})", reply)
    reply_text = re.search(r"data-truncate-content-copy[^>]*>(.*?)</div>", reply, re.S)
    reply_id = re.search(r'data-reply-id="(\d+)"', reply)
    return {
        "id": rid.group(1) if rid else None,
        "link": f"{APP_STORE}/reviews/{rid.group(1)}" if rid else None,
        "rating": int(stars.group(1)) if stars else None,
        "text": html_to_text(text.group(1)) if text and _plain(text.group(1)) else None,
        "date": iso_date(date.group(0)) if date else None,
        "edited_date": iso_date(edited.group(1)) if edited else None,
        "store": {"name": clean(html_lib.unescape(store.group(1))) if store else None, "country": country},
        "time_using_app": usage.replace(" using the app", "") if usage else None,
        "reply": {"id": reply_id.group(1) if reply_id else None,
                  "author": clean(html_lib.unescape(replied.group(1))) if replied else None,
                  "date": iso_date(replied.group(2)) if replied else None,
                  "text": html_to_text(reply_text.group(1))} if reply_text and _plain(reply_text.group(1)) else None,
    }


def parse_app_reviews(text, handle, page=1):
    """An app's reviews page -> {app, reviews, pagination}. The count in the
    heading is every review of the app; a page filtered by stars tells its
    own length through its last page link."""
    tidy = _tidy(text)
    rows = [_review(b, handle) for b in re.split(r'(?=<div data-merchant-review="")', tidy)[1:]]
    name = re.search(r"<title>Reviews: (.*?) - ", tidy)
    icon = re.search(r'"image":\s*\[\s*"([^"]+)"', text or "")
    total = re.search(r"Reviews </span> <span[^>]*> \(([\d,]+)\)", tidy) or re.search(r"Reviews\s*\(([\d,]+)\)", _TAG_RE.sub("", tidy))
    average = re.search(r'Overall rating </div> <div[^>]*> <div[^>]*aria-label="([\d.]+) out of 5 stars"', tidy)
    pages = [int(p) for p in re.findall(r"reviews\?[^\"]*?page=(\d+)", html_lib.unescape(tidy))]
    merchants = _merchants_think(tidy)
    review_count = _number(total.group(1)) if total else (0 if not rows and page == 1 else None)
    histogram = _histogram(tidy, handle)
    last_page = max(pages) if pages else (1 if rows else 0)
    last_page = max(last_page, page) if rows else last_page
    return {
        "app": {
            "handle": handle,
            "name": clean(html_lib.unescape(name.group(1))) if name else None,
            "link": app_link(handle),
            "reviews_link": app_reviews_link(handle),
            "icon": icon.group(1) if icon else None,
            "average_rating": _rating(average.group(1)) if average else None,
            "review_count": review_count,
            "rating_histogram": histogram,
            "merchants_think": merchants,
        },
        "reviews": rows,
        "pagination": {"page": page, "items_per_page": REVIEWS_PER_PAGE, "total_pages": last_page,
                       "total_count": None, "has_next": bool(rows) and page < last_page},
    }


# ---- app cards: search, a category, a developer ----------------------------------------

# The badge's own button. A listing's "More apps like this" cards carry it without the
# `built-for-shopify-badge` marker the other pages put around it.
_BADGE_BUTTON_RE = re.compile(r"<button[^>]*>\s*<span>\s*<span[^>]*>\s*</span>\s*<span>\s*Built for Shopify\s*</span>")


def _card(block):
    def value(name):
        m = re.search(rf'data-app-card-{name}-value="([^"]*)"', block)
        return clean(html_lib.unescape(m.group(1))) if m else None

    handle = value("handle")
    stars = re.search(r"<span[^>]*> ?([\d.]+) <span[^>]*> ?out of 5 stars", block)
    count = re.search(r"(\d+) total reviews", block)
    # After the app's name: its rating and review count (when it has reviews), "•", the pricing line,
    # then the tagline.
    after = block.split("</a>", 1)[-1] if "</a>" in block else block
    lines = [t for t in _tokens(after.split("built-for-shopify-badge")[0])
             if t not in ("•", "out of 5 stars", "Ad") and "total reviews" not in t and not re.match(r"^[\d.(),]+$", t)]
    pricing = lines[0] if lines else None
    tagline = lines[1] if len(lines) > 1 else None
    return {
        "handle": handle,
        "name": value("name"),
        "link": app_link(handle) if handle else None,
        "icon": value("icon-url"),
        "tagline": tagline,
        "average_rating": _rating(stars.group(1)) if stars else None,
        "review_count": int(count.group(1)) if count else (0 if handle else None),
        "pricing": pricing,
        "is_built_for_shopify": "built-for-shopify-badge" in block or bool(_BADGE_BUTTON_RE.search(block)),
        "is_ad": bool(re.search(r'data-app-card-offer-token-value="[^"]+"', block)) or "surface_type=search_ad" in block,
    }


def parse_cards(text):
    """Every app card of a page or frame, ads included (is_ad), in page order."""
    tidy = _tidy(text)
    starts = [m.start() for m in re.finditer(r'data-controller="app-card"', tidy)]
    return [_card(tidy[a:b]) for a, b in zip(starts, starts[1:] + [len(tidy)])]


def parse_app_list(text, page=1, keep_ads=False):
    """A search frame or a category page -> {apps, pagination}. The store's
    own count ("7,467 apps") is the list's length; ads are left out of the
    rows unless `keep_ads`. None of `text` (a page past the end) is an
    empty page."""
    if not text:
        return {"apps": [], "pagination": {"page": page, "items_per_page": CARDS_PER_PAGE, "total_pages": None,
                                           "total_count": None, "has_next": False}}
    tidy = _tidy(text)
    cut = tidy.find("More apps like this")
    cards = parse_cards(tidy if cut < 0 else tidy[:cut])
    apps = [c for c in cards if keep_ads or not c["is_ad"]]
    total = re.search(r"([\d,]+) apps?\b", _TAG_RE.sub(" ", tidy))
    total_count = _number(total.group(1)) if total else None
    return {"apps": apps,
            "pagination": {"page": page, "items_per_page": CARDS_PER_PAGE,
                           "total_pages": math.ceil(total_count / CARDS_PER_PAGE) if total_count is not None else None,
                           "total_count": total_count,
                           "has_next": bool(apps) and total_count is not None and page * CARDS_PER_PAGE < total_count}}


def parse_category(text, slug):
    """A category page's own heading -> {slug, name, description, link, path}."""
    tidy = _tidy(text)
    title = re.search(r"<h1[^>]*>(.*?)</h1>", tidy, re.S)
    after = _tokens(tidy[title.end():title.end() + 3000]) if title else []
    description = next((t for t in after[:3] if not re.match(r"^[\d,]+ apps?$", t) and len(t) > 20), None)
    crumbs = re.findall(r'<a[^>]*href="(?:https://apps\.shopify\.com)?/categories/([a-z0-9-]+)(?:/all)?[?"][^>]*>\s*'
                        r'<span itemprop="name">([^<]+)</span>', tidy[:title.start()][-4000:] if title else "")
    path, seen = [], set()
    for s, n in crumbs:
        if slug.startswith(s) and s != slug and s not in seen:
            seen.add(s)
            path.append({"slug": s, "name": clean(html_lib.unescape(n))})
    return {"slug": slug, "name": _plain(title.group(1)) if title else None, "description": description,
            "link": category_link(slug), "path": sorted(path, key=lambda c: len(c["slug"]))}


def parse_developer(text, slug):
    """A developer's page -> {developer, apps}."""
    tidy = _tidy(text)
    title = re.search(r"<h1[^>]*>(.*?)</h1>", tidy, re.S)
    name = _plain(title.group(1)) if title else None
    cards = [c for c in parse_cards(tidy) if not c["is_ad"]]
    count = re.search(r"([\d,]+) apps?\b", _TAG_RE.sub(" ", tidy))
    return {"developer": {"slug": slug, "name": re.sub(r"^Apps by ", "", name) if name else None,
                          "link": developer_link(slug), "app_count": _number(count.group(1)) if count else len(cards)},
            "apps": cards}


def parse_suggestions(payload, query):
    """The search box's JSON -> {query, searches, apps, categories, features, guides}."""
    payload = payload if isinstance(payload, dict) else {}

    def rows(key, slug_after=None):
        out = []
        for item in payload.get(key) or []:
            if not isinstance(item, dict):
                continue
            link = _without_tracking(item.get("target"))
            row = {"name": clean(item.get("name")), "link": link}
            if slug_after and link and slug_after in link:
                row["slug"] = link.split(slug_after, 1)[1].split("/")[0].split("?")[0]
            out.append(row)
        return out

    apps = []
    for item in payload.get("apps") or []:
        if isinstance(item, dict):
            link = _without_tracking(item.get("target"))
            apps.append({"handle": link.rstrip("/").rsplit("/", 1)[-1] if link else None,
                         "name": clean(item.get("name")), "link": link, "icon": clean(item.get("icon_url") or item.get("icon"))})
    return {"query": query,
            "searches": [r["name"] for r in rows("searches") if r["name"]],
            "apps": apps,
            "categories": rows("taxonomy", "/categories/"),
            "features": rows("category_features", "/categories/"),
            "collections": rows("collections"),
            "guides": rows("guides")}


# ---- an app's listing ------------------------------------------------------------------

def _section(tidy, start, *ends):
    """The page from `start` to the first of `ends` (or 6,000 characters)."""
    i = tidy.find(start)
    if i < 0:
        return ""
    stops = [tidy.find(e, i + len(start)) for e in ends]
    stops = [s for s in stops if s > 0]
    return tidy[i:min(stops)] if stops else tidy[i:i + 6000]


def _plans(tidy, usd_rate, page_currency=None):
    plans = []
    for card in tidy.split('data-pricing-component-target="cardHeading"')[1:]:
        card = card.split('data-test-id="pricing-carousel-dots"')[0]
        name = re.search(r'data-test-id="name"[^>]*>(.*?)</p>', card, re.S)
        label = re.search(r'<h3[^>]*aria-label="([^"]*)"', card)
        label = html_lib.unescape(label.group(1)) if label else None
        currency = re.search(r'data-test-id="price-currency"[^>]*>\s*([A-Z]{3})', card)
        period = re.search(r"/ ?(month|year|one-time charge|\w+)\s*</span>", card)
        amount = first_float(label) if label and re.search(r"\d", label) else (0 if label and "free" in label.lower() else None)
        yearly = re.search(r'data-test-id="yearly-price"[^>]*>(.*?)</p>', card, re.S)
        features = re.search(r'data-test-id="features"[^>]*>(.*?)</ul>', card, re.S)
        trial = re.search(r"<p[^>]*>\s*(\d+)-day free trial\s*</p>", card)
        extra = re.search(r'data-test-id="(?:additional-charges|description|sub-heading)"[^>]*>(.*?)</p>', card, re.S)
        code = currency.group(1) if currency else (page_currency or ("USD" if amount is not None and not usd_rate else None))
        plans.append({
            "name": _plain(name.group(1)) if name else None,
            "price": amount,
            "currency": code,
            "price_usd": round(amount * usd_rate, 2) if amount and usd_rate and code != "USD" else
            (amount if code == "USD" or amount == 0 else None),
            "billing_period": period.group(1) if period and amount else None,
            "price_text": label,
            "yearly_price_text": _plain(yearly.group(1)) if yearly else None,
            "additional_charges": _plain(extra.group(1)) if extra else None,
            "free_trial_days": int(trial.group(1)) if trial else None,
            "features": _tokens(features.group(1)) if features else [],
        })
    return plans


def _categories(region):
    out = []
    for part in re.split(r'(?=<a[^>]*href="[^"]*/categories/[a-z0-9-]+/all\?(?![^"]*feature_handles))', region)[1:]:
        head = re.match(r'<a[^>]*href="[^"]*/categories/([a-z0-9-]+)/all[^"]*"[^>]*>(.*?)</a>', part, re.S)
        if not head:
            continue
        features = []
        for group, items in re.findall(r"<p[^>]*>\s*([^<]+?)\s*</p>\s*<ul[^>]*>(.*?)</ul>", part, re.S):
            for label in re.findall(r"<li[^>]*>(.*?)</li>", items, re.S):
                if _plain(label):
                    features.append({"group": clean(html_lib.unescape(group)), "name": _plain(label)})
        out.append({"slug": head.group(1), "name": _plain(head.group(2)), "link": category_link(head.group(1)),
                    "features": features})
    return out


def parse_app_details(text, handle, support_email=False):
    """An app's listing page -> everything a visitor reads on it. The
    support address sits in the page's markup and is shown to no visitor:
    it is returned only with `support_email` (a config switch)."""
    tidy = _tidy(text)
    data = {}
    for raw in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', text or "", re.S):
        try:
            found = json.loads(raw)
        except ValueError:
            continue
        if isinstance(found, dict) and found.get("@type") == "SoftwareApplication":
            data = found
    hero = _section(tidy, 'id="adp-hero"', "</section>")
    hero_words = _tokens(hero)
    name = _plain((re.search(r"<h1[^>]*>(.*?)</h1>", hero, re.S) or [None, None])[1]) or clean(data.get("name"))
    icon = re.search(r'<img[^>]*src="([^"]+)"', hero)
    pricing_line = re.search(r"<dt[^>]*>\s*Pricing\s*</dt>\s*<dd[^>]*>\s*<div[^>]*>(.*?)</div>", hero, re.S)
    developer = re.search(r'<a[^>]*href="[^"]*/partners/([a-z0-9_-]+)[^"]*"[^>]*>(.*?)</a>', hero, re.S) \
        or re.search(r'<a[^>]*href="[^"]*/partners/([a-z0-9_-]+)[^"]*"[^>]*>(.*?)</a>', tidy, re.S)
    demo = re.search(r'<a[^>]*href="([^"]+)"[^>]*>\s*View demo store', hero)
    award = hero_words.index("Build Award winner") if "Build Award winner" in hero_words else -1
    about = _section(tidy, 'id="app-details"', "<p> Languages </p>", "<p>Languages</p>", 'id="adp-pricing"')
    tagline = re.search(r"<h2[^>]*>(.*?)</h2>", about, re.S)
    description = re.search(r"</h2>\s*<p[^>]*>(.*?)</p>", about, re.S)
    highlights = re.search(r"<ul[^>]*>(.*?)</ul>", about.split("</h2>", 1)[-1], re.S)
    languages = re.search(r"<p[^>]*>\s*Languages\s*</p>\s*<div[^>]*>\s*<p[^>]*>(.*?)</p>", tidy, re.S)
    works_with = re.search(r"<p[^>]*>\s*Works with\s*</p>\s*<ul[^>]*>(.*?)</ul>", tidy, re.S)
    categories = _section(tidy, "<p> Categories </p>", 'data-pricing-component-target', 'id="adp-pricing"', 'id="adp-reviews"')
    rate = re.search(r"\(1 ([A-Z]{3}) = ([\d.]+) USD\)", tidy)
    usd_rate = float(rate.group(2)) if rate else None
    plans = _plans(_section(tidy, 'data-test-id="pricing-cards-track"', 'id="adp-reviews"', "<h2> Support </h2>") or "", usd_rate,
                   rate.group(1) if rate else None)
    billing_note = re.search(r"<p[^>]*>\s*((?:Recurring|All charges|One-time)[^<]{10,200})", tidy)
    reviews = _section(tidy, 'id="adp-reviews"', "<h2> Support </h2>", 'id="adp-developer"')
    support = _section(tidy, "<h2> Support </h2>", 'id="adp-permissions"', "More apps like this", "Featured in")
    email = re.search(r'data-developer-support-email="([^"]*)"', support)
    resources = _section(support, "<h3> Resources </h3>", "<h3> Developer </h3>")
    dev = _section(support, "<h3> Developer </h3>", "<p> Launched </p>")
    website = re.search(r'<a[^>]*href="([^"]+)"[^>]*>\s*Website\s*</a>', dev)
    address = re.search(r"<p[^>]*>(.*?)</p>", dev, re.S)
    launched = re.search(rf"<p[^>]*>\s*Launched\s*</p>\s*<p[^>]*>\s*({_DATE_RE})", support)
    changelog = re.search(r'<a[^>]*href="([^"]+)"[^>]*>\s*Changelog', support)
    access = _section(tidy, 'id="adp-permissions"', "</section>")
    similar = tidy.split("More apps like this", 1)[1] if "More apps like this" in tidy else ""
    images = []
    for src in re.findall(r'<img[^>]*src="([^"]*listing_images[^"]*(?:screenshot|promotional_image)[^"]*)"', tidy):
        link = with_params(_unescape(src), height=None, width=None)
        if link not in images:
            images.append(link)
    video = re.search(r'(?:data-video-url|<iframe[^>]*src)="([^"]*(?:youtube|vimeo)[^"]*)"', tidy)
    count = to_int((data.get("aggregateRating") or {}).get("ratingCount"))
    result = {
        "handle": handle,
        "name": name,
        "link": app_link(handle),
        "reviews_link": app_reviews_link(handle),
        "icon": _unescape(icon.group(1)) if icon else None,
        "tagline": _plain(tagline.group(1)) if tagline else None,
        "short_description": clean(data.get("description")),
        "description": _plain(description.group(1)) if description else None,
        "highlights": [_plain(x) for x in re.findall(r"<li[^>]*>(.*?)</li>", highlights.group(1), re.S) if _plain(x)]
        if highlights else [],
        "is_built_for_shopify": "Built for Shopify" in hero_words,
        "award": {"name": f"{hero_words[award - 1]} {hero_words[award]}".strip(),
                  "reason": hero_words[award + 1] if award + 1 < len(hero_words) else None} if award > 0 else None,
        "average_rating": _rating((data.get("aggregateRating") or {}).get("ratingValue")),
        "review_count": count if count is not None else 0,
        "rating_histogram": _histogram(reviews or tidy, handle),
        "merchants_think": _merchants_think(reviews or tidy),
        "pricing": {
            "summary": _plain(pricing_line.group(1)) if pricing_line else None,
            "currency": rate.group(1) if rate else next((p["currency"] for p in plans if p["currency"]), None),
            "usd_rate": usd_rate,
            "billing_note": clean(html_lib.unescape(billing_note.group(1))) if billing_note else None,
            "plans": plans,
        },
        "languages": [x.strip() for x in re.split(r",\s*(?:and\s+)?|\s+and\s+", _plain(languages.group(1)) or "") if x.strip()]
        if languages else [],
        "works_with": [_plain(x) for x in re.findall(r"<li[^>]*>(.*?)</li>", works_with.group(1), re.S) if _plain(x)]
        if works_with else [],
        "categories": _categories(categories),
        "images": images,
        "video": _unescape(video.group(1)) if video else None,
        "demo_store": _without_tracking(demo.group(1)) if demo else None,
        "launched_date": iso_date(launched.group(1)) if launched else None,
        "changelog": _without_tracking(changelog.group(1)) if changelog else None,
        "data_access": [t for t in _tokens(access.split("</h2>", 1)[-1])
                        if t.endswith(":") or t.startswith(("View ", "Edit ", "Manage "))][:40] if access else [],
        "developer": {
            "slug": developer.group(1) if developer else None,
            "name": _plain(developer.group(2)) if developer else clean(data.get("brand")),
            "link": developer_link(developer.group(1)) if developer else None,
            "address": _plain(address.group(1)) if address else None,
        },
        "resources": [{"name": _plain(n), "link": _without_tracking(u)}
                      for u, n in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', resources, re.S) if _plain(n)],
        "website": _without_tracking(website.group(1)) if website else None,
        "similar_apps": [c for c in parse_cards(similar) if not c["is_ad"]] if similar else [],
    }
    if support_email:
        result["support_email"] = clean(html_lib.unescape(email.group(1))) if email else None
    return result
