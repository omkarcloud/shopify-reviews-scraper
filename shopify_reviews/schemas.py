"""Marshmallow request schemas for every /shopify-reviews/* route.

ONE param per input, a bare id or a full link (shopify_reviews/refs.py):

    product     a product link on any Shopify store
    store       a store domain, or any link on the store
    app         an App Store handle (judgeme) or an apps.shopify.com link
    category    an App Store category slug, or its link
    developer   an App Store partner slug (judge-me), or its link

The review endpoints serve whichever review app the store runs (Judge.me,
Okendo, Yotpo, Stamped or Loox). Each app has its own sorts and filters:
a `sort`, `rating`, `query`, `with_media` or `type` the store's app does
not have answers 400 naming the ones it does (api.py), never an
unfiltered list.
"""
from schema_fields import BaseSchema, ChoiceField, Flag, PageField, PositiveInt, QueryField, RefField, StrippedString
from scraper_utils.schema import max_length
from shopify_reviews import refs

MAX_REVIEW_PAGE = 5000        # a store with 500,000 reviews at 100 a page
MAX_APP_REVIEW_PAGE = 20000   # Judge.me's own listing has 5,109 pages of 10
MAX_SEARCH_PAGE = 200         # the App Store's search answers 422 past it (2026-12-02)
MAX_CATEGORY_PAGE = 500


class ProductRefField(RefField):
    resolver = staticmethod(refs.resolve_product)


class StoreRefField(RefField):
    resolver = staticmethod(refs.resolve_store)


class AppRefField(RefField):
    resolver = staticmethod(refs.resolve_app)


class CategoryRefField(RefField):
    resolver = staticmethod(refs.resolve_category)


class DeveloperRefField(RefField):
    resolver = staticmethod(refs.resolve_developer)


def _sort():
    return ChoiceField(list(refs.SORTS), load_default="newest", metadata={
        "description": "review order: newest, oldest, highest_rating, lowest_rating, most_helpful, with_media "
                       "(reviews with photos first) or featured; each review app offers some of them"})


def _rating():
    return PositiveInt(max_value=5, metadata={"description": "only reviews with this many stars (1-5)"})


def _query():
    return StrippedString(load_default=None, validate=max_length(100), metadata={
        "description": "only reviews whose text holds these words (Judge.me, Okendo and Yotpo)"})


def _with_media():
    return Flag(metadata={"description": "true = only reviews with photos (Judge.me, Yotpo and Stamped)"})


class ProductReviewsSchema(BaseSchema):
    product = ProductRefField(required=True, metadata={
        "description": "product link on a Shopify store, e.g. https://bravelittleones.com/products/cookies-and-milk-zip-romper"})
    page = PageField(max_page=MAX_REVIEW_PAGE, metadata={"description": "page of reviews, starting at 1"})
    sort = _sort()
    rating = _rating()
    query = _query()
    with_media = _with_media()


class ProductSchema(BaseSchema):
    product = ProductRefField(required=True, metadata={
        "description": "product link on a Shopify store, e.g. https://bravelittleones.com/products/cookies-and-milk-zip-romper"})


class StoreReviewsSchema(BaseSchema):
    store = StoreRefField(required=True, metadata={
        "description": "store domain (bravelittleones.com) or any link on the store"})
    page = PageField(max_page=MAX_REVIEW_PAGE, metadata={"description": "page of reviews, starting at 1"})
    sort = _sort()
    rating = _rating()
    query = _query()
    with_media = _with_media()
    type = ChoiceField(["product", "store"], metadata={
        "description": "only reviews of products, or only reviews of the store itself (Judge.me stores)"})


class StoreSchema(BaseSchema):
    store = StoreRefField(required=True, metadata={
        "description": "store domain (bravelittleones.com) or any link on the store"})


class AppReviewsSchema(BaseSchema):
    app = AppRefField(required=True, metadata={
        "description": "App Store handle (judgeme) or an apps.shopify.com app link"})
    page = PageField(max_page=MAX_APP_REVIEW_PAGE, metadata={"description": "page of 10 reviews, starting at 1"})
    sort = ChoiceField(list(refs.APP_REVIEW_SORTS), load_default="newest", metadata={
        "description": "newest (reaches every review) or relevant (the store's own default order)"})
    rating = _rating()


class AppSchema(BaseSchema):
    app = AppRefField(required=True, metadata={
        "description": "App Store handle (judgeme) or an apps.shopify.com app link"})


class AppSearchSchema(BaseSchema):
    query = QueryField(metadata={"description": "words to search the App Store for"})
    page = PageField(max_page=MAX_SEARCH_PAGE, metadata={"description": "page of 24 apps, starting at 1 (200 at most)"})
    sort = ChoiceField(list(refs.APP_SEARCH_SORTS), load_default="relevance", metadata={
        "description": "relevance, popular or newest"})
    category = ChoiceField(list(refs.SEARCH_CATEGORIES), metadata={
        "description": "only apps of one top category, e.g. marketing-and-conversion"})
    feature = ChoiceField(list(refs.SEARCH_FEATURES), metadata={
        "description": "only apps that work with checkout, customer-account or point-of-sale"})
    built_for_shopify = Flag(metadata={"description": "true = only apps with the Built for Shopify badge"})


class AppSuggestionsSchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "the start of a search, e.g. rev"})


class CategoryAppsSchema(BaseSchema):
    category = CategoryRefField(required=True, metadata={
        "description": "category slug (marketing-and-conversion-social-trust-product-reviews) or its link"})
    page = PageField(max_page=MAX_CATEGORY_PAGE, metadata={"description": "page of 24 apps, starting at 1"})
    sort = ChoiceField(list(refs.CATEGORY_SORTS), load_default="popular", metadata={"description": "popular or newest"})
    built_for_shopify = Flag(metadata={"description": "true = only apps with the Built for Shopify badge"})


class DeveloperSchema(BaseSchema):
    developer = DeveloperRefField(required=True, metadata={
        "description": "partner slug (judge-me) or an apps.shopify.com/partners link"})
