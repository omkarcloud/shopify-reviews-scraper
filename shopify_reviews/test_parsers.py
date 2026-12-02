"""Offline tests for the Shopify reviews parsers and reference resolvers:
every parser against every fixture (happy path, sparse answer, empty and
not-found answers), and the ends of the paged lists with the fetch calls
answered from the fixtures."""
import gzip
import json
import os

import pytest

import config
from shopify_reviews import api, appstore, parsers, providers, refs, schemas

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
REVIEW_KEYS = ["id", "rating", "title", "text", "date", "language", "is_verified_buyer", "is_recommended",
               "is_incentivized", "is_featured", "helpful_count", "unhelpful_count", "source", "reviewer", "images",
               "videos", "answers", "reply", "product"]


def text(name):
    path = os.path.join(FIXTURES, name)
    if os.path.exists(path + ".gz"):
        with gzip.open(path + ".gz", "rt", encoding="utf8") as f:
            return f.read()
    with open(path, encoding="utf8") as f:
        return f.read()


def data(name):
    return json.loads(text(name))


def check_reviews(rows):
    assert rows
    for row in rows:
        assert list(row) == REVIEW_KEYS
        assert row["id"] and 1 <= row["rating"] <= 5
        assert row["date"] is None or (row["date"].endswith("Z") and len(row["date"]) == 20)
        assert "<" not in (row["text"] or "") and "&amp;" not in (row["text"] or "")
        assert all(i.startswith("https://") for i in row["images"])


# ---- the store page ------------------------------------------------------------------

@pytest.mark.parametrize("fixture, shop, product_id, app, ids", [
    ("store_page_judge_me.html", "brave-little-ones.myshopify.com", "7045329125545", refs.JUDGE_ME,
     {"shop_domain": "brave-little-ones.myshopify.com", "public_token": None}),
    ("store_page_headless.html", "owala.myshopify.com", "5541111988383", refs.JUDGE_ME,
     {"shop_domain": "owala.myshopify.com", "public_token": "CDjkRujvhG6Ml0jUNUQZA4xUaHM"}),
    ("store_page_okendo.html", "rhodeskin.myshopify.com", "9471943737582", refs.OKENDO,
     {"subscriber_id": "c1425370-2bd7-4f51-9691-b5e1139324d4"}),
    ("store_page_yotpo.html", "5932am-t3.myshopify.com", "10221706969336", refs.YOTPO,
     {"app_key": "kxsexXwHlT77dMAupSHKvbfxIs6MaGivuYechC2U"}),
    ("store_page_stamped.html", "32degrees.myshopify.com", "9521589551193", refs.STAMPED,
     {"api_key": "pubkey-51PV8ndl07Vhor801l1NS492x6HJB7", "store_url": "32degrees.myshopify.com"}),
    ("store_page_loox.html", "kqax6e-11.myshopify.com", "15967027659100", refs.LOOX, {"loox_id": "GTJSqPd0Yw"}),
])
def test_store_page_names_the_shop_the_product_and_the_app(fixture, shop, product_id, app, ids):
    facts = parsers.parse_store_page(text(fixture))
    assert facts["myshopify_domain"] == shop
    assert facts["product_id"] == product_id
    assert list(facts["apps"]) == [app]
    assert facts["apps"][app] == ids


def test_store_page_with_the_ids_of_two_apps_lists_both_in_the_order_tried():
    facts = parsers.parse_store_page(text("store_page_two_apps.html"))
    assert list(facts["apps"]) == [refs.OKENDO, refs.YOTPO]


def test_store_page_that_is_not_a_store():
    facts = parsers.parse_store_page("<html><title>hello</title></html>")
    assert facts["myshopify_domain"] is None and facts["apps"] == {} and facts["product_id"] is None
    assert parsers.parse_store_page(None)["apps"] == {}


def test_product_js():
    assert parsers.parse_product_js(data("product_js.json")) == {"id": "5541111988383", "name": "FreeSip®", "handle": "freesip"}
    assert parsers.parse_product_js(None) is None and parsers.parse_product_js({"products": []}) is None
    assert parsers.first_product_handle({"products": [{"handle": "a-b"}]}) == "a-b"
    assert parsers.first_product_handle({"products": []}) is None


# ---- Judge.me ------------------------------------------------------------------------

