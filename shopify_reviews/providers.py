"""One adapter per review app: the app's own call for a page of reviews and
for a summary, answered in the shape api.py serves.

    reviews_page(app, ids, scope, product_id, page, sort, rating, query,
                 with_media, review_type, origin, earlier)
        -> {"reviews": [...], "total_count": int | None, "has_next": bool,
            "per_page": int, "reachable": int | None, "next": cursor | None,
            "summary": {...} | None, "store_name": str | None,
            "product": {...} | None}

`earlier(page)` answers an earlier page of the same list (api.py's cached
copy): Okendo's page N starts from the cursor page N-1 returned, and the
Judge.me store feed and Loox print their totals on page 1 only.

What each app accepts (refs.APP_SORTS / APP_FILTERS) was checked by the
caller; here the public values are already known to be real.
"""
from scraper_utils import fanout
from shopify_reviews import fetch, parsers
from shopify_reviews.fetch import ShopifyReviewsBadRequest, ShopifyReviewsNotFound
from shopify_reviews.refs import APP_SORTS, JUDGE_ME, LOOX, OKENDO, PRODUCT, STAMPED, STORE, YOTPO

# The largest page each call returns (asked for more, it falls back to this or less).
PER_PAGE = {(JUDGE_ME, PRODUCT): 30, (JUDGE_ME, STORE): 25, (OKENDO, PRODUCT): 100, (OKENDO, STORE): 100,
            (YOTPO, PRODUCT): 150, (YOTPO, STORE): 150, (STAMPED, PRODUCT): 100, (STAMPED, STORE): 100,
            (LOOX, PRODUCT): 50, (LOOX, STORE): 50}
JUDGE_ME_HTML_DEPTH = 1000    # an HTML-form shop repeats its last page past the first 1,000 reviews of a list
YOTPO_WINDOW = 10000          # page x size above it answers "page exceeds the result window"
JUDGE_ME_REVIEW_TYPES = {"product": "product-reviews", "store": "shop-reviews"}


def _page(rows, per_page, **extra):
    base = {"reviews": rows, "total_count": None, "has_next": False, "per_page": per_page, "reachable": None,
            "next": None, "summary": None, "store_name": None, "product": None}
    base.update(extra)
    return base


def _has_next(page, per_page, reachable, rows):
    return bool(rows) and reachable is not None and page * per_page < reachable


# ---- Judge.me ------------------------------------------------------------------------

def _judge_me(ids, scope, product_id, page, sort, rating, query, with_media, review_type, origin, earlier):
    per_page = PER_PAGE[(JUDGE_ME, scope)]
    sort_by, sort_dir = APP_SORTS[JUDGE_ME][scope][sort]
    if with_media:
        if sort != "newest":
            raise ShopifyReviewsBadRequest("Judge.me lists reviews with media newest first: use with_media=true "
                                           "with sort=newest, or sort=with_media to list them first")
        sort_by, sort_dir = "with_pictures", None
    filters = {"sort_by": sort_by, "sort_dir": sort_dir, "filter_rating": rating, "search": query}
    if scope == PRODUCT:
        raw = fetch.fetch_judge_me_product(ids["shop_domain"], product_id, page, per_page, origin, **filters)
    else:
        raw = fetch.fetch_judge_me_store(ids["shop_domain"], page, per_page, origin,
                                         review_type=JUDGE_ME_REVIEW_TYPES.get(review_type), **filters)
    parsed = parsers.parse_judge_me_reviews(raw, origin)
    rows, summary = parsed["reviews"], parsed["summary"]
    if parsed["total_pages"] is not None:          # the JSON form: its own page count, an empty page past the end
        filtered = bool(rating or query or with_media)
        total = None if filtered else summary["review_count"]
        return _page(rows, per_page, total_count=total, reachable=parsed["total_pages"] * per_page,
                     has_next=page < parsed["total_pages"], summary=summary)
    total = parsed["total_count"]
    if total is None and page > 1:                 # the store feed prints its totals on page 1 only
        first = earlier(1)
        total, summary = first["total_count"], first["summary"]
    if scope == STORE and review_type and summary:
        total = summary["store_review_count"] if review_type == "store" else summary["product_review_count"]
    reachable = min(total, JUDGE_ME_HTML_DEPTH) if total is not None else None
    if reachable is not None and (page - 1) * per_page >= reachable:
        rows = []                                  # past the end this form repeats its last page
    return _page(rows, per_page, total_count=total, reachable=reachable,
                 has_next=_has_next(page, per_page, reachable, rows), summary=summary)


