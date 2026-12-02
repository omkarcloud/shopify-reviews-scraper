"""Raw answers of a Shopify store and its review app -> clean dicts.

Pure functions, no I/O. Every review, whichever app served it, comes out
in one shape (review()), every summary in another (summary()).

Fixtures (shopify_reviews/fixtures/, captured 2026-11-28 and 2026-12-02):
store product pages of six stores, and for each of Judge.me, Okendo,
Yotpo, Stamped and Loox a product's reviews, a store's reviews, a
summary, an empty answer and a not-found answer.
"""
import html as html_lib
import re

from scraper_utils.dates import epoch_utc, iso_utc
from scraper_utils.text import clean, html_to_text, multiline
from scraper_utils.values import as_dict, as_list, g, rating as _rating, to_int
from shopify_reviews.refs import JUDGE_ME, LOOX, OKENDO, STAMPED, YOTPO

STAMPED_PHOTOS = "https://cdn.stamped.io/uploads/photos/"
STAMPED_VIDEOS = "https://cdn1.stamped.io/uploads/videos/"


# ---- small helpers -----------------------------------------------------------------

def _utc(value):
    """A timestamp as the apps write it -> 'YYYY-MM-DDTHH:MM:SSZ' (UTC)."""
    if isinstance(value, str) and value.endswith(" UTC"):
        value = value[:-4].strip().replace(" ", "T") + "Z"
    return iso_utc(value)


_WHOLE_ENTITY_RE = re.compile(r"&(?:#[0-9]+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);")


def _link(value):
    """A link with its scheme ('//cdn…' -> 'https://cdn…'); None for empty.
    Only an entity written out whole is unescaped ('&amp;'): html.unescape
    also reads the start of a query param as one ('&currency=USD' ->
    '¤cy=USD', '&region=' -> '®ion=')."""
    if isinstance(value, str):
        value = _WHOLE_ENTITY_RE.sub(lambda m: html_lib.unescape(m.group(0)), value)
        value = " ".join(value.replace("\xa0", " ").split())
    else:
        value = clean(value)
    if not value:
        return None
    return "https:" + value if value.startswith("//") else value


def _text(value):
    """A review text that may carry HTML -> plain text with its line breaks."""
    if not isinstance(value, str) or not value.strip():
        return None
    return html_to_text(value) if "<" in value else multiline(value)


def review(**fields):
    """One review in the shape every app's reviews come out in. Keys the
    app does not give stay None (lists stay empty)."""
    reviewer = fields.get("reviewer") or {}
    return {
        "id": fields.get("id"),
        "rating": fields.get("rating"),
        "title": fields.get("title"),
        "text": fields.get("text"),
        "date": fields.get("date"),
        "language": fields.get("language"),
        "is_verified_buyer": fields.get("is_verified_buyer"),
        "is_recommended": fields.get("is_recommended"),
        "is_incentivized": fields.get("is_incentivized"),
        "is_featured": fields.get("is_featured"),
        "helpful_count": fields.get("helpful_count"),
        "unhelpful_count": fields.get("unhelpful_count"),
        "source": fields.get("source"),
        "reviewer": {
            "name": reviewer.get("name"),
            "location": reviewer.get("location"),
            "country_code": reviewer.get("country_code"),
            "avatar": reviewer.get("avatar"),
            "attributes": reviewer.get("attributes") or [],
        },
        "images": fields.get("images") or [],
        "videos": fields.get("videos") or [],
        "answers": fields.get("answers") or [],
        "reply": fields.get("reply"),
        "product": fields.get("product"),
    }


def _product(id=None, name=None, link=None, handle=None, variant=None, image=None):
    if not any((id, name, link, handle, variant)):
        return None
    return {"id": str(id) if id is not None else None, "name": name, "link": link, "handle": handle,
            "variant": variant, "image": image}


def _reply(text, date=None, author=None):
    text = _text(text)
    return {"text": text, "date": _utc(date), "author": clean(author)} if text else None


def _histogram(counts):
    """{stars: count} -> [{rating: 5, count: n} ... {rating: 1, count: n}]; None when there is none."""
    if not counts:
        return None
    return [{"rating": stars, "count": to_int(counts.get(stars)) or 0} for stars in (5, 4, 3, 2, 1)]


def summary(**fields):
    """A product's or store's review summary, the same keys for every app."""
    return {
        "average_rating": fields.get("average_rating"),
        "review_count": fields.get("review_count"),
        "rating_histogram": fields.get("rating_histogram"),
        "recommended_count": fields.get("recommended_count"),
        "media_count": fields.get("media_count"),
        "question_count": fields.get("question_count"),
        "reply_count": fields.get("reply_count"),
        "store_review_count": fields.get("store_review_count"),
        "product_review_count": fields.get("product_review_count"),
        "ai_summary": fields.get("ai_summary"),
        "topics": fields.get("topics") or [],
        "attribute_ratings": fields.get("attribute_ratings") or [],
        "reviewer_attributes": fields.get("reviewer_attributes") or [],
        "reviewer_countries": fields.get("reviewer_countries") or [],
    }