def test_judge_me_json_form():
    page = parsers.parse_judge_me_reviews(data("judge_me_product_json.json"), "https://bravelittleones.com")
    check_reviews(page["reviews"])
    assert len(page["reviews"]) == 15 and page["total_pages"] == 49
    pinned, second = page["reviews"][0], page["reviews"][1]
    assert pinned["is_featured"] is True
    assert second["images"] and "review-images.judgeme.com" in second["images"][0]
    assert second["reviewer"]["name"] == "Anonymous" and second["is_verified_buyer"] is True
    assert second["product"]["link"].startswith("https://bravelittleones.com/products/")
    summary = page["summary"]
    assert summary["average_rating"] == 4.94 and summary["review_count"] == 728
    assert summary["rating_histogram"][0] == {"rating": 5, "count": 701}
    assert summary["ai_summary"].startswith("Customers praised")


def test_judge_me_json_form_empty_page():
    page = parsers.parse_judge_me_reviews(data("judge_me_product_json_empty.json"))
    assert page["reviews"] == [] and page["total_pages"] == 0


def test_judge_me_html_form():
    page = parsers.parse_judge_me_reviews(data("judge_me_product_html.json"), "https://owalalife.com")
    check_reviews(page["reviews"])
    assert len(page["reviews"]) == 10 and page["total_count"] == 35095 and page["total_pages"] is None
    first = page["reviews"][0]
    assert first["reviewer"]["name"] == "Patricia B." and first["title"] == "Love it!"
    assert first["date"] == "2026-11-01T19:23:14Z" and first["helpful_count"] == 3 and first["unhelpful_count"] == 1
    assert first["images"][0].endswith("width=1024")
    assert page["summary"]["review_count"] == 35095


def test_judge_me_html_form_empty_page():
    page = parsers.parse_judge_me_reviews(data("judge_me_product_html_empty.json"))
    assert page["reviews"] == [] and page["total_count"] == 0


def test_judge_me_store_feed_with_reply_and_product():
    page = parsers.parse_judge_me_reviews(data("judge_me_store.json"), "https://owalalife.com")
    check_reviews(page["reviews"])
    assert page["summary"]["store_review_count"] == 54 and page["summary"]["product_review_count"] == 1114
    assert page["total_count"] == 1168
    replied = next(r for r in page["reviews"] if r["reply"])
    assert replied["reply"]["text"].startswith("Sorry to hear") and "<" not in replied["reply"]["text"]
    assert replied["product"]["handle"] == "radian-insulated-stainless-steel"
    unlinked = page["reviews"][0]["product"]      # a product the store no longer links to: its name alone
    assert unlinked["name"] == "Owala Customization" and unlinked["link"] is None and unlinked["handle"] is None


def test_judge_me_store_feed_later_page_has_no_totals():
    page = parsers.parse_judge_me_reviews(data("judge_me_store_page_2.json"))
    assert len(page["reviews"]) == 10 and page["total_count"] is None


def test_judge_me_widget_summary():
    summary = parsers.parse_judge_me_widget(data("judge_me_widget.json"), "5541111988383")
    assert summary["average_rating"] == 4.61 and summary["review_count"] == 35095
    assert [h["count"] for h in summary["rating_histogram"]] == [29631, 1814, 1060, 756, 1834]
    assert parsers.parse_judge_me_widget(data("judge_me_widget.json"), "1") is None
    assert parsers.parse_judge_me_widget(None, "1") is None


# ---- Okendo --------------------------------------------------------------------------

def test_okendo_product_reviews():
    page = parsers.parse_okendo_reviews(data("okendo_product.json"))
    check_reviews(page["reviews"])
    assert len(page["reviews"]) == 10 and page["next"].startswith("/stores/c1425370") and page["total_count"] is None
    first = page["reviews"][0]
    assert first["language"] == "fr" and first["is_recommended"] is True and first["is_incentivized"] is False
    assert first["images"][0].startswith("https://media-dynamic.okendo.io/images/")
    assert {"name": "Age Range", "value": "35 - 44"} in first["reviewer"]["attributes"]
    assert first["answers"][0] == {"question": "How nourishing is this product?", "value": 5}
    assert first["product"]["id"] == "9471943737582" and first["product"]["link"].startswith("https://www.rhodeskin.com/")


def test_okendo_filtered_page_reply_and_last_page():
    filtered = parsers.parse_okendo_reviews(data("okendo_product_rating_1.json"))
    assert {r["rating"] for r in filtered["reviews"]} == {1} and filtered["total_count"] is None   # a lower bound is no total
    replied = next(r for r in filtered["reviews"] if r["reply"])
    assert replied["reply"]["author"] and replied["reply"]["date"].endswith("Z") and "<" not in replied["reply"]["text"]
    last = parsers.parse_okendo_reviews(data("okendo_last_page.json"))
    assert len(last["reviews"]) == 19 and last["next"] is None