def _judge_me_store_summary(ids, origin, summary):
    """A store's histogram and average: its feed counted once per star (one review a page)."""
    total = summary["review_count"]
    stars = (1, 2, 3, 4, 5)
    answers = fanout.per_call([lambda s=s: fetch.fetch_judge_me_store(ids["shop_domain"], 1, 1, origin, filter_rating=s)
                               for s in stars], len(stars))
    counted = parsers.judge_me_store_histogram(dict(zip(stars, answers)), total)
    if not counted:
        return summary
    return {**summary, "average_rating": counted["average_rating"], "rating_histogram": counted["rating_histogram"]}


def _judge_me_summary(ids, scope, product_id, origin, first_page):
    summary = first_page["summary"]
    if scope == STORE and summary and summary["review_count"]:
        return _judge_me_store_summary(ids, origin, summary)
    if scope == PRODUCT and summary and summary["rating_histogram"] is None and ids.get("public_token"):
        widget = parsers.parse_judge_me_widget(
            fetch.fetch_judge_me_widget(ids["shop_domain"], ids["public_token"], product_id, origin), product_id)
        if widget and widget["review_count"] is not None:
            return widget
    return summary


# ---- Okendo --------------------------------------------------------------------------

def _okendo_base(ids, scope, product_id):
    base = f"/stores/{ids['subscriber_id']}"
    return base + (f"/products/shopify-{product_id}" if scope == PRODUCT else "")


def _okendo(ids, scope, product_id, page, sort, rating, query, with_media, review_type, origin, earlier):
    per_page = PER_PAGE[(OKENDO, scope)]
    if page == 1:
        params = {"limit": per_page, "orderBy": APP_SORTS[OKENDO][scope][sort]}
        if rating:
            params["ratings"] = rating
        if query:
            params["text"] = query
        raw = fetch.fetch_okendo(_okendo_base(ids, scope, product_id) + "/reviews", params, origin, "Okendo reviews")
    else:
        cursor = earlier(page - 1)["next"]
        if not cursor:
            return _page([], per_page)
        raw = fetch.fetch_okendo(cursor, None, origin, "Okendo reviews")
    parsed = parsers.parse_okendo_reviews(raw)
    return _page(parsed["reviews"], per_page, total_count=parsed["total_count"], next=parsed["next"],
                 has_next=bool(parsed["next"]) and bool(parsed["reviews"]))


def _okendo_summary(ids, scope, product_id, origin, first_page):
    base = _okendo_base(ids, scope, product_id)
    try:
        aggregate = fetch.fetch_okendo(base + "/review_aggregate", None, origin, "Okendo summary")
    except ShopifyReviewsNotFound:
        return parsers.summary(review_count=0)     # a product nobody reviewed has no aggregate
    keywords = None
    if scope == PRODUCT:
        try:
            keywords = fetch.fetch_okendo(base + "/reviews_keywords", None, origin, "Okendo keywords")
        except ShopifyReviewsNotFound:
            keywords = None
    return parsers.parse_okendo_summary(aggregate, keywords)


# ---- Yotpo ---------------------------------------------------------------------------

def _yotpo_path(scope, product_id):
    return f"/product/{product_id}/reviews" if scope == PRODUCT else "/reviews"


