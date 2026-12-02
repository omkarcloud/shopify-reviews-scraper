"""Offline tests for shopify_reviews/api.py: the endpoints over fixtures, the network replaced."""
import gzip
import os

from shopify_reviews import api, fetch

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def _page(name):
    with gzip.open(os.path.join(FIXTURES, name + ".gz"), "rt", encoding="utf8") as f:
        return f.read()


def test_developer_apps_reads_every_page(monkeypatch):
    asked = []

    def fake(path, params=None, label=None, **kw):
        asked.append((path, params))
        return _page("appstore_developer_page_2.html" if params and params.get("page") == 2
                     else "appstore_developer_two_pages.html")

    monkeypatch.setattr(fetch, "fetch_app_store", fake)
    result = api._developers_apps("shopify")
    assert asked == [("/partners/shopify", None), ("/partners/shopify", {"page": 2})]
    assert result["developer"]["app_count"] == 36 and len(result["apps"]) == 36
    assert len({app["handle"] for app in result["apps"]}) == 36


def test_developer_with_one_page_is_one_call(monkeypatch):
    asked = []
    monkeypatch.setattr(fetch, "fetch_app_store", lambda path, params=None, label=None, **kw: asked.append(params)
                        or _page("appstore_developer.html"))
    result = api._developers_apps("judge-me")
    assert asked == [None] and result["developer"]["app_count"] == 3 and len(result["apps"]) == 3