# ---- the store's page: which app, which ids ------------------------------------------

_MYSHOPIFY_RE = re.compile(r"\b([a-z0-9][a-z0-9-]*\.myshopify\.com)\b")
_SHOP_RE = re.compile(r"""Shopify\.shop\s*=\s*["']([a-z0-9][a-z0-9-]*\.myshopify\.com)["']""")
# The shop Judge.me itself names on the page: a headless storefront may also mention a dev store's domain.
_JDGM_SHOP_RE = re.compile(r"""jdgm\.SHOP_DOMAIN\s*=\s*["']([a-z0-9][a-z0-9-]*\.myshopify\.com)["']""")
_PRODUCT_LINK_RE = re.compile(r"""href=["'](?:https?://[^/"']+)?/(?:[a-z]{2}(?:-[a-z]{2})?/)?products/([^/?#"']+)(?=[/?#"'])""", re.I)
_PRODUCT_ID_RES = (
    re.compile(r'"rid":\s*(\d{6,})'),
    re.compile(r'"product":\s*\{\s*"id":\s*(\d{6,})'),
    re.compile(r"gid://shopify/Product/(\d{6,})"),
    re.compile(r"""product[_-]?id["']?\s*[:=]\s*["']?(\d{9,})""", re.I),
)
_PAGE_TYPE_RE = re.compile(r'"pageType":\s*"([a-z_]+)"')
_YOTPO_RES = (
    re.compile(r"staticw2\.yotpo\.com\\?/([A-Za-z0-9]{35,45})\\?/"),
    re.compile(r"cdn-widgetsrepository\.yotpo\.com\\?/v1\\?/loader\\?/([A-Za-z0-9]{35,45})"),
    re.compile(r"""(?:app_?[kK]ey|yotpo_?[sS]tore_?[iI]d)["']?\s*[:=]\s*\\?["']([A-Za-z0-9]{40})\\?["']"""),
)
_STAMPED_RE = re.compile(r"(pubkey-[A-Za-z0-9]{20,})")
_LOOX_RE = re.compile(r"loox\.io\\?/widget\\?/([A-Za-z0-9_-]{6,})\\?/")
_OKENDO_RES = (
    re.compile(r'subscriberId\\?"?\s*:\s*\\?"([0-9a-f]{8}-[0-9a-f-]{27})'),
    re.compile(r"okendo\.io\\?/v1\\?/stores\\?/([0-9a-f]{8}-[0-9a-f-]{27})"),
    re.compile(r"""oke-reviews-subscriber-id=["']([0-9a-f]{8}-[0-9a-f-]{27})"""),
)
_JUDGE_ME_RE = re.compile(r"jdgm\.|judge\.me|jdgm-", re.I)
_JUDGE_ME_TOKEN_RE = re.compile(r"""jdgm\.PUBLIC_TOKEN\s*=\s*["']([^"']+)["']|public_token=([A-Za-z0-9_-]{10,})""")
# A meta tag's attributes come in either order and either quote (Brooklinen writes `content='Brooklinen'`).
_SHOP_NAME_RES = (
    re.compile(r"""<meta[^>]+property=["']og:site_name["'][^>]+content=(?:"([^"]*)"|'([^']*)')"""),
    re.compile(r"""<meta[^>]+content=(?:"([^"]*)"|'([^']*)')[^>]+property=["']og:site_name["']"""),
    re.compile(r'"shop_name"\s*:\s*"([^"]+)"'),
)
_OG_TITLE_RES = (
    re.compile(r"""<meta[^>]+property=["']og:title["'][^>]+content=(?:"([^"]*)"|'([^']*)')"""),
    re.compile(r"""<meta[^>]+content=(?:"([^"]*)"|'([^']*)')[^>]+property=["']og:title["']"""),
)


def _first(patterns, text):
    for pattern in patterns:
        m = pattern.search(text)
        if m:
            return next((x for x in m.groups() if x), None)
    return None


def parse_store_page(text):
    """A store page's HTML -> what it says about the store and its review app:
    {myshopify_domain, product_id, name, product_name, apps: {app: its ids}}.
    `apps` lists only the apps whose public id (or, for Judge.me, whose
    widget) is on the page; a page can name several, in the order tried."""
    text = text or ""
    shop = _first((_JDGM_SHOP_RE, _SHOP_RE), text) or _first((_MYSHOPIFY_RE,), text)
    apps = {}
    okendo = _first(_OKENDO_RES, text)
    if okendo:
        apps[OKENDO] = {"subscriber_id": okendo}
    yotpo = _first(_YOTPO_RES, text)
    if yotpo:
        apps[YOTPO] = {"app_key": yotpo}
    stamped = _first((_STAMPED_RE,), text)
    if stamped and shop:
        apps[STAMPED] = {"api_key": stamped, "store_url": shop}
    loox = _first((_LOOX_RE,), text)
    if loox:
        apps[LOOX] = {"loox_id": loox}
    if shop and _JUDGE_ME_RE.search(text):
        apps[JUDGE_ME] = {"shop_domain": shop, "public_token": _first((_JUDGE_ME_TOKEN_RE,), text)}
    return {
        "myshopify_domain": shop,
        "product_id": _first(_PRODUCT_ID_RES, text),
        "name": clean(_first(_SHOP_NAME_RES, text)),
        "product_name": clean(_first(_OG_TITLE_RES, text)),
        "apps": apps,
    }