def test_okendo_store_reviews_carry_the_reviewer_country():
    page = parsers.parse_okendo_reviews(data("okendo_store.json"))
    check_reviews(page["reviews"])
    assert page["reviews"][0]["reviewer"]["country_code"] == "FR"


def test_okendo_store_review_has_no_product_and_a_product_review_its_variant():
    rows = parsers.parse_okendo_reviews(data("okendo_store.json"))["reviews"]
    of_store = [r for r in rows if r["source"] == "store review"]
    assert len(of_store) == 4 and all(r["product"] is None for r in of_store)
    of_products = [r for r in rows if r["source"] is None]
    assert len(of_products) == 6 and all(r["product"]["id"].isdigit() for r in of_products)
    assert [r["product"]["variant"] for r in of_products if r["product"]["variant"]] == ["big (5 oz)"]
    last = parsers.parse_okendo_reviews(data("okendo_last_page.json"))["reviews"]
    assert last[0]["product"]["variant"] == "Mahogany Comp #3X / Three Bands - Double Wrap Line"


def test_okendo_empty_and_not_found():
    assert parsers.parse_okendo_reviews(data("okendo_empty.json")) == {"reviews": [], "next": None, "total_count": 0}
    assert parsers.parse_okendo_reviews(data("okendo_product_not_found.json"))["reviews"] == []


def test_okendo_summary():
    summary = parsers.parse_okendo_summary(data("okendo_aggregate.json"), data("okendo_keywords.json"))
    assert summary["review_count"] == 16746 and summary["average_rating"] == 4.48
    assert [h["count"] for h in summary["rating_histogram"]] == [13182, 1229, 676, 478, 1181]
    assert summary["recommended_count"] == 14411 and summary["media_count"] == 2342 and summary["reply_count"] == 2005
    assert summary["topics"][0] == {"name": "color", "count": 1594, "group": "Color"}
    assert summary["attribute_ratings"][0]["name"] == "How nourishing is this product?"
    assert summary["reviewer_attributes"][0]["options"][0] == {"name": "18 - 24", "count": 6473}
    store = parsers.parse_okendo_summary(data("okendo_store_aggregate.json"))
    assert store["review_count"] == 103702 and store["topics"] == []
    assert parsers.parse_okendo_summary(data("okendo_aggregate_not_found.json"))["review_count"] is None


# ---- Yotpo ---------------------------------------------------------------------------

def test_yotpo_product_reviews():
    page = parsers.parse_yotpo_reviews(data("yotpo_product.json"))
    check_reviews(page["reviews"])
    assert len(page["reviews"]) == 10 and page["total_count"] == 25222
    assert page["product"]["id"] == "7908004560986" and page["product"]["name"] == "Luxe Sateen Core Sheet Set"
    first = page["reviews"][0]
    assert first["images"][0].endswith("original.jpg?1792123119") and first["reviewer"]["country_code"] == "US"
    assert first["reviewer"]["location"] == "United States"
    assert page["summary"]["average_rating"] == 4.5 and page["summary"]["rating_histogram"][4] == {"rating": 1, "count": 1002}


def test_yotpo_custom_fields_and_variants():
    row = parsers.parse_yotpo_reviews(data("yotpo_product_custom_fields.json"))["reviews"][0]
    assert row["is_incentivized"] is True and row["answers"] and row["answers"][0]["question"]
    assert row["product"]["variant"].startswith("Size: 6")


def test_yotpo_store_reviews_are_snake_case_upstream():
    page = parsers.parse_yotpo_reviews(data("yotpo_store.json"))
    check_reviews(page["reviews"])
    first = page["reviews"][0]
    assert first["date"] == "2026-11-28T02:58:05Z" and first["is_verified_buyer"] is True
    assert first["reviewer"]["name"] == "Angela D." and first["product"]["name"]
    assert page["total_count"] == 186225 and page["product"] is None


def test_yotpo_filtered_answer_is_wrapped_in_response():
    page = parsers.parse_yotpo_reviews(data("yotpo_store_filtered.json"))
    assert {r["rating"] for r in page["reviews"]} == {1} and page["total_count"] == 8578
    # the filtered answer is camelCase (productId): every review still carries its product
    assert all(r["product"] and r["product"]["id"] and r["product"]["name"] for r in page["reviews"])
    assert page["reviews"][0]["product"]["name"] == "Super-Plush Robe"


def test_yotpo_empty_and_not_found():
    assert parsers.parse_yotpo_reviews(data("yotpo_empty.json"))["reviews"] == []
    missing = parsers.parse_yotpo_reviews(data("yotpo_product_not_found.json"))
    assert missing["reviews"] == [] and missing["total_count"] == 0


