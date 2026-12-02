"""The /shopify-reviews/* endpoint functions (route_glue's route_table calls
them with the schema's loaded kwargs).

Two halves:

  * A store's reviews (products/*, stores/*). The store's page is read
    once (`_resolve`, cached a day): it names the store's myshopify domain,
    the product id and the public id of the review app it runs (Judge.me,
    Okendo, Yotpo, Stamped or Loox). Every page of reviews is then one call
    to that app, cached on its own (`_reviews_page`), and the summary reads
    the cached first page before it asks the app for more.

  * The Shopify App Store (apps/*, categories/*, developers/*): one
    server-rendered page per call.

A list an app pages by cursor (Okendo) is offered by `page` all the same:
each cached page keeps the cursor of the next, so page N starts from page
N-1. Asking far ahead of what was read answers 400 (the pages in order).
"""
from urllib.parse import urlsplit

import config
from cache import cached_call
from shopify_reviews import appstore, cache_config as ttl, fetch, parsers, providers
from shopify_reviews.fetch import ShopifyReviewsBadRequest, ShopifyReviewsNotFound, ShopifyReviewsUpstreamError
from shopify_reviews.refs import (APP_FILTERS, APP_NAMES, APP_REVIEW_SORTS, APP_SEARCH_SORTS, APP_SORTS, CATEGORY_SORTS,
                                  JUDGE_ME, PRODUCT, STORE, product_parts)
from shopify_reviews.schemas import MAX_SEARCH_PAGE

SUPPORTED = ", ".join(APP_NAMES.values())
DEVELOPER_PAGES = 10    # 240 apps: the largest developer seen lists 36 (Shopify itself, 2026-12-02)


# ---- which review app a store runs ---------------------------------------------------

def _origin(link):
    parts = urlsplit(link)
    return f"{parts.scheme}://{parts.netloc}"


def _product_id(facts, host, handle):
    """The product's id: from its page, else from the store's own product JSON
    (a headless storefront serves it on the myshopify domain only)."""
    if facts["product_id"]:
        return facts["product_id"], facts["product_name"]
    for domain in (facts["myshopify_domain"], host):
        if domain:
            found = parsers.parse_product_js(fetch.fetch_store_json(f"https://{domain}/products/{handle}.js", "product data"))
            if found:
                return found["id"], found["name"] or facts["product_name"]
    return None, facts["product_name"]


def _pick_app(apps, scope, product_id, origin, link):
    """The app that really serves the reviews: a page can carry the ids of
    several (an old app's leftovers), so each is asked and the first one
    with reviews wins."""
    if not apps:
        raise ShopifyReviewsNotFound(f"no supported review app ({SUPPORTED}) was found on {link}")
    if len(apps) == 1:
        return next(iter(apps))
    answered = None
    for app, ids in apps.items():
        try:
            page = providers.reviews_page(app, ids, scope, product_id, 1, "newest", origin=origin)
        except (ShopifyReviewsNotFound, ShopifyReviewsBadRequest):
            continue
        if page["reviews"]:
            return app
        answered = answered or app
    if answered:
        return answered
    raise ShopifyReviewsNotFound(f"no supported review app ({SUPPORTED}) answered for {link}")


def _is_judge_me_shop(shop_domain, origin):
    """True when Judge.me answers for the shop (it answers 404 for a shop that is not its customer)."""
    try:
        fetch.fetch_judge_me_store(shop_domain, 1, 1, origin)
    except (ShopifyReviewsNotFound, ShopifyReviewsBadRequest):
        return False
    return True