def parse_product_js(payload):
    """The store's own /products/<handle>.js -> {id, name, handle}; None when it is not one."""
    if not isinstance(payload, dict) or not payload.get("id"):
        return None
    return {"id": str(payload["id"]), "name": clean(payload.get("title")), "handle": clean(payload.get("handle"))}


def product_handle_on_page(text):
    """The handle of the first product a page links to (`href="/products/<handle>"`), or None."""
    m = _PRODUCT_LINK_RE.search(text or "")
    return html_lib.unescape(m.group(1)) if m else None


def first_product_handle(payload):
    """The store's own /products.json -> the handle of its first product, or None."""
    return clean(g(payload, "products", 0, "handle")) if isinstance(payload, dict) else None


# ---- Judge.me ------------------------------------------------------------------------

_JDGM_BLOCK_RE = re.compile(r"(?=<div class='jdgm-rev jdgm)")
_JDGM_SOURCES = {"shop-app": "Shop app", "aliexpress": "AliExpress", "amazon": "Amazon", "etsy": "Etsy",
                 "google": "Google", "facebook": "Facebook"}


def _attr(block, name):
    m = re.search(rf"""{name}=(?:'([^']*)'|"([^"]*)"|([^\s>]+))""", block)
    return html_lib.unescape(next(x for x in m.groups() if x is not None)) if m else None


def _inner(block, cls, tag=r"\w+"):
    """The inner HTML of the first element of class `cls` (no nested same tag)."""
    m = re.search(rf"<({tag}) class='{cls}(?: [^']*)?'[^>]*>(.*?)</\1>", block, re.S)
    return m.group(2) if m else None


def _badge(badges):
    """Judge.me's "how this review was collected" badge -> words ('collected via store invitation')."""
    badge = next((b for b in badges if isinstance(b, str) and b), None)
    return re.sub(r"^review ", "", badge.replace("_", " ")) if badge else None


def _judge_me_html_review(block, store_origin):
    product_link = _attr(block, "data-product-url")
    if not product_link:
        m = re.search(r"<a href='([^']+)'[^>]*class='jdgm-rev__prod-link'>(.*?)</a>", block, re.S)
        # A product the store no longer links to is named in a plain span.
        product_link, product_name = (m.group(1), clean(m.group(2))) if m else (
            None, clean(_inner(block, "jdgm-rev__prod-title", "span")))
    else:
        product_name = clean(_attr(block, "data-product-title"))
    if product_link and product_link.startswith("/") and store_origin:
        product_link = store_origin + product_link
    reply_html = block.split("<div class='jdgm-rev__reply'>", 1)[1] if "<div class='jdgm-rev__reply'>" in block else ""
    reply_text = _inner(reply_html, "jdgm-rev__reply-content", "div")
    answers = []
    for q, a in re.findall(r"<b class='jdgm-rev__cf-ans__title'>(.*?)</b>\s*<span class='jdgm-rev__cf-ans__value'>(.*?)</span>",
                           block, re.S):
        answers.append({"question": clean(q.rstrip(": ")), "value": clean(a)})
    return review(
        id=_attr(block, "data-review-id"),
        rating=to_int(_attr(block, "data-score")),
        title=clean(_inner(block, "jdgm-rev__title", "strong") or _inner(block, "jdgm-rev__title", "b")),
        text=_text(_inner(block, "jdgm-rev__body", "div")),
        date=_utc(_attr(block, "data-content")),
        language=clean(_attr(block, "data-review-language")),
        is_verified_buyer=_attr(block, "data-verified-buyer") == "true",
        helpful_count=to_int(_attr(block, "data-thumb-up-count")),
        unhelpful_count=to_int(_attr(block, "data-thumb-down-count")),
        source=_JDGM_SOURCES.get(_attr(block, "data-source"), clean(_attr(block, "data-source")))
        or _badge([_attr(block, "data-badge-type")]),
        reviewer={"name": clean(_inner(block, "jdgm-rev__author", "span")),
                  "location": clean(_inner(block, "jdgm-rev__location", "span"))},
        images=[html_lib.unescape(x) for x in re.findall(r"class='jdgm-rev__pic-link[^']*'[^>]*?href='([^']+)'", block)],
        videos=[{"link": html_lib.unescape(x), "thumbnail": None}
                for x in re.findall(r"class='jdgm-rev__vid-link[^']*'[^>]*?href='([^']+)'", block)],
        answers=answers,
        reply=_reply(reply_text, author=_inner(reply_html, "jdgm-rev__replier", "b")),
        product=_product(name=product_name, link=product_link,
                         handle=product_link.rstrip("/").rsplit("/products/", 1)[-1].split("?")[0]
                         if product_link and "/products/" in product_link else None),
    )


