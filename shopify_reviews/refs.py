"""Reference resolvers and the sort / filter tables for /shopify-reviews/*.

ONE param per input, a bare id or a full link:

    product     a product link on any Shopify store
                (https://bravelittleones.com/products/cookies-and-milk-zip-romper)
    store       a store domain (bravelittleones.com) or any link on the store
    app         a Shopify App Store handle (judgeme) or an apps.shopify.com link
    category    an App Store category slug or its link
    developer   an App Store partner slug (judge-me) or its link

What each review app's own call accepts was measured on 2026-11-28 and
2026-12-02 (the sort and filter tables below): a value an app would
silently ignore is refused with a 400 that names what it does take.
"""
import re
from urllib.parse import urlsplit

APP_STORE = "https://apps.shopify.com"

JUDGE_ME, OKENDO, YOTPO, STAMPED, LOOX = "judge_me", "okendo", "yotpo", "stamped", "loox"
REVIEW_APPS = (JUDGE_ME, OKENDO, YOTPO, STAMPED, LOOX)
APP_NAMES = {JUDGE_ME: "Judge.me", OKENDO: "Okendo", YOTPO: "Yotpo", STAMPED: "Stamped", LOOX: "Loox"}

SORTS = ("newest", "oldest", "highest_rating", "lowest_rating", "most_helpful", "with_media", "featured")
PRODUCT, STORE = "product", "store"

# {app: {scope: {public sort: the app's own tokens}}}. Judge.me: (sort_by, sort_dir);
# Okendo: orderBy; Yotpo: (sort, direction); Stamped: sortReviews; Loox: sort.
_JUDGE_ME_SORTS = {
    "newest": ("created_at", None), "highest_rating": ("rating", "desc"), "lowest_rating": ("rating", "asc"),
    "most_helpful": ("most_helpful", None), "with_media": ("pictures_first", None)}
_OKENDO_SORTS = {
    "newest": "date desc", "oldest": "date asc", "highest_rating": "rating desc", "lowest_rating": "rating asc",
    "most_helpful": "helpful desc", "with_media": "has_media desc"}
_YOTPO_SORTS = {
    "newest": ("date", None), "highest_rating": ("rating", "desc"), "lowest_rating": ("rating", "asc"),
    "with_media": ("images", None)}
# Stamped's tokens are the values of its widget's sort control, written with a hyphen (fixtures/stamped_widget.json);
# a value it does not know is answered in the default order, with no error (2026-11-28: "nonsense" = no sort).
_STAMPED_SORTS = {
    "newest": "recent", "highest_rating": "highest-rating", "lowest_rating": "lowest-rating",
    "most_helpful": "most-votes", "with_media": "photos", "featured": "featured"}
_LOOX_SORTS = {
    "newest": "newest", "highest_rating": "highest_ratings", "lowest_rating": "lowest_ratings",
    "featured": "featured"}
APP_SORTS = {
    # The store feed ignores sort_dir=asc on created_at, so `oldest` is a product sort only.
    JUDGE_ME: {PRODUCT: {**_JUDGE_ME_SORTS, "oldest": ("created_at", "asc")}, STORE: _JUDGE_ME_SORTS},
    OKENDO: {PRODUCT: _OKENDO_SORTS, STORE: _OKENDO_SORTS},
    YOTPO: {PRODUCT: {**_YOTPO_SORTS, "oldest": ("date", "asc"), "featured": ("smart", None)}, STORE: _YOTPO_SORTS},
    STAMPED: {PRODUCT: _STAMPED_SORTS, STORE: _STAMPED_SORTS},
    LOOX: {PRODUCT: _LOOX_SORTS, STORE: _LOOX_SORTS},
}
# Which filters each app's call reads, per scope (the others are ignored upstream).
APP_FILTERS = {
    JUDGE_ME: {PRODUCT: ("rating", "query", "with_media"), STORE: ("rating", "query", "with_media")},
    OKENDO: {PRODUCT: ("rating", "query"), STORE: ()},
    YOTPO: {PRODUCT: ("rating", "query", "with_media"), STORE: ("rating",)},
    STAMPED: {PRODUCT: ("rating", "with_media"), STORE: ("rating", "with_media")},
    LOOX: {PRODUCT: ("rating",), STORE: ("rating",)},
}