def _resolve(link, scope):
    html, final = fetch.fetch_store_page(link, f"{scope} page")
    origin = _origin(final)
    host = urlsplit(link).netloc
    facts = parsers.parse_store_page(html)
    product_id = product_name = handle = None
    if scope == PRODUCT:
        handle = product_parts(link)[1]
        if "/products/" not in urlsplit(final).path:
            # A product the store no longer sells is sent on to its home page or a collection.
            raise ShopifyReviewsNotFound(f"product {link} not found: the store sends it on to {final}")
        product_id, product_name = _product_id(facts, host, handle)
        if not product_id:
            raise ShopifyReviewsNotFound(f"{link} is not a product page of a Shopify store")
    elif not facts["apps"]:
        # A home page that loads its review app late: a product page always names it. The store's own
        # product list, else the first product the home page links to (a headless storefront closes the list).
        first = (parsers.first_product_handle(fetch.fetch_store_json(f"{origin}/products.json?limit=1", "product list"))
                 or parsers.product_handle_on_page(html))
        if first:
            more = parsers.parse_store_page(fetch.fetch_store_page(f"{origin}/products/{first}", "product page")[0])
            if more["apps"]:
                # The product page names the shop its review app knows: a home page may name a dev store.
                facts = {**facts, "apps": more["apps"], "myshopify_domain": more["myshopify_domain"] or facts["myshopify_domain"]}
    if not facts["myshopify_domain"] and not facts["apps"]:
        raise ShopifyReviewsNotFound(f"{host} is not a Shopify store")
    if not facts["apps"] and _is_judge_me_shop(facts["myshopify_domain"], origin):
        # A page that loads its widget late (a headless storefront): Judge.me knows a shop by its domain alone.
        facts = {**facts, "apps": {JUDGE_ME: {"shop_domain": facts["myshopify_domain"], "public_token": None}}}
    app = _pick_app(facts["apps"], scope, product_id, origin, link)
    return {
        "app": app,
        "ids": facts["apps"][app],
        "origin": origin,
        "store": {"domain": urlsplit(final).netloc or host, "myshopify_domain": facts["myshopify_domain"],
                  "name": facts["name"], "link": origin},
        "product": {"id": product_id, "handle": handle, "name": product_name, "link": link}
        if scope == PRODUCT else None,
    }


def _resolved(link, scope):
    return cached_call("shopify-reviews.resolve", {"link": link, "scope": scope}, _resolve, ttl.RESOLVE_CACHE)


# ---- a page of reviews, cached --------------------------------------------------------

def _check(app, scope, sort, rating, query, with_media, review_type):
    """Refuse what the store's review app would silently ignore."""
    name, sorts, filters = APP_NAMES[app], APP_SORTS[app][scope], APP_FILTERS[app][scope]
    if sort not in sorts:
        raise ShopifyReviewsBadRequest(
            f"sort={sort} is not offered for {scope} reviews by {name}, the review app of this store: "
            f"use one of {', '.join(sorts)}")
    for param, value in (("rating", rating), ("query", query), ("with_media", with_media)):
        if value and param not in filters:
            raise ShopifyReviewsBadRequest(
                f"{param} is not a filter of {name}'s {scope} reviews, the review app of this store"
                + (f": it takes {', '.join(filters)}" if filters else ": it takes no filter"))
    if review_type and app != JUDGE_ME:
        raise ShopifyReviewsBadRequest(f"type applies to Judge.me stores only; this store runs {name}")


def _reviews_page(resolved, scope, link, page, sort, rating, query, with_media, review_type, walk=None):
    """One page of the list, from the cache or the app. `walk` counts the
    pages this request had to read from the app (next to the page the
    request asked for): a cursor list read far ahead of its cached pages
    stops at config.SHOPIFY_REVIEWS_COLD_PAGES."""
    walk = walk if walk is not None else [0, page]
    key = {"link": link, "scope": scope, "app": resolved["app"], "page": page, "sort": sort, "rating": rating,
           "query": query, "with_media": bool(with_media), "type": review_type}

    def earlier(number):
        return _reviews_page(resolved, scope, link, number, sort, rating, query, with_media, review_type, walk)

    def build(**_):
        walk[0] += 1
        if walk[0] > config.SHOPIFY_REVIEWS_COLD_PAGES:
            raise ShopifyReviewsBadRequest(
                f"page {walk[1]} of this list can only be read after the pages before it: ask for the pages in order")
        product = resolved["product"] or {}
        return providers.reviews_page(resolved["app"], resolved["ids"], scope, product.get("id"), page, sort,
                                      rating, query, with_media, review_type, resolved["origin"], earlier)

    return cached_call("shopify-reviews.reviews", key, build, ttl.REVIEWS_CACHE)


def _summary_of(resolved, scope, link):
    def build(**_):
        first = _reviews_page(resolved, scope, link, 1, "newest", None, None, False, None)
        product = resolved["product"] or {}
        return providers.summary(resolved["app"], resolved["ids"], scope, product.get("id"), resolved["origin"], first)
    return cached_call("shopify-reviews.summary", {"link": link, "scope": scope, "app": resolved["app"]}, build,
                       ttl.SUMMARY_CACHE)