def test_yotpo_summary_with_product_filters():
    summary = parsers.parse_yotpo_summary(data("yotpo_product.json"), data("yotpo_product_filters.json"))
    assert summary["review_count"] == 25222 and summary["ai_summary"].startswith("The Luxe Sateen Core Sheet Set")
    assert summary["topics"][0]["name"] == "Sleep Quality" and summary["topics"][0]["sentiment"] == 0.92
    assert {"country_code": "DE", "count": 20} in summary["reviewer_countries"]


# ---- Stamped -------------------------------------------------------------------------

def test_stamped_store_reviews():
    page = parsers.parse_stamped_reviews(data("stamped_store.json"))
    check_reviews(page["reviews"])
    assert page["total_count"] == 11698 and page["store_total"] == 15270 and page["store_name"] == "Meowingtons"
    first = page["reviews"][0]
    assert first["date"] == "2026-11-17T21:02:24Z" and first["reviewer"] ["country_code"] == "US"
    assert first["reply"]["date"] == "2026-11-20T17:47:13Z" and first["product"]["id"] == "10439292485932"
    with_photo = next(r for r in page["reviews"] if r["images"])
    assert with_photo["images"][0].startswith("https://cdn.stamped.io/uploads/photos/8710_")


def test_stamped_video_review_and_unknown_product():
    row = parsers.parse_stamped_reviews(data("stamped_video.json"))["reviews"][0]
    assert row["videos"] == [{"link": "https://cdn1.stamped.io/uploads/videos/920ea244e1b1363e62ca3c381d8f4945.mp4",
                              "thumbnail": "https://cdn.stamped.io/uploads/videos/920ea244e1b1363e62ca3c381d8f4945.jpg"}]
    missing = parsers.parse_stamped_reviews(data("stamped_product_not_found.json"))
    assert missing["reviews"] == [] and missing["total_count"] == 0


def test_stamped_widget_summary():
    summary = parsers.parse_stamped_widget(data("stamped_widget.json"))
    assert summary["review_count"] == 7 and summary["average_rating"] == 5.0
    assert summary["rating_histogram"][0] == {"rating": 5, "count": 7}
    assert summary["topics"][0] == {"name": "calendar", "count": 2}


# ---- Loox ----------------------------------------------------------------------------

def test_loox_first_page():
    page = parsers.parse_loox_reviews(text("loox_store.html"))
    check_reviews(page["reviews"])
    assert len(page["reviews"]) == 50 and page["total_count"] == 1710 and page["has_next"] is True
    assert page["summary"]["average_rating"] == 2.6 and page["summary"]["review_count"] == 1710
    assert page["summary"]["rating_histogram"][4] == {"rating": 1, "count": 868}
    photo, video = page["reviews"][0], page["reviews"][1]
    assert photo["images"] == ["https://images.loox.io/uploads/2025/9/14/LwCqQWFKr.jpg"]
    assert photo["reviewer"]["name"] == "Amy A." and photo["is_verified_buyer"] is True
    assert photo["date"] == "2025-09-14T21:21:23Z" and photo["product"]["name"] == "GLP-1 Patches (V2)"
    assert video["videos"][0]["thumbnail"].startswith("https://images.loox.io/") and video["images"] == []


def test_loox_later_page_and_product_without_reviews():
    last = parsers.parse_loox_reviews(text("loox_store_last_page.html"))
    assert len(last["reviews"]) == 10 and last["summary"] is None and last["has_next"] is False
    none = parsers.parse_loox_reviews(text("loox_product_no_reviews.html"))
    assert none["reviews"] == [] and none["summary"]["review_count"] == 0


# ---- the App Store -------------------------------------------------------------------

def test_app_reviews_with_developer_replies():
    page = appstore.parse_app_reviews(text("appstore_reviews_rating_1.html"), "loox", 1)
    assert len(page["reviews"]) == 10 and {r["rating"] for r in page["reviews"]} == {1}
    first = page["reviews"][0]
    assert first["id"] == "2445890" and first["link"] == "https://apps.shopify.com/reviews/2445890"
    assert first["date"] == "2026-11-29" and first["store"] == {"name": "Slimpur", "country": "Germany"}
    assert first["time_using_app"] == "About 2 months"
    assert first["reply"]["author"] == "Loox" and first["reply"]["date"] == "2026-12-01"
    assert first["reply"]["text"].startswith("Hey,\n") and "<" not in first["reply"]["text"]
    app = page["app"]
    assert app["name"] == "Loox ‑ Product Reviews App" and app["review_count"] == 10245 and app["average_rating"] == 4.9
    assert app["rating_histogram"][4] == {"rating": 1, "count": 168}
    assert app["merchants_think"].startswith("Merchants say")
    assert page["pagination"]["total_pages"] == 17 and page["pagination"]["has_next"] is True


