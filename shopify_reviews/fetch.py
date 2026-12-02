"""Shopify reviews transport: plain curl_cffi with browser-impersonated TLS.
No browser, no cookies, no token. One session per thread on the exit the
knob names (config.SHOPIFY_REVIEWS_EXIT: the server's own IP passed every
surface in the pod probes of 2026-11-28 and 2026-12-02); a retryable
failure drops the session, so the retry rides a fresh connection or exit.

Seven upstream surfaces, each sent as the site's own page sends it:

  * STORE PAGE  GET https://<store>/products/<handle> (or the home page):
    the page a visitor opens. It names the store's myshopify domain, the
    product id and the public id of the review app it runs.
    GET https://<myshopify domain>/products/<handle>.js is the store's own
    product JSON (the id of a headless store's product).

  * JUDGE.ME    GET api.judge.me/reviews/reviews_for_widget (one product)
    and /reviews/all_reviews_js_based (the whole store). Up to 30 (25)
    reviews a page. An unknown shop or product answers 404, empty body.

  * OKENDO      GET api.okendo.io/v1/stores/<subscriber>/...: reviews
    (100 a page, a cursor in nextUrl), review_aggregate, reviews_keywords.

  * YOTPO       GET api-cdn.yotpo.com/v3/storefront/store/<app key>/...
    /reviews, 150 a page; the same link as POST with a JSON body filters
    it. page x size above 10,000 answers 400 "page exceeds the result
    window", which is the end of the list here.

  * STAMPED     GET stamped.io/api/widget/reviews (100 a page; minRating=1
    or only 5-star reviews come back) and /api/widget (one product's
    summary).

  * LOOX        GET loox.io/widget/<id>/reviews[/<product id>]: an HTML
    page of up to 50 reviews. An unknown id answers 400 "Sorry".

  * APP STORE   GET apps.shopify.com/...: server-rendered pages. The
    search results are a frame the page loads with the header
    `turbo-frame: search_page`. A search page past the 200th answers 422.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  ShopifyReviewsUpstreamError  transport failure / 5xx     — retryable
  ShopifyReviewsBlocked        403 / 429 / challenge page  — retryable
  ShopifyReviewsBadRequest     upstream 400                — never retried
  ShopifyReviewsNotFound       unknown store / product / app — never retried
"""
import json
import os
import sys
import threading

# Allow direct execution (python shopify_reviews/fetch.py): flat imports
# resolve like under the server. Idempotent when imported normally.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
import egress
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import responses, retry, sessions
from scraper_utils.pages import is_challenged as _is_challenged
from shopify_reviews.refs import APP_STORE

IMPERSONATE = "chrome"
PAGE_TIMEOUT = 30     # a store's product page is up to ~1.2 MB
API_TIMEOUT = 20

JUDGE_ME_API = "https://api.judge.me/reviews"
OKENDO_API = "https://api.okendo.io/v1"
YOTPO_API = "https://api-cdn.yotpo.com/v3/storefront/store"
STAMPED_API = "https://stamped.io/api"
LOOX_SITE = "https://loox.io"

# A page a visitor opens (store pages, App Store pages, the Loox widget page).
PAGE_HEADERS = {
    "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,image/webp,"
               "image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"),
    "priority": "u=0, i",
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "sec-fetch-user": "?1",
    "upgrade-insecure-requests": "1",
}
# The App Store's search results: the frame the search page loads.
SEARCH_FRAME_HEADERS = {**PAGE_HEADERS, "turbo-frame": "search_page"}
# A review app's call, made by its widget on the store's page (cross-site).
_WIDGET_HEADERS = {
    "priority": "u=1, i",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "cross-site",
}
JUDGE_ME_HEADERS = {"accept": "*/*", **_WIDGET_HEADERS}
OKENDO_HEADERS = {"accept": "*/*", **_WIDGET_HEADERS}
YOTPO_HEADERS = {"accept": "application/json", "content-type": "application/json", **_WIDGET_HEADERS}
STAMPED_HEADERS = {"accept": "application/json, text/javascript, */*; q=0.01", **_WIDGET_HEADERS}
JSON_HEADERS = {"accept": "application/json, text/javascript, */*; q=0.01", "x-requested-with": "XMLHttpRequest",
                "priority": "u=1, i", "sec-fetch-dest": "empty", "sec-fetch-mode": "cors",
                "sec-fetch-site": "same-origin"}

_YOTPO_PAST_END = "page exceeds the result window"


