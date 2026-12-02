"""Offline tests for the /shopify-reviews/* request schemas: accepted forms,
rejected forms and the error message."""
import pytest

from schema_fields import load_query
from shopify_reviews import schemas

PRODUCT = "https://bravelittleones.com/products/cookies-and-milk-zip-romper"


def ok(schema, query):
    loaded, error = load_query(schema, query)
    assert error is None, error
    return loaded


def bad(schema, query, field):
    loaded, error = load_query(schema, query)
    assert loaded is None and field in error["errors"], error
    return error["errors"][field][0]


def test_product_reviews_defaults_and_forms():
    loaded = ok(schemas.ProductReviewsSchema, {"product": "bravelittleones.com/products/cookies-and-milk-zip-romper?variant=2"})
    assert loaded == {"product": PRODUCT, "page": 1, "sort": "newest", "rating": None, "query": None, "with_media": None}
    loaded = ok(schemas.ProductReviewsSchema, {"product": PRODUCT, "page": "3", "sort": "Lowest_Rating", "rating": "2",
                                               "query": "  very  soft ", "with_media": "true"})
    assert loaded["page"] == 3 and loaded["sort"] == "lowest_rating" and loaded["rating"] == 2
    assert loaded["query"] == "very soft" and loaded["with_media"] is True


def test_product_reviews_rejects():
    assert "product must be a product link" in bad(schemas.ProductReviewsSchema, {"product": "hello"}, "product")
    bad(schemas.ProductReviewsSchema, {}, "product")
    bad(schemas.ProductReviewsSchema, {"product": PRODUCT, "sort": "nonsense"}, "sort")
    bad(schemas.ProductReviewsSchema, {"product": PRODUCT, "rating": "6"}, "rating")
    bad(schemas.ProductReviewsSchema, {"product": PRODUCT, "rating": "0"}, "rating")
    bad(schemas.ProductReviewsSchema, {"product": PRODUCT, "page": "0"}, "page")
    bad(schemas.ProductReviewsSchema, {"product": PRODUCT, "page": str(schemas.MAX_REVIEW_PAGE + 1)}, "page")
    bad(schemas.ProductReviewsSchema, {"product": PRODUCT, "with_media": "maybe"}, "with_media")
    bad(schemas.ProductReviewsSchema, {"product": PRODUCT, "query": "x" * 101}, "query")
    bad(schemas.ProductReviewsSchema, {"product": PRODUCT, "limit": "5"}, "limit")   # an unknown param is refused
    assert ok(schemas.ProductSchema, {"product": PRODUCT}) == {"product": PRODUCT}


def test_store_schemas():
    loaded = ok(schemas.StoreReviewsSchema, {"store": "https://www.brooklinen.com/collections/all", "type": "Store"})
    assert loaded["store"] == "www.brooklinen.com" and loaded["type"] == "store" and loaded["sort"] == "newest"
    assert ok(schemas.StoreSchema, {"store": "ledisa.com"}) == {"store": "ledisa.com"}
    assert "store must be a store domain" in bad(schemas.StoreSchema, {"store": "x"}, "store")
    bad(schemas.StoreReviewsSchema, {"store": "ledisa.com", "type": "shop"}, "type")
    bad(schemas.StoreSchema, {"store": "https://apps.shopify.com/judgeme"}, "store")


def test_app_schemas():
    loaded = ok(schemas.AppReviewsSchema, {"app": "https://apps.shopify.com/judgeme/reviews"})
    assert loaded == {"app": "judgeme", "page": 1, "sort": "newest", "rating": None}
    assert ok(schemas.AppReviewsSchema, {"app": "loox", "sort": "relevant", "rating": "1", "page": "2"})["rating"] == 1
    bad(schemas.AppReviewsSchema, {"app": "judgeme", "sort": "oldest"}, "sort")
    bad(schemas.AppReviewsSchema, {"app": "judgeme", "rating": "9"}, "rating")
    assert "app must be" in bad(schemas.AppSchema, {"app": "a b c!"}, "app")
    assert ok(schemas.AppSchema, {"app": "Okendo-Reviews"}) == {"app": "okendo-reviews"}


def test_app_search_schema():
    loaded = ok(schemas.AppSearchSchema, {"query": "product reviews"})
    assert loaded == {"query": "product reviews", "page": 1, "sort": "relevance", "category": None, "feature": None,
                      "built_for_shopify": None}
    loaded = ok(schemas.AppSearchSchema, {"query": "x", "sort": "popular", "category": "store-design", "feature": "checkout",
                                          "built_for_shopify": "1", "page": "200"})
    assert loaded["built_for_shopify"] is True and loaded["page"] == 200
    bad(schemas.AppSearchSchema, {}, "query")
    bad(schemas.AppSearchSchema, {"query": "x", "page": "201"}, "page")
    bad(schemas.AppSearchSchema, {"query": "x", "category": "nope"}, "category")
    bad(schemas.AppSearchSchema, {"query": "x", "feature": "nope"}, "feature")
    bad(schemas.AppSearchSchema, {"query": "x", "sort": "oldest"}, "sort")
    bad(schemas.AppSuggestionsSchema, {"query": ""}, "query")
    assert ok(schemas.AppSuggestionsSchema, {"query": " rev "}) == {"query": "rev"}


def test_category_and_developer_schemas():
    slug = "marketing-and-conversion-social-trust-product-reviews"
    loaded = ok(schemas.CategoryAppsSchema, {"category": f"https://apps.shopify.com/categories/{slug}/all"})
    assert loaded == {"category": slug, "page": 1, "sort": "popular", "built_for_shopify": None}
    bad(schemas.CategoryAppsSchema, {"category": slug, "sort": "oldest"}, "sort")
    assert "category must be" in bad(schemas.CategoryAppsSchema, {"category": "https://example.com/categories/x"}, "category")
    assert ok(schemas.DeveloperSchema, {"developer": "https://apps.shopify.com/partners/judge-me"}) == {"developer": "judge-me"}
    assert "developer must be" in bad(schemas.DeveloperSchema, {"developer": "a b"}, "developer")


@pytest.mark.parametrize("schema", [
    schemas.ProductReviewsSchema, schemas.ProductSchema, schemas.StoreReviewsSchema, schemas.StoreSchema,
    schemas.AppReviewsSchema, schemas.AppSchema, schemas.AppSearchSchema, schemas.AppSuggestionsSchema,
    schemas.CategoryAppsSchema, schemas.DeveloperSchema])
def test_every_field_has_a_description(schema):
    for name, field in schema().fields.items():
        assert field.metadata.get("description"), f"{schema.__name__}.{name}"