def test_app_reviews_last_page_and_app_without_reviews():
    last = appstore.parse_app_reviews(text("appstore_reviews_last_page.html"), "judgeme", 5109)
    assert len(last["reviews"]) == 8 and last["pagination"]["has_next"] is False
    assert last["reviews"][-1]["date"] == "2015-05-27" and last["reviews"][0]["reply"] is None
    none = appstore.parse_app_reviews(text("appstore_reviews_none.html"), "pulse360", 1)
    assert none["reviews"] == [] and none["app"]["review_count"] == 0 and none["app"]["name"] == "Pulse360"


def test_app_details():
    app = appstore.parse_app_details(text("appstore_details.html"), "okendo-reviews")
    assert app["name"] == "Okendo: Reviews & Loyalty" and app["link"] == "https://apps.shopify.com/okendo-reviews"
    assert app["average_rating"] == 4.8 and app["review_count"] == 1453
    assert app["rating_histogram"][0] == {"rating": 5, "count": 1384}
    assert app["tagline"].startswith("Grow faster") and len(app["highlights"]) == 5
    assert app["languages"] == ["English"] and "Checkout" in app["works_with"]
    assert app["developer"] == {"slug": "okendo", "name": "Okendo", "link": "https://apps.shopify.com/partners/okendo",
                                "address": "Level 13, 333 George St, Sydney, NSW, 2000, AU"}
    assert app["website"] == "https://www.okendo.io/" and app["launched_date"] == "2018-06-12"
    assert app["demo_store"] == "https://merch.okendo.io/"
    assert app["categories"] and app["categories"][0]["features"]
    plans = app["pricing"]["plans"]
    assert plans[0]["name"] == "Free" and plans[0]["price"] == 0
    assert plans[1] ["name"] == "Essential" and plans[1]["price"] == 1753.5 and plans[1]["currency"] == "INR"
    assert plans[1]["price_usd"] == 18.94 and plans[1]["billing_period"] == "month" and plans[1]["free_trial_days"] == 14
    assert app["pricing"]["usd_rate"] == 0.0108 and app["pricing"]["summary"].startswith("Free plan available")
    assert app["similar_apps"] and "support_email" not in app
    assert "facts" not in app   # "Popular with stores like yours: Based in <the visitor's country>" is about the caller
    assert [(a["handle"], a["is_built_for_shopify"]) for a in app["similar_apps"]] == [
        ("rivyo-product-review", True), ("nector-rewards-loyalty", False), ("aitrillion", False)]
    assert appstore.parse_app_details(text("appstore_details.html"), "okendo-reviews", True)["support_email"] == "support@okendo.io"


def test_app_details_of_a_new_app_without_reviews():
    app = appstore.parse_app_details(text("appstore_details_sparse.html"), "pulse360")
    assert app["review_count"] == 0 and app["average_rating"] is None and app["rating_histogram"] is None
    assert app["merchants_think"] is None and app["launched_date"] == "2026-11-30"
    assert app["website"] == "https://cx360.in" and app["developer"]["address"] == "HYDERABAD, AP, IN"
    assert app["languages"] == ["English", "Hindi"]
    # the "More apps like this" cards carry the badge without the marker the other pages put around it
    assert [a["handle"] for a in app["similar_apps"] if a["is_built_for_shopify"]] == [
        "judgeme", "loox", "aliexpress-review-importer"]


def test_app_store_not_found_page():
    assert appstore.is_not_found(text("appstore_not_found.html")) is True
    assert appstore.is_not_found(text("appstore_details.html")) is False


def test_search_frame_leaves_the_ads_out():
    page = appstore.parse_app_list(text("appstore_search.html"), 2)
    assert len(page["apps"]) == 24 and not any(a["is_ad"] for a in page["apps"])
    assert len(appstore.parse_app_list(text("appstore_search.html"), 2, keep_ads=True)["apps"]) == 28
    first = page["apps"][0]
    assert first["handle"] == "trustap-reviews" and first["link"] == "https://apps.shopify.com/trustap-reviews"
    assert first["average_rating"] == 4.8 and first["review_count"] == 34 and first["pricing"] == "Free trial available"
    assert first["tagline"] == "Showcase product reviews to build trust and boost sales" and first["is_built_for_shopify"] is True
    assert sum(a["is_built_for_shopify"] for a in page["apps"]) == 13 and page["apps"][-1]["is_built_for_shopify"] is False
    assert page["pagination"] == {"page": 2, "items_per_page": 24, "total_pages": 312, "total_count": 7467, "has_next": True}