def _judge_me_json_review(r, store_origin):
    link = clean(r.get("product_url"))
    if not link:
        # A review of another product of a group carries only the tracked link (?jdgm_referrer=…).
        tracked = clean(r.get("product_url_with_utm"))
        link = tracked.split("?", 1)[0] if tracked else None
    if link and link.startswith("/") and store_origin:
        link = store_origin + link
    videos = [{"link": _link(v.get("video_url") or v.get("url")), "thumbnail": _link(v.get("thumbnail_url"))}
              for v in as_list(r.get("media_platform_hosted_video_infos")) if isinstance(v, dict)]
    videos += [{"link": f"https://www.youtube.com/watch?v={v}", "thumbnail": None}
               for v in as_list(r.get("video_external_ids")) if isinstance(v, str)]
    answers = [{"question": clean(a.get("question") or a.get("title")), "value": clean(a.get("answer") or a.get("value"))}
               for a in as_list(r.get("cf_answers")) if isinstance(a, dict)]
    country = clean(r.get("location_country_code"))
    return review(
        id=r.get("uuid"),
        rating=to_int(r.get("rating")),
        title=clean(r.get("title")),
        text=_text(r.get("body_html")),
        date=_utc(r.get("created_at")),
        language=clean(r.get("language")),
        is_verified_buyer=r.get("verified_buyer") if isinstance(r.get("verified_buyer"), bool) else None,
        is_featured=bool(r.get("pinned")),
        helpful_count=to_int(r.get("thumb_up")),
        unhelpful_count=to_int(r.get("thumb_down")),
        source=_JDGM_SOURCES.get(r.get("source"), clean(r.get("source"))) or _badge(as_list(r.get("transparency_badges"))),
        reviewer={"name": clean(r.get("reviewer_name")),
                  "location": clean(r.get("location")) or clean(r.get("location_country")),
                  "country_code": country.upper() if country else None,
                  "avatar": _link(r.get("avatar_image_url"))},
        images=[_link(p.get("original") or p.get("huge")) for p in as_list(r.get("pictures_urls")) if isinstance(p, dict)],
        videos=videos,
        answers=answers,
        reply=_reply(r.get("reply_content"), author=r.get("shop_reply_name")),
        product=_product(name=clean(r.get("product_title")), link=link,
                         handle=link.rsplit("/products/", 1)[-1].split("?")[0] if link and "/products/" in link else None,
                         variant=clean(r.get("product_variant_title")),
                         image=_link(r.get("product_variant_image_url"))),
    )


def parse_judge_me_reviews(payload, store_origin=None):
    """One page of Judge.me reviews (a product's or a store's), in either form
    the shop's widget answers in: `reviews` as JSON, or one `html` string.
    -> {reviews, total_count, total_pages, summary}. total_count is the
    number matching the request's filters when Judge.me says it."""
    payload = as_dict(payload)
    if isinstance(payload.get("reviews"), list):
        rows = [_judge_me_json_review(r, store_origin) for r in payload["reviews"] if isinstance(r, dict)]
        total_pages = to_int(g(payload, "pagination", "total_pages"))
        return {"reviews": rows, "total_count": None, "total_pages": total_pages,
                "summary": parse_judge_me_summary(payload)}
    text = payload.get("html") or ""
    rows = [_judge_me_html_review(b, store_origin) for b in _JDGM_BLOCK_RE.split(text)[1:]]
    store, product = to_int(payload.get("number_of_shop_reviews")), to_int(payload.get("number_of_product_reviews"))
    total = to_int(payload.get("total_count"))
    if total is None and (store is not None or product is not None):
        total = (store or 0) + (product or 0)
    return {"reviews": rows, "total_count": total, "total_pages": None,
            "summary": summary(review_count=total, store_review_count=store, product_review_count=product)}


def parse_judge_me_summary(payload):
    """The summary a JSON-form Judge.me answer carries with its reviews."""
    payload = as_dict(payload)
    counts = {to_int(h.get("rating")): h.get("frequency") for h in as_list(payload.get("histogram")) if isinstance(h, dict)}
    keywords = payload.get("review_keywords")
    topics = [{"name": clean(k.get("keyword") or k.get("name")), "count": to_int(k.get("count") or k.get("occurrences"))}
              for k in as_list(keywords) if isinstance(k, dict)]
    return summary(
        average_rating=_rating(payload.get("average_rating")),
        review_count=to_int(payload.get("number_of_reviews")),
        rating_histogram=_histogram(counts),
        question_count=to_int(payload.get("number_of_questions")),
        ai_summary=clean(payload.get("ai_summary_text")),
        topics=topics,
    )