class ShopifyReviewsUpstreamError(UpstreamError):
    """Transport failure or 5xx — retryable."""


class ShopifyReviewsBlocked(ShopifyReviewsUpstreamError, Blocked):
    """403 / 429 or a challenge page where data was expected — retryable."""


class ShopifyReviewsBadRequest(BadRequest):
    """Upstream 400 — never retried."""


class ShopifyReviewsNotFound(NotFound):
    """Store, product, app, category or developer does not exist — never retried."""


# One session per request thread: a curl handle must not be shared across
# threads; every call here is stateless, so a thread-lifetime session with
# keep-alive is enough.
_local = threading.local()


def _session():
    return sessions.thread_session(
        _local, lambda: egress.exit_session(config.SHOPIFY_REVIEWS_EXIT, impersonate=IMPERSONATE))


def _drop_session():
    """Close the thread's session so a poisoned keep-alive connection dies."""
    sessions.drop(_local)


def _retrying(fn):
    """Run fn() under the shared retry policy (ShopifyReviewsUpstreamError
    only; NotFound / BadRequest surface immediately)."""
    return retry.run(fn, config, ShopifyReviewsUpstreamError, lambda e: _drop_session())


def _classify(resp, label):
    """Map an HTTP response to the error taxonomy; return the body text."""
    return responses.classify(resp, label, ShopifyReviewsNotFound, ShopifyReviewsBadRequest,
                              ShopifyReviewsBlocked, ShopifyReviewsUpstreamError)


def _send(method, url, label, *, params=None, headers=None, body=None, timeout=API_TIMEOUT):
    """One request -> the response. A host that does not exist is NotFound."""
    kwargs = {"params": params, "headers": headers, "timeout": timeout, "allow_redirects": True}
    if body is not None:
        kwargs["data"] = json.dumps(body)
    try:
        return _session().request(method, url, **kwargs)
    except Exception as e:
        text = f"{type(e).__name__}: {e}"
        if "resolve host" in text.lower():
            raise ShopifyReviewsNotFound(f"{label} not found: the domain does not exist")
        raise ShopifyReviewsUpstreamError(f"request failed: {text[:200]}")


def _widget_headers(base, origin):
    """A widget call's headers, on the store page it was made from."""
    return {**base, "origin": origin, "referer": origin + "/"} if origin else dict(base)


def _json(resp, label):
    try:
        return resp.json()
    except Exception:
        raise ShopifyReviewsBlocked(f"non-JSON answer for {label}: {resp.text[:120]!r}")


# ---- the store's own pages -------------------------------------------------------

def fetch_store_page(url, label="store page"):
    """GET a page of the store as a visitor does -> (html, the address it ended on)."""
    def once():
        resp = _send("GET", url, label, headers=PAGE_HEADERS, timeout=PAGE_TIMEOUT)
        if _is_challenged(resp.status_code, resp.headers, resp.text):
            raise ShopifyReviewsBlocked(f"challenge page for {label}")
        return _classify(resp, label), str(resp.url)
    return _retrying(once)


def fetch_store_json(url, label="store data"):
    """GET one of the store's own JSON files (/products/<handle>.js,
    /products.json) -> the decoded JSON, or None when the store does not
    serve it (a headless storefront answers 404 there)."""
    def once():
        resp = _send("GET", url, label, headers=JSON_HEADERS)
        if resp.status_code in (404, 401, 403):
            return None
        _classify(resp, label)
        try:
            return resp.json()
        except Exception:
            return None
    return _retrying(once)


# ---- Judge.me ----------------------------------------------------------------------

def _judge_me(path, params, label, origin):
    def once():
        resp = _send("GET", f"{JUDGE_ME_API}/{path}", label, params=params,
                     headers=_widget_headers(JUDGE_ME_HEADERS, origin))
        _classify(resp, label)
        return _json(resp, label)
    return _retrying(once)


def fetch_judge_me_product(shop_domain, product_id, page, per_page, origin=None, **filters):
    """One page of a product's Judge.me reviews. `filters`: sort_by, sort_dir,
    filter_rating, search. An unknown shop or product raises NotFound."""
    params = {"product_id": product_id, "page": page, "per_page": per_page, "shop_domain": shop_domain,
              "platform": "shopify", **{k: v for k, v in filters.items() if v is not None}}
    return _judge_me("reviews_for_widget", params, f"Judge.me reviews of product {product_id}", origin)