def test_search_without_result_and_page_past_the_end():
    assert appstore.parse_app_list(text("appstore_search_empty.html"), 1)["apps"] == []
    past = appstore.parse_app_list(None, 250)
    assert past["apps"] == [] and past["pagination"]["has_next"] is False


def test_category_last_page():
    slug = "marketing-and-conversion-social-trust-product-reviews"
    page = appstore.parse_app_list(text("appstore_category_last_page.html"), 19)
    assert len(page["apps"]) == 13 and page["pagination"]["total_count"] == 445 and page["pagination"]["has_next"] is False
    assert page["apps"][0]["review_count"] == 0 and page["apps"][0]["average_rating"] is None
    category = appstore.parse_category(text("appstore_category_last_page.html"), slug)
    assert category["name"] == "Product review apps" and category["description"].startswith("Inspire more people")
    assert [c["slug"] for c in category["path"]] == ["marketing-and-conversion", "marketing-and-conversion-social-trust"]


def test_developer_page():
    page = appstore.parse_developer(text("appstore_developer.html"), "judge-me")
    assert page["developer"] == {"slug": "judge-me", "name": "Judge.me", "link": "https://apps.shopify.com/partners/judge-me",
                                 "app_count": 3}
    assert [a["handle"] for a in page["apps"]] == ["judgeme", "judgeme-email", "aliexpress-review-importer"]


def test_suggestions():
    found = appstore.parse_suggestions(data("appstore_suggestions.json"), "rev")
    assert found["searches"] == ["review", "reviews importer", "revie"]
    assert found["categories"][0]["slug"] == "marketing-and-conversion-social-trust-product-reviews"
    assert "st_source" not in found["categories"][0]["link"] and found["apps"] == []
    assert appstore.parse_suggestions(None, "x")["searches"] == []


# ---- reference resolvers -------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("https://bravelittleones.com/products/cookies-and-milk-zip-romper", "https://bravelittleones.com/products/cookies-and-milk-zip-romper"),
    ("bravelittleones.com/products/cookies-and-milk-zip-romper?variant=1#reviews", "https://bravelittleones.com/products/cookies-and-milk-zip-romper"),
    ("https://WWW.Rhodeskin.com/en-gb/collections/lips/products/peptide-lip-tint-sweet-apple/", "https://www.rhodeskin.com/products/peptide-lip-tint-sweet-apple"),
    ("https://owala.myshopify.com/products/freesip.js", "https://owala.myshopify.com/products/freesip"),
    ("https://shop.com/collections/products/products/blue-shirt?variant=1", "https://shop.com/products/blue-shirt"),
    ("https://shop.com/products/products", "https://shop.com/products/products"),
])
def test_resolve_product(value, expected):
    assert refs.resolve_product(value) == expected


@pytest.mark.parametrize("value", ["cookies-and-milk-zip-romper", "https://bravelittleones.com/", "https://bravelittleones.com/products/", "not a link"])
def test_resolve_product_rejects(value):
    with pytest.raises(ValueError, match="product must be"):
        refs.resolve_product(value)


def test_resolve_store_and_app_store_refs():
    assert refs.resolve_store("https://www.Brooklinen.com/collections/all?x=1") == "www.brooklinen.com"
    assert refs.resolve_store("ledisa.com") == "ledisa.com"
    for bad in ("x", "apps.shopify.com/judgeme", "hello world"):
        with pytest.raises(ValueError):
            refs.resolve_store(bad)
    assert refs.resolve_app("judgeme") == "judgeme"
    assert refs.resolve_app("https://apps.shopify.com/judgeme/reviews?sort_by=newest") == "judgeme"
    assert refs.resolve_app("apps.shopify.com/loox?search_id=1") == "loox"
    for bad in ("a b c!", "https://apps.shopify.com/categories/store-design", "https://example.com/judgeme"):
        with pytest.raises(ValueError, match="app must be"):
            refs.resolve_app(bad)
    slug = "marketing-and-conversion-social-trust-product-reviews"
    assert refs.resolve_category(f"https://apps.shopify.com/categories/{slug}/all?page=2") == slug
    assert refs.resolve_category(slug) == slug
    assert refs.resolve_developer("https://apps.shopify.com/partners/judge-me") == "judge-me"
    with pytest.raises(ValueError, match="developer must be"):
        refs.resolve_developer("a b")
    assert refs.product_parts("https://ledisa.com/products/berberine-patches") == ("ledisa.com", "berberine-patches")