JUDGE_ME_COUNT_CAP = 10000   # a filtered store feed counts at most this many product reviews (owala 5-star, 2026-12-02)


def judge_me_store_histogram(star_pages, total):
    """The store feed's five answers filtered by stars ({stars: raw answer})
    and the store's unfiltered total -> summary() with the histogram and the
    average. Judge.me stops a filtered count at 10,000: one capped star is
    the total less the other four; with two capped, the histogram is unknown."""
    counts, capped = {}, []
    for stars, payload in star_pages.items():
        payload = as_dict(payload)
        shop = to_int(payload.get("number_of_shop_reviews")) or 0
        product = to_int(payload.get("number_of_product_reviews")) or 0
        if product >= JUDGE_ME_COUNT_CAP or shop >= JUDGE_ME_COUNT_CAP:
            capped.append(stars)
        counts[stars] = shop + product
    if len(capped) == 1 and total is not None:
        counts[capped[0]] = max(total - sum(v for k, v in counts.items() if k != capped[0]), 0)
    elif capped or not total:
        return None
    count = sum(counts.values())
    return summary(average_rating=_rating(sum(k * v for k, v in counts.items()) / count) if count else None,
                   review_count=count, rating_histogram=_histogram(counts))


def parse_judge_me_widget(payload, product_id):
    """Judge.me's cached widget of one product (the HTML-form shops' summary:
    average, count and the star histogram are attributes of its markup)."""
    text = g(payload, "review_widgets", str(product_id)) or ""
    if not isinstance(text, str) or "jdgm" not in text:
        return None
    counts = {to_int(r): f for r, f in re.findall(r"data-rating='(\d)' data-frequency='(\d+)'", text)}
    return summary(
        average_rating=_rating(_attr(text, "data-average-rating")),
        review_count=to_int(_attr(text, "data-number-of-reviews")),
        rating_histogram=_histogram(counts),
        question_count=to_int(_attr(text, "data-number-of-questions")),
    )


# ---- Okendo --------------------------------------------------------------------------

def _named_values(items):
    out = []
    for a in as_list(items):
        if not isinstance(a, dict):
            continue
        value = a.get("value")
        value = ", ".join(str(v) for v in value) if isinstance(value, list) else value
        out.append({"name": clean(a.get("title")), "value": value if isinstance(value, (int, float)) else clean(value)})
    return out


def _okendo_review(r):
    reviewer = as_dict(r.get("reviewer"))
    images, videos = [], []
    for m in as_list(r.get("media")):
        if not isinstance(m, dict):
            continue
        if m.get("type") == "video" or m.get("streamUrl"):
            videos.append({"link": _link(m.get("streamUrl") or m.get("fhdWebmUrl") or m.get("fullSizeUrl")),
                           "thumbnail": _link(m.get("thumbnailUrl"))})
        else:
            images.append(_link(m.get("fullSizeUrl") or m.get("largeUrl")))
    reply = as_dict(r.get("reply"))
    product_id = clean(r.get("productId"))
    # A review of the store itself is filed under 'shopify-site-reviews-<subscriber id>', named after the store.
    of_store = bool(product_id) and product_id.startswith(("shopify-site-reviews-", "site-reviews-"))
    country = clean(g(reviewer, "location", "country", "code"))
    zone = clean(g(reviewer, "location", "zoneCode"))
    return review(
        id=r.get("reviewId"),
        rating=to_int(r.get("rating")),
        title=clean(r.get("title")),
        text=_text(r.get("body")),
        date=_utc(r.get("dateCreated")),
        language=clean(r.get("languageCode")),
        is_verified_buyer=reviewer.get("isVerified") if isinstance(reviewer.get("isVerified"), bool) else None,
        is_recommended=r.get("isRecommended") if isinstance(r.get("isRecommended"), bool) else None,
        is_incentivized=r.get("isIncentivized") if isinstance(r.get("isIncentivized"), bool) else None,
        helpful_count=to_int(r.get("helpfulCount")),
        unhelpful_count=to_int(r.get("unhelpfulCount")),
        source="store review" if of_store else None,
        reviewer={"name": clean(reviewer.get("displayName")),
                  "location": ", ".join(x for x in (zone, country) if x) or None,
                  "country_code": country.upper() if country else None,
                  "avatar": _link(reviewer.get("avatarUrl")),
                  "attributes": _named_values(reviewer.get("attributes"))},
        images=[i for i in images if i],
        videos=videos,
        answers=[{"question": a["name"], "value": a["value"]}
                 for a in _named_values(r.get("attributesWithRating")) + _named_values(r.get("productAttributes"))],
        reply=_reply(reply.get("body"), reply.get("dateCreated"), reply.get("title")),
        product=None if of_store else _product(
            id=product_id.replace("shopify-", "") if product_id else None,
            name=clean(r.get("productName")), link=_link(r.get("productUrl")),
            handle=clean(r.get("productHandle")),
            variant=clean(r.get("productVariantName") or r.get("variantName")),
            image=_link(r.get("productImageUrl"))),
    )