def _envelope(resolved, page=None):
    store = dict(resolved["store"])
    if page and page.get("store_name") and not store["name"]:
        store["name"] = page["store_name"]
    out = {"review_app": resolved["app"], "review_app_name": APP_NAMES[resolved["app"]], "store": store}
    if resolved["product"]:
        product = dict(resolved["product"])
        listed = (page or {}).get("product") or {}
        product["name"] = product["name"] or listed.get("name")
        out["product"] = product
    return out


def _reviews(link, scope, page, sort, rating=None, query=None, with_media=None, review_type=None):
    resolved = _resolved(link, scope)
    _check(resolved["app"], scope, sort, rating, query, with_media, review_type)
    result = _reviews_page(resolved, scope, link, page, sort, rating, query, with_media, review_type)
    filtered = bool(rating or query or with_media or review_type)
    summary = result["summary"]
    total = result["total_count"]
    if not filtered and (summary is None or summary["average_rating"] is None or total is None):
        # The page does not print the rating (Okendo, Stamped products, Judge.me stores): the cached summary does.
        try:
            summary = _summary_of(resolved, scope, link)
        except (ShopifyReviewsUpstreamError, ShopifyReviewsNotFound, ShopifyReviewsBadRequest):
            pass    # the summary is extra: a failing summary call never costs the caller the reviews
    if total is None and summary and not filtered:
        total = summary["review_count"]
    reachable = result["reachable"] if result["reachable"] is not None else total
    per_page = result["per_page"]
    total_pages = -(-reachable // per_page) if reachable is not None else None
    return {
        **_envelope(resolved, result),
        "sort": sort,
        "average_rating": summary["average_rating"] if summary and not filtered else None,
        "review_count": None if filtered else (summary["review_count"] if summary and summary["review_count"] is not None
                                               else total),
        "reviews": result["reviews"],
        "pagination": {"page": page, "items_per_page": per_page, "total_pages": total_pages, "total_count": total,
                       "has_next": result["has_next"]},
    }


# ---- products/* and stores/* ---------------------------------------------------------

def products_reviews(product, page=1, sort="newest", rating=None, query=None, with_media=None):
    """One page of a product's reviews, from the review app its store runs."""
    return _reviews(product, PRODUCT, page, sort, rating, query, with_media)


def products_summary(product):
    """A product's rating, review count, star histogram and what the app says about its reviews."""
    resolved = _resolved(product, PRODUCT)
    return {**_envelope(resolved), **_summary_of(resolved, PRODUCT, product)}


def stores_reviews(store, page=1, sort="newest", rating=None, query=None, with_media=None, type=None):
    """One page of every review of a store, each with the product it is for."""
    return _reviews(f"https://{store}/", STORE, page, sort, rating, query, with_media, type)


def stores_summary(store):
    """Which review app a store runs, with its totals."""
    link = f"https://{store}/"
    resolved = _resolved(link, STORE)
    return {**_envelope(resolved), **_summary_of(resolved, STORE, link)}


# ---- the Shopify App Store -----------------------------------------------------------

def _past_end_is_empty(page, fn):
    """The store answers a page past the end of a list with its not-found page."""
    try:
        return fn()
    except ShopifyReviewsNotFound:
        if page > 1:
            return None
        raise


def _app_reviews(app, page, sort, rating):
    params = {}
    if APP_REVIEW_SORTS[sort]:
        params["sort_by"] = APP_REVIEW_SORTS[sort]
    if rating:
        params["ratings[]"] = rating
    if page > 1:
        params["page"] = page
    label = f"App Store app {app}"
    text = _past_end_is_empty(page, lambda: fetch.fetch_app_store(f"/{app}/reviews", params, label))
    if text is None:   # past the end: the app itself still answers its first page
        first = cached_call("shopify-reviews.app-reviews", {"app": app, "page": 1, "sort": sort, "rating": rating},
                            _app_reviews, ttl.APP_REVIEWS_CACHE)
        return {"app": first["app"], "reviews": [], "pagination": {**first["pagination"], "page": page, "has_next": False}}
    result = appstore.parse_app_reviews(text, app, page)
    info = result["app"]
    if rating:
        total = next((h["count"] for h in info["rating_histogram"] or [] if h["rating"] == rating), None)
    else:
        total = info["review_count"]
    result["pagination"]["total_count"] = total
    if total is not None and sort == "newest":
        result["pagination"]["total_pages"] = -(-total // appstore.REVIEWS_PER_PAGE)
        result["pagination"]["has_next"] = bool(result["reviews"]) and page * appstore.REVIEWS_PER_PAGE < total
    return result


def apps_reviews(**data):
    """One page of 10 reviews of an App Store app."""
    return cached_call("shopify-reviews.app-reviews", data, _app_reviews, ttl.APP_REVIEWS_CACHE)


def _app_details(app):
    text = fetch.fetch_app_store(f"/{app}", None, f"App Store app {app}")
    return appstore.parse_app_details(text, app, support_email=config.SHOPIFY_REVIEWS_SUPPORT_EMAIL)


def apps_details(app):
    """An App Store listing: pricing plans, rating, developer, categories, languages.
    Cached by the route (contact_client.with_website_contacts), not here."""
    return _app_details(app)


def _apps_search(query, page, sort, category, feature, built_for_shopify):
    params = {"q": query}
    if page > 1:
        params["page"] = page
    if APP_SEARCH_SORTS[sort]:
        params["sort_by"] = APP_SEARCH_SORTS[sort]
    if category:
        params["categories[]"] = category
    if feature:
        params["features[]"] = feature
    if built_for_shopify:
        params["programs[]"] = "built_for_shopify"
    text = _past_end_is_empty(page, lambda: fetch.fetch_app_store("/search", params, "App Store search", frame=True,
                                                                  past_end=(422,)))
    listed = appstore.parse_app_list(text, page)
    pagination = listed["pagination"]
    if pagination["total_pages"] is not None and pagination["total_pages"] > MAX_SEARCH_PAGE:
        # The search answers its first 200 pages only, whatever the count it prints: the list ends there.
        pagination["total_pages"] = MAX_SEARCH_PAGE
        pagination["has_next"] = pagination["has_next"] and page < MAX_SEARCH_PAGE
    return {"query": query, **listed}


def apps_search(**data):
    """Search the App Store: 24 apps a page, the store's ads left out."""
    return cached_call("shopify-reviews.app-search", data, _apps_search, ttl.APP_SEARCH_CACHE)


def _apps_suggestions(query):
    return appstore.parse_suggestions(fetch.fetch_app_store_suggestions(query), query)


def apps_suggestions(**data):
    """What the App Store's search box suggests for the start of a search."""
    return cached_call("shopify-reviews.app-suggestions", data, _apps_suggestions, ttl.SUGGESTIONS_CACHE)


def _categories_apps(category, page, sort, built_for_shopify):
    params = {}
    if page > 1:
        params["page"] = page
    if CATEGORY_SORTS[sort]:
        params["sort_by"] = CATEGORY_SORTS[sort]
    if built_for_shopify:
        params["programs[]"] = "built_for_shopify"
    label = f"App Store category {category}"
    try:
        text = _past_end_is_empty(page, lambda: fetch.fetch_app_store(f"/categories/{category}/all", params, label))
    except ShopifyReviewsNotFound:
        # A top category (marketing-and-conversion) has no full list: its page shows its picks.
        text = fetch.fetch_app_store(f"/categories/{category}", params, label)
    listed = appstore.parse_app_list(text, page)
    return {"category": appstore.parse_category(text, category) if text else {"slug": category}, **listed}


def categories_apps(**data):
    """The apps of an App Store category, 24 a page."""
    return cached_call("shopify-reviews.category", data, _categories_apps, ttl.CATEGORY_CACHE)


def _developers_apps(developer):
    label = f"App Store developer {developer}"
    result = appstore.parse_developer(fetch.fetch_app_store(f"/partners/{developer}", None, label), developer)
    pages = min(-(-result["developer"]["app_count"] // appstore.CARDS_PER_PAGE), DEVELOPER_PAGES)
    seen = {app["handle"] for app in result["apps"]}
    for page in range(2, pages + 1):    # the page lists 24 apps at a time (Shopify's own: 36 on 2 pages)
        more = appstore.parse_developer(fetch.fetch_app_store(f"/partners/{developer}", {"page": page}, label), developer)
        result["apps"] += [app for app in more["apps"] if app["handle"] not in seen]
        seen.update(app["handle"] for app in more["apps"])
    return result


def developers_apps(**data):
    """Every app a developer lists on the App Store."""
    return cached_call("shopify-reviews.developer", data, _developers_apps, ttl.DEVELOPER_CACHE)