def test_every_app_offers_newest_and_only_real_sorts():
    for app in refs.REVIEW_APPS:
        for scope in (refs.PRODUCT, refs.STORE):
            assert "newest" in refs.APP_SORTS[app][scope]
            assert set(refs.APP_SORTS[app][scope]) <= set(refs.SORTS)
            assert set(refs.APP_FILTERS[app][scope]) <= {"rating", "query", "with_media"}
    assert "oldest" not in refs.APP_SORTS[refs.JUDGE_ME][refs.STORE]
    assert refs.APP_FILTERS[refs.OKENDO][refs.STORE] == ()


# ---- the ends of the paged lists (fetch answered from the fixtures) --------------------

def test_yotpo_list_ends_on_the_last_page_inside_its_window(monkeypatch):
    monkeypatch.setattr(providers.fetch, "fetch_yotpo", lambda *args, **kwargs: data("yotpo_store.json"))   # 186,225 reviews
    ids = {"app_key": "key"}
    # 150 a page, page x size at most 10,000: page 66 is the last one that answers
    last = providers.reviews_page(refs.YOTPO, ids, refs.STORE, None, 66, "newest")
    assert last["reviews"] and last["has_next"] is False and last["reachable"] == 9900 and last["total_count"] == 186225
    assert providers.reviews_page(refs.YOTPO, ids, refs.STORE, None, 65, "newest")["has_next"] is True
    assert providers.reviews_page(refs.YOTPO, ids, refs.STORE, None, 67, "newest")["reviews"] == []


def test_search_ends_on_the_last_page_the_schema_takes(monkeypatch):
    monkeypatch.setattr(config, "CACHE_ENABLED", False)
    monkeypatch.setattr(api.fetch, "fetch_app_store", lambda *args, **kwargs: text("appstore_search.html"))   # 7,467 apps
    asked = {"query": "product reviews", "sort": "relevance", "category": None, "feature": None, "built_for_shopify": None}
    last = api.apps_search(page=schemas.MAX_SEARCH_PAGE, **asked)["pagination"]
    assert last["has_next"] is False and last["total_pages"] == schemas.MAX_SEARCH_PAGE and last["total_count"] == 7467
    before = api.apps_search(page=schemas.MAX_SEARCH_PAGE - 1, **asked)["pagination"]
    assert before["has_next"] is True and before["total_pages"] == schemas.MAX_SEARCH_PAGE


def test_cursor_list_asked_far_ahead_names_the_page_asked_for(monkeypatch):
    monkeypatch.setattr(config, "CACHE_ENABLED", False)
    monkeypatch.setattr(api.fetch, "fetch_okendo", lambda *args, **kwargs: data("okendo_product.json"))
    resolved = {"app": refs.OKENDO, "ids": {"subscriber_id": "s"}, "origin": "https://shop.com", "product": {"id": "1"}}
    link = "https://shop.com/products/blue-shirt"
    with pytest.raises(api.ShopifyReviewsBadRequest, match="page 9 of this list"):
        api._reviews_page(resolved, refs.PRODUCT, link, 9, "newest", None, None, False, None)
    in_reach = api._reviews_page(resolved, refs.PRODUCT, link, config.SHOPIFY_REVIEWS_COLD_PAGES, "newest", None, None,
                                 False, None)
    assert len(in_reach["reviews"]) == 10 and in_reach["has_next"] is True


def test_stamped_sorts_are_the_values_of_its_own_sort_control():
    import re
    offered = set(re.findall(r"<option value=[\\\"']+([a-z-]+)", text("stamped_widget.json")))
    assert {"featured", "recent", "highest-rating", "lowest-rating", "most-votes", "with-photos"} <= offered
    sorts = refs.APP_SORTS[refs.STAMPED][refs.PRODUCT]
    assert refs.APP_SORTS[refs.STAMPED][refs.STORE] == sorts
    # "photos" is not in the control, and the reviews call reads it (it answered another list than no sort, 2026-11-28)
    assert {token for token in sorts.values() if token != "photos"} <= offered
    assert sorts["highest_rating"] == "highest-rating" and sorts["lowest_rating"] == "lowest-rating"
    assert sorts["most_helpful"] == "most-votes"