def parse_okendo_reviews(payload):
    """One page of Okendo reviews -> {reviews, next (the cursor link of the
    following page, or None), total_count (only a filtered answer has one)}."""
    payload = as_dict(payload)
    total = as_dict(payload.get("total"))
    return {"reviews": [_okendo_review(r) for r in as_list(payload.get("reviews")) if isinstance(r, dict)],
            "next": clean(payload.get("nextUrl")),
            "total_count": to_int(total.get("count")) if total and not total.get("isLowerBound") else None}


def parse_okendo_summary(aggregate, keywords=None):
    """Okendo's review_aggregate (+ reviews_keywords) -> summary()."""
    a = as_dict(as_dict(aggregate).get("reviewAggregate"))
    levels = as_dict(a.get("ratingAndReviewCountByLevel")) or as_dict(a.get("reviewCountByLevel"))
    count = to_int(a.get("ratingAndReviewCount")) or to_int(a.get("reviewCount"))
    total = a.get("ratingAndReviewValuesTotal") or a.get("reviewRatingValuesTotal")
    topics = []
    for topic in as_list(g(keywords, "reviewsKeywords", "keywordTopics")):
        for k in as_list(as_dict(topic).get("keywords")):
            if isinstance(k, dict):
                topics.append({"name": clean(k.get("name")), "count": to_int(k.get("occurrences")),
                               "group": clean(topic.get("topic"))})
    return summary(
        average_rating=_rating(total / count) if count and isinstance(total, (int, float)) else None,
        review_count=count,
        rating_histogram=_histogram({n: levels.get(f"level{n}Count") for n in (1, 2, 3, 4, 5)}) if levels else None,
        recommended_count=to_int(a.get("recommendationCount")),
        media_count=to_int(a.get("mediaCount")),
        reply_count=to_int(a.get("replyCount")),
        topics=topics,
        attribute_ratings=[{"name": clean(x.get("title")), "average": _rating(x.get("value")),
                            "min_label": clean(x.get("minLabel")), "max_label": clean(x.get("maxLabel"))}
                           for x in as_list(a.get("attributeRatings")) if isinstance(x, dict)],
        reviewer_attributes=[{"name": clean(x.get("title")),
                              "options": [{"name": clean(o.get("title")), "count": to_int(o.get("count"))}
                                          for o in as_list(x.get("options")) if isinstance(o, dict)]}
                             for x in as_list(a.get("customerAttributeCount")) if isinstance(x, dict)],
    )


# ---- Yotpo ---------------------------------------------------------------------------

def _either(r, camel, snake):
    return r.get(camel) if camel in r else r.get(snake)


def _yotpo_review(r, products):
    """One Yotpo review: product reviews are camelCase, the store list snake_case
    (its filtered answer camelCase again, `productId` included)."""
    user = as_dict(r.get("user"))
    comment = as_dict(r.get("comment"))
    country = as_dict(r.get("country"))
    grouping = as_dict(_either(r, "groupingData", "grouping_data"))
    variants = as_dict(_either(r, "productVariants", "product_variants"))
    custom = as_dict(_either(r, "customFields", "custom_fields"))
    listed = as_dict(products.get(_either(r, "productId", "product_id")))
    label = clean(country.get("label"))
    return review(
        id=str(r["id"]) if r.get("id") is not None else None,
        rating=to_int(r.get("score")),
        title=clean(r.get("title")),
        text=_text(r.get("content")),
        date=_utc(_either(r, "createdAt", "created_at")),
        language=clean(r.get("language")),
        is_verified_buyer=_either(r, "verifiedBuyer", "verified_buyer"),
        is_incentivized=_either(r, "isIncentivized", "is_incentivized"),
        helpful_count=to_int(_either(r, "votesUp", "votes_up")),
        unhelpful_count=to_int(_either(r, "votesDown", "votes_down")),
        source="store review" if r.get("isShop") else None,
        reviewer={"name": clean(_either(user, "displayName", "display_name")),
                  "location": re.sub(r"^[^\w]+", "", label) or None if label else None,
                  "country_code": clean(country.get("code")),
                  "avatar": _link(_either(user, "socialImage", "social_image"))},
        images=[_link(_either(i, "originalUrl", "original_url")) for i in as_list(_either(r, "imagesData", "images_data"))
                if isinstance(i, dict)],
        videos=[{"link": _link(_either(v, "videoUrl", "video_url") or v.get("url")),
                 "thumbnail": _link(_either(v, "thumbnailUrl", "thumbnail_url"))}
                for v in as_list(_either(r, "videosData", "videos_data")) if isinstance(v, dict)],
        answers=[{"question": clean(f.get("title")), "value": f.get("value") if isinstance(f.get("value"), (int, float))
                  else clean(", ".join(map(str, f["value"])) if isinstance(f.get("value"), list) else f.get("value"))}
                 for f in custom.values() if isinstance(f, dict)],
        reply=_reply(comment.get("content"), _either(comment, "createdAt", "created_at"),
                     _either(comment, "displayName", "display_name")),
        product=_product(id=listed.get("domainKey"), name=clean(grouping.get("productName")) or clean(listed.get("name")),
                         link=_link(grouping.get("productUrl")) or _link(listed.get("productLink")),
                         variant=", ".join(f"{k}: {v}" for k, v in variants.items()) or None,
                         image=_link(grouping.get("imageUrl")) or _link(listed.get("imageUrl"))),
    )