# The App Store's own tokens.
APP_REVIEW_SORTS = {"relevant": None, "newest": "newest"}
APP_SEARCH_SORTS = {"relevance": None, "popular": "popular", "newest": "newest"}
CATEGORY_SORTS = {"popular": None, "newest": "newest"}
SEARCH_CATEGORIES = ("finding-products", "marketing-and-conversion", "orders-and-shipping", "sales-channels",
                     "selling-products", "store-design", "store-management")
SEARCH_FEATURES = ("checkout", "customer-account", "point-of-sale")

_HOST_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
_HANDLE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,254}$")
_PRODUCT_HANDLE_RE = re.compile(r"^[^\s/?#]{1,255}$")
# First path segments of apps.shopify.com that are not an app.
_NOT_AN_APP = {"categories", "partners", "search", "stories", "collections", "sitemap", "extensions", "reviews",
               "login", "partner", "cdn", "ads", "browse"}


def _split(value):
    """A link, with or without its scheme -> (host, path segments)."""
    text = value.strip()
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    parts = urlsplit(text)
    host = (parts.hostname or "").lower().rstrip(".")
    return host, [s for s in parts.path.split("/") if s]


def _host(value, what):
    host, segments = _split(value)
    if not _HOST_RE.match(host):
        raise ValueError(f"{what} must be a store domain or a link on the store, e.g. bravelittleones.com")
    return host, segments


def resolve_store(value):
    """A store domain or any link on the store -> its host ('bravelittleones.com')."""
    host, _ = _host(value, "store")
    if host == "apps.shopify.com":
        raise ValueError("store must be a Shopify store's own domain; for an App Store app use the apps endpoints")
    return host


def resolve_product(value):
    """A product link on a Shopify store -> 'https://<host>/products/<handle>'."""
    example = "https://bravelittleones.com/products/cookies-and-milk-zip-romper"
    try:
        host, segments = _host(value, "product")
    except ValueError:
        raise ValueError(f"product must be a product link of a Shopify store, e.g. {example}")
    # The last /products/ with a handle after it: a collection can be called "products" too.
    marks = [i for i, segment in enumerate(segments[:-1]) if segment == "products"]
    if not marks:
        raise ValueError(f"product must be a product link of a Shopify store, e.g. {example}")
    handle = segments[marks[-1] + 1]
    handle = re.sub(r"\.(js|json)$", "", handle)
    if not _PRODUCT_HANDLE_RE.match(handle):
        raise ValueError(f"product must be a product link of a Shopify store, e.g. {example}")
    return f"https://{host}/products/{handle}"


def product_parts(link):
    """'https://<host>/products/<handle>' -> (host, handle)."""
    host, segments = _split(link)
    return host, segments[-1]


def _app_store_slug(value, what, marker, example):
    """A bare slug, or the segment after `marker` in an apps.shopify.com link."""
    text = value.strip()
    if "/" in text or "." in text:
        host, segments = _split(text)
        if host != "apps.shopify.com":
            raise ValueError(f"{what} must be {example} or an apps.shopify.com link")
        if marker is None:
            slug = segments[0] if segments else ""
            if slug in _NOT_AN_APP:
                slug = ""
        else:
            slug = segments[segments.index(marker) + 1] if marker in segments[:-1] else ""
    else:
        slug = text
    slug = slug.lower()
    if not _HANDLE_RE.match(slug) or (marker is None and slug in _NOT_AN_APP):
        raise ValueError(f"{what} must be {example} or an apps.shopify.com link")
    return slug


def resolve_app(value):
    """An App Store handle ('judgeme') or an app link (its reviews page too) -> the handle."""
    return _app_store_slug(value, "app", None, "an app handle such as judgeme")


def resolve_category(value):
    """An App Store category slug or a /categories/<slug> link -> the slug."""
    return _app_store_slug(value, "category", "categories",
                           "a category slug such as marketing-and-conversion-social-trust-product-reviews")


def resolve_developer(value):
    """An App Store partner slug ('judge-me') or a /partners/<slug> link -> the slug."""
    return _app_store_slug(value, "developer", "partners", "a partner slug such as judge-me")


def app_link(handle):
    return f"{APP_STORE}/{handle}"


def app_reviews_link(handle):
    return f"{APP_STORE}/{handle}/reviews"


def category_link(slug):
    return f"{APP_STORE}/categories/{slug}"


def developer_link(slug):
    return f"{APP_STORE}/partners/{slug}"