def fetch_judge_me_store(shop_domain, page, per_page, origin=None, **filters):
    """One page of every Judge.me review of a store. `filters`: sort_by,
    sort_dir, filter_rating, search, review_type."""
    params = {"widget_type": "all-reviews-widget", "page": page, "per_page": per_page,
              "shop_domain": shop_domain, "platform": "shopify",
              **{k: v for k, v in filters.items() if v is not None}}
    return _judge_me("all_reviews_js_based", params, f"Judge.me reviews of {shop_domain}", origin)


def fetch_judge_me_widget(shop_domain, public_token, product_id, origin=None):
    """Judge.me's cached widget of one product (the call the store's page
    makes itself): its markup carries the average and the star histogram.
    None when Judge.me does not serve it."""
    label = f"Judge.me widget of product {product_id}"

    def once():
        resp = _send("GET", f"https://cache.judge.me/widgets/shopify/{shop_domain}", label,
                     params={"public_token": public_token, "review_widget_product_ids": product_id},
                     headers=_widget_headers(JUDGE_ME_HEADERS, origin))
        if resp.status_code in (400, 401, 403, 404):
            return None
        _classify(resp, label)
        return _json(resp, label)
    return _retrying(once)


# ---- Okendo ------------------------------------------------------------------------

def fetch_okendo(path, params=None, origin=None, label="Okendo"):
    """GET api.okendo.io/v1<path> -> JSON. `path` is '/stores/<id>/...' or a
    nextUrl the previous page returned (it carries its own query)."""
    def once():
        resp = _send("GET", OKENDO_API + path, label, params=params,
                     headers=_widget_headers(OKENDO_HEADERS, origin))
        _classify(resp, label)
        return _json(resp, label)
    return _retrying(once)


# ---- Yotpo -------------------------------------------------------------------------

def fetch_yotpo(app_key, path, params=None, body=None, origin=None, label="Yotpo"):
    """GET (or, with a filter body, POST) .../store/<app key><path> -> JSON.
    None when the page is past Yotpo's 10,000-review window."""
    def once():
        resp = _send("POST" if body else "GET", f"{YOTPO_API}/{app_key}{path}", label, params=params,
                     body=body or None, headers=_widget_headers(YOTPO_HEADERS, origin))
        if resp.status_code == 400 and _YOTPO_PAST_END in resp.text:
            return None
        _classify(resp, label)
        return _json(resp, label)
    return _retrying(once)


# ---- Stamped -----------------------------------------------------------------------

def fetch_stamped(path, params, origin=None, label="Stamped"):
    """GET stamped.io/api<path> -> JSON ('/widget/reviews', '/widget')."""
    def once():
        resp = _send("GET", STAMPED_API + path, label, params=params,
                     headers=_widget_headers(STAMPED_HEADERS, origin))
        _classify(resp, label)
        return _json(resp, label)
    return _retrying(once)


# ---- Loox --------------------------------------------------------------------------

def fetch_loox(loox_id, product_id=None, params=None, label="Loox"):
    """GET the Loox widget page of a store (or of one product) -> HTML.
    An id Loox does not know answers 400 "Sorry": NotFound."""
    url = f"{LOOX_SITE}/widget/{loox_id}/reviews" + (f"/{product_id}" if product_id else "")

    def once():
        resp = _send("GET", url, label, params=params, headers=PAGE_HEADERS)
        if resp.status_code == 400:
            raise ShopifyReviewsNotFound(f"{label} not found")
        return _classify(resp, label)
    return _retrying(once)


# ---- the Shopify App Store ---------------------------------------------------------

def fetch_app_store(path, params=None, label="App Store page", frame=False, past_end=()):
    """GET an apps.shopify.com page -> HTML. `frame` asks for the search
    results frame. A status in `past_end` (the search answers 422 past its
    200th page) returns None: the page is past the end of the list."""
    def once():
        resp = _send("GET", APP_STORE + path, label, params=params,
                     headers=SEARCH_FRAME_HEADERS if frame else PAGE_HEADERS, timeout=PAGE_TIMEOUT)
        if resp.status_code in past_end:
            return None
        return _classify(resp, label)
    return _retrying(once)


def fetch_app_store_suggestions(query):
    """GET /search/autocomplete?q= -> the JSON the search box shows."""
    label = "App Store suggestions"

    def once():
        resp = _send("GET", APP_STORE + "/search/autocomplete", label, params={"q": query},
                     headers={**JSON_HEADERS, "referer": APP_STORE + "/"})
        _classify(resp, label)
        return _json(resp, label)
    return _retrying(once)