def parse_yotpo_reviews(payload):
    """One page of Yotpo reviews (GET answer, or the POST answer that wraps
    it in `response`) -> {reviews, total_count, summary, product}."""
    payload = as_dict(payload)
    if isinstance(payload.get("response"), dict):
        payload = payload["response"]
    listed = [p for p in as_list(payload.get("products")) if isinstance(p, dict)]
    by_id = {p.get("id"): p for p in listed}
    rows = [_yotpo_review(r, by_id) for r in as_list(payload.get("reviews")) if isinstance(r, dict)]
    first = listed[0] if len(listed) == 1 else {}
    return {"reviews": rows, "total_count": to_int(g(payload, "pagination", "total")),
            "summary": parse_yotpo_summary(payload),
            "product": _product(id=first.get("domainKey"), name=clean(first.get("name")),
                                link=_link(first.get("productLink")), image=_link(first.get("imageUrl")))}


def parse_yotpo_summary(payload, filters=None):
    """Yotpo's `bottomline` (+ the product's productFilters call) -> summary()."""
    payload = as_dict(payload)
    if isinstance(payload.get("response"), dict):
        payload = payload["response"]
    bottom = as_dict(payload.get("bottomline"))
    stars = as_dict(bottom.get("starDistribution"))
    filters = as_dict(filters)
    custom = as_dict(bottom.get("customFieldsBottomline"))
    return summary(
        average_rating=_rating(bottom.get("averageScore")),
        review_count=to_int(bottom.get("totalReview")),
        rating_histogram=_histogram({n: stars.get(str(n)) for n in (1, 2, 3, 4, 5)}) if stars else None,
        ai_summary=clean(filters.get("paragraphSummary")),
        topics=[{"name": clean(t.get("displayTopic") or t.get("topic")), "summary": clean(t.get("summary")),
                 "sentiment": _rating(t.get("avgSentiment"))} for t in as_list(filters.get("summaryTopics"))
                if isinstance(t, dict)]
        or [{"name": clean(t)} for t in as_list(filters.get("topics")) if isinstance(t, str)],
        attribute_ratings=[{"name": clean(f.get("title")), "average": _rating(f.get("averageScore") or f.get("score")),
                            "min_label": None, "max_label": None} for f in custom.values() if isinstance(f, dict)],
        reviewer_countries=[{"country_code": clean(c.get("code")), "count": to_int(c.get("count"))}
                            for c in as_list(filters.get("countries")) if isinstance(c, dict)],
    )


# ---- Stamped -------------------------------------------------------------------------

_STAMPED_VERIFIED = {1: True, 2: True}   # 1 = verified reviewer, 2 = verified buyer (the widget's two badges)


def _stamped_review(r):
    watermark = clean(r.get("reviewUserPhotosWatermark"))
    photo_base = f"https://cdn.stamped.io/{watermark}/uploads/photos/" if watermark else STAMPED_PHOTOS
    images = [photo_base + p.strip() for p in (r.get("reviewUserPhotos") or "").split(",") if p.strip()]
    videos = []
    for v in (r.get("reviewUserVideos") or "").split(","):
        v = v.strip()
        if v:
            videos.append({"link": STAMPED_VIDEOS + (v if ".mp4" in v else v + ".mp4"),
                           "thumbnail": None if "nothumb" in v else f"https://cdn.stamped.io/uploads/videos/{v}.jpg"})
    answers = [{"question": clean(o.get("message") or o.get("name")), "value": clean(o.get("value"))}
               for o in as_list(r.get("reviewOptionsList")) if isinstance(o, dict)]
    return review(
        id=str(r["id"]) if r.get("id") is not None else None,
        rating=to_int(r.get("reviewRating")),
        title=clean(r.get("reviewTitle")),
        text=_text(r.get("reviewMessage")),
        date=_utc(r.get("dateCreated")),
        is_verified_buyer=_STAMPED_VERIFIED.get(r.get("reviewVerifiedType"), False),
        is_featured=r.get("featured") if isinstance(r.get("featured"), bool) else None,
        helpful_count=to_int(r.get("reviewVotesUp")),
        unhelpful_count=to_int(r.get("reviewVotesDown")),
        reviewer={"name": clean(r.get("author")), "location": clean(r.get("location")),
                  "country_code": clean(r.get("countryIso"))},
        images=images,
        videos=videos,
        answers=answers,
        reply=_reply(r.get("reviewReply"), r.get("dateReplied")),
        product=_product(id=r.get("productId"), name=clean(r.get("productName")), link=_link(r.get("productUrl")),
                         variant=clean(r.get("productVariantName")), image=_link(r.get("productImageUrl"))),
    )