def test_a_link_keeps_the_query_params_that_start_like_an_entity():
    assert parsers._link("//shop.com/products/x?variant=1&currency=USD&region=eu&section_id=2") == (
        "https://shop.com/products/x?variant=1&currency=USD&region=eu&section_id=2")
    assert parsers._link("https://shop.com/p?a=1&amp;b=2&#38;c=3") == "https://shop.com/p?a=1&b=2&c=3"   # whole entities
    assert parsers._link("  ") is None and parsers._link(None) is None and parsers._link({"text": "//cdn.x/a.jpg"}) == "https://cdn.x/a.jpg"



# ---- added while publishing (2026-12-02) ---------------------------------------------

def test_judge_me_json_review_without_product_url_keeps_its_product_link():
    page = parsers.parse_judge_me_reviews(data("judge_me_product_json.json"), "https://bravelittleones.com")
    first = page["reviews"][0]   # a review of another product of the group: only its tracked link names it
    assert first["product"]["link"] == "https://bravelittleones.com/products/vintage-cherries-small-ribbed-zip-romper"
    assert first["product"]["handle"] == "vintage-cherries-small-ribbed-zip-romper"
    assert all(r["product"]["link"] for r in page["reviews"])


def _feed(shop, product):
    return {"html": "", "page": "1", "number_of_shop_reviews": shop, "number_of_product_reviews": product}


def test_judge_me_store_histogram_from_the_five_star_counts():
    # brave-little-ones.myshopify.com, 2026-12-02: the five counts add up to the store's total
    pages = {1: _feed(0, 25), 2: _feed(0, 8), 3: _feed(1, 54), 4: _feed(1, 170), 5: _feed(17, 5304)}
    counted = parsers.judge_me_store_histogram(pages, 5580)
    assert counted["review_count"] == 5580 and counted["average_rating"] == 4.93
    assert counted["rating_histogram"] == [{"rating": 5, "count": 5321}, {"rating": 4, "count": 171},
                                           {"rating": 3, "count": 55}, {"rating": 2, "count": 8},
                                           {"rating": 1, "count": 25}]


def test_judge_me_store_histogram_with_a_capped_star():
    # owala.myshopify.com, 2026-12-02: the 5-star count stops at 10,000; the total less the other four is that star
    pages = {1: _feed(52, 4674), 2: _feed(14, 1855), 3: _feed(12, 2581), 4: _feed(29, 4104), 5: _feed(307, 10000)}
    counted = parsers.judge_me_store_histogram(pages, 73169)
    assert counted["rating_histogram"][0] == {"rating": 5, "count": 59848}
    assert counted["average_rating"] == 4.54 and counted["review_count"] == 73169
    assert parsers.judge_me_store_histogram({**pages, 4: _feed(29, 10000)}, 73169) is None   # two capped: unknown
    assert parsers.judge_me_store_histogram(pages, None) is None


def test_developer_page_counts_every_app():
    first = appstore.parse_developer(text("appstore_developer_two_pages.html"), "shopify")
    assert first["developer"]["app_count"] == 36 and len(first["apps"]) == 24 and first["developer"]["name"] == "Shopify"
    second = appstore.parse_developer(text("appstore_developer_page_2.html"), "shopify")
    assert len(second["apps"]) == 12 and second["apps"][0]["handle"] == "launchpad"


def test_store_page_prefers_the_shop_judge_me_names_over_a_dev_store():
    page = ('<script>window.__B = {"shopifyDomain":"devowala.myshopify.com"}</script>'
            '<script>jdgm.SHOP_DOMAIN = "owala.myshopify.com"; jdgm.PUBLIC_TOKEN = "abc";</script>')
    assert parsers.parse_store_page(page)["myshopify_domain"] == "owala.myshopify.com"
    assert parsers.parse_store_page('{"shopifyDomain":"devowala.myshopify.com"}')["myshopify_domain"] == "devowala.myshopify.com"


def test_product_handle_on_page():
    assert parsers.product_handle_on_page('<a href="/collections/all">x</a><a href="/products/freesip?variant=1">') == "freesip"
    assert parsers.product_handle_on_page('<a href="https://owalalife.com/en-ca/products/freesip-sway">') == "freesip-sway"
    assert parsers.product_handle_on_page('<a href="/pages/about">') is None
    assert parsers.product_handle_on_page(None) is None


def test_store_name_in_either_quote_and_order():
    assert parsers.parse_store_page("<meta property='og:site_name' content='Brooklinen'>")["name"] == "Brooklinen"
    assert parsers.parse_store_page('<meta content="rhode" property="og:site_name" />')["name"] == "rhode"
    assert parsers.parse_store_page("<meta property='og:title' content='Luxe Core Sheet Set'>")["product_name"] == "Luxe Core Sheet Set"