def _yotpo(ids, scope, product_id, page, sort, rating, query, with_media, review_type, origin, earlier):
    per_page = PER_PAGE[(YOTPO, scope)]
    order, direction = APP_SORTS[YOTPO][scope][sort]
    params = {"page": page, "perPage": per_page, "sort": order}
    if direction:
        params["direction"] = direction
    body = {}
    if rating:
        body["scores"] = [rating]
    if query:
        body["freeTextSearch"] = query
    if with_media:
        body["pictured"] = True
    if page * per_page > YOTPO_WINDOW:
        return _page([], per_page)
    raw = fetch.fetch_yotpo(ids["app_key"], _yotpo_path(scope, product_id), params, body, origin, "Yotpo reviews")
    if raw is None:
        return _page([], per_page)
    parsed = parsers.parse_yotpo_reviews(raw)
    total = parsed["total_count"]
    # The last page inside the window is the last one that answers (150 a page: page 66, 9,900 reviews).
    reachable = min(total, YOTPO_WINDOW // per_page * per_page) if total is not None else None
    return _page(parsed["reviews"], per_page, total_count=total, reachable=reachable,
                 has_next=_has_next(page, per_page, reachable, parsed["reviews"]),
                 summary=None if body else parsed["summary"], product=parsed["product"])


def _yotpo_summary(ids, scope, product_id, origin, first_page):
    summary = first_page["summary"]
    if scope != PRODUCT or not summary:
        return summary
    try:
        filters = fetch.fetch_yotpo(ids["app_key"], f"/product/{product_id}/productFilters", None, None, origin,
                                    "Yotpo topics")
    except (ShopifyReviewsNotFound, ShopifyReviewsBadRequest):
        return summary
    extra = parsers.parse_yotpo_summary({}, filters)
    return {**summary, "ai_summary": extra["ai_summary"], "topics": extra["topics"],
            "reviewer_countries": extra["reviewer_countries"]}


# ---- Stamped -------------------------------------------------------------------------

def _stamped(ids, scope, product_id, page, sort, rating, query, with_media, review_type, origin, earlier):
    per_page = PER_PAGE[(STAMPED, scope)]
    # minRating=1: without it Stamped answers the 5-star reviews only.
    params = {"apiKey": ids["api_key"], "storeUrl": ids["store_url"], "minRating": 1, "take": per_page, "page": page,
              "sortReviews": APP_SORTS[STAMPED][scope][sort]}
    if scope == PRODUCT:
        params["productId"] = product_id
    if rating:
        params["rating"] = rating
    if with_media:
        params["isWithPhotos"] = "true"
    parsed = parsers.parse_stamped_reviews(fetch.fetch_stamped("/widget/reviews", params, origin, "Stamped reviews"))
    total = parsed["total_count"]
    summary = None
    if scope == STORE and not (rating or with_media):
        summary = parsers.summary(average_rating=parsed["average_rating"], review_count=parsed["store_total"])
    return _page(parsed["reviews"], per_page, total_count=total, reachable=total,
                 has_next=_has_next(page, per_page, total, parsed["reviews"]), summary=summary,
                 store_name=parsed["store_name"])


def _stamped_summary(ids, scope, product_id, origin, first_page):
    if scope != PRODUCT:
        return first_page["summary"]
    raw = fetch.fetch_stamped("/widget", {"productId": product_id, "page": 1, "apiKey": ids["api_key"],
                                          "storeUrl": ids["store_url"], "take": 1}, origin, "Stamped summary")
    return parsers.parse_stamped_widget(raw)


# ---- Loox ----------------------------------------------------------------------------

def _loox(ids, scope, product_id, page, sort, rating, query, with_media, review_type, origin, earlier):
    per_page = PER_PAGE[(LOOX, scope)]
    params = {"limit": per_page, "sort": APP_SORTS[LOOX][scope][sort]}
    if page > 1:
        params["page"] = page
    if rating:
        params["rating"] = rating
    text = fetch.fetch_loox(ids["loox_id"], product_id if scope == PRODUCT else None, params, "Loox reviews")
    parsed = parsers.parse_loox_reviews(text)
    summary = parsed["summary"] if page == 1 else earlier(1)["summary"]
    total = None
    if summary:
        if rating:
            total = next((h["count"] for h in summary["rating_histogram"] or [] if h["rating"] == rating), None)
        else:
            total = summary["review_count"]
    return _page(parsed["reviews"], per_page, total_count=total, reachable=total,
                 has_next=_has_next(page, per_page, total, parsed["reviews"]) if total is not None
                 else len(parsed["reviews"]) == per_page,
                 summary=summary)


def _first_page_summary(ids, scope, product_id, origin, first_page):
    return first_page["summary"]


_REVIEWS = {JUDGE_ME: _judge_me, OKENDO: _okendo, YOTPO: _yotpo, STAMPED: _stamped, LOOX: _loox}
_SUMMARIES = {JUDGE_ME: _judge_me_summary, OKENDO: _okendo_summary, YOTPO: _yotpo_summary,
              STAMPED: _stamped_summary, LOOX: _first_page_summary}


def reviews_page(app, ids, scope, product_id, page, sort, rating=None, query=None, with_media=False,
                 review_type=None, origin=None, earlier=None):
    """One page of reviews from `app` (see the module docstring)."""
    return _REVIEWS[app](ids, scope, product_id, page, sort, rating, query, with_media, review_type, origin, earlier)


def summary(app, ids, scope, product_id, origin, first_page):
    """The app's summary of a product (or of the store). `first_page` is the
    unfiltered first page of its reviews: some apps print the summary there."""
    return _SUMMARIES[app](ids, scope, product_id, origin, first_page) or parsers.summary()