def parse_stamped_reviews(payload):
    """One page of Stamped reviews -> {reviews, total_count (matching the
    request's filters), store_total, average_rating, store_name}."""
    payload = as_dict(payload)
    return {"reviews": [_stamped_review(r) for r in as_list(payload.get("data")) if isinstance(r, dict)],
            "total_count": to_int(payload.get("total")),
            "store_total": to_int(payload.get("totalAll")),
            "average_rating": _rating(payload.get("ratingAll")),
            "store_name": clean(payload.get("shop"))}


def parse_stamped_widget(payload):
    """Stamped's product widget call -> summary() (rating, count, topics and
    the star histogram its markup carries)."""
    payload = as_dict(payload)
    markup = (payload.get("widget") or "") + (payload.get("product") or "")
    counts = {to_int(r): c for r, c in re.findall(r'aria-label="(\d) stars?: [\d.]+%, (\d+) reviews?', markup)}
    return summary(
        average_rating=_rating(payload.get("rating")),
        review_count=to_int(payload.get("count")),
        rating_histogram=_histogram(counts),
        topics=[{"name": clean(t.get("title")), "count": to_int(t.get("total"))}
                for t in as_list(payload.get("topics")) if isinstance(t, dict)],
    )


# ---- Loox ----------------------------------------------------------------------------

_LOOX_BLOCK_RE = re.compile(r'(?=<div[^>]*class="grid-item-wrap)')


def _loox_review(block):
    block = re.sub(r"<(svg|style).*?</\1>", "", block, flags=re.S)
    rid = _attr(block, "data-id")
    name = re.search(r'class="block title">(.*?)(?:<span|</div>)', block, re.S)
    stars = re.search(r"Rating icons:\s*(\d(?:\.\d)?)\s*/\s*5", block)
    stamp = re.search(r"data-time='(\d+)'", block)
    text = re.search(r'class="pre-wrap main-text">(.*?)</div>', block, re.S)
    media = _link((re.search(r'class="item-img box">.*?<img src="([^"]+)"', block, re.S) or [None, None])[1])
    kind = _attr(block, "data-media-type")
    product = re.search(r'class="name[^"]*">(.*?)</div>', block, re.S)
    image = re.search(r'product-box[^>]*>\s*<img[^>]*thesrc="([^"]+)"', block, re.S)
    reply = re.search(r'class="[^"]*reply[^"]*main-text[^"]*">(.*?)</div>', block, re.S)
    return review(
        id=rid,
        rating=to_int(stars.group(1)) if stars else None,
        text=_text(html_lib.unescape(text.group(1))) if text else None,
        date=epoch_utc(int(stamp.group(1)) // 1000) if stamp else None,
        is_verified_buyer="verified-badge" in block,
        is_incentivized='class="incentivized-badge' in block,
        reviewer={"name": clean(name.group(1)) if name else None},
        images=[media] if media and kind == "photo" else [],
        videos=[{"link": None, "thumbnail": media}] if media and kind == "video" else [],
        reply=_reply(html_lib.unescape(reply.group(1))) if reply else None,
        product=_product(name=clean(product.group(1)) if product else None, image=_link(image.group(1)) if image else None),
    )


def parse_loox_reviews(text):
    """A Loox widget page -> {reviews, total_count, summary}. Page 1 carries
    the header (the star counts and the average); later pages only reviews,
    so their total_count and summary are None."""
    text = text or ""
    rows = [_loox_review(b) for b in _LOOX_BLOCK_RE.split(text)[1:]]
    dist = re.search(r'id="header" data-dist="([\d,]+)"', text)
    average = re.search(r"Average rating:\s*([\d.]+)\s*/\s*5", text)
    counts = dict(zip((1, 2, 3, 4, 5), (int(x) for x in dist.group(1).split(",")))) if dist else None
    more = re.search(r'id="loadMore"[^>]*data-url="[^"]*total=(\d+)', text)
    total = sum(counts.values()) if counts else None
    return {"reviews": rows,
            "total_count": to_int(more.group(1)) if more else None,
            "has_next": bool(more),
            "summary": summary(average_rating=_rating(average.group(1)) if average else None, review_count=total,
                               rating_histogram=_histogram(counts)) if counts else None}

