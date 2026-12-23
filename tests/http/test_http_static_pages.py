"""The app's pages: /usage and /usage/ are index.html (the app opens the page the URL names), every .html is stamped."""

import pytest
from httpfakes import Live, call

PAGE = "<!doctype html><html><head><title>usage</title></head><body>usage page</body></html>"


@pytest.fixture
def usage_page(live: Live) -> Live:
    (live.dist / "index.html").write_text(PAGE, encoding="utf-8")
    (live.dist / "plain.html").write_text(PAGE, encoding="utf-8")
    return live


@pytest.mark.parametrize(
    "path", ["/", "/usage", "/usage/", "/sessions", "/issues", "/gateway", "/plain.html"]
)
def test_t203_subpages_are_served_and_stamped(usage_page: Live, path: str) -> None:
    r = call(usage_page.port, "GET", path)
    assert r.status == 200
    assert r.headers["content-type"].startswith("text/html")
    html = r.body.decode()
    assert f'name="todoimpl-csrf" content="{usage_page.token}"' in html
    assert 'name="todoimpl-build" content="abc1234"' in html
    assert "<title>usage</title>" in html
    assert r.headers["cache-control"] == "no-store"


def test_a_file_the_browser_has_is_a_304_until_a_deploy_changes_it(live: Live) -> None:
    script = live.dist / "main.dart.js"
    script.write_text("one", encoding="utf-8")
    first = call(live.port, "GET", "/main.dart.js")
    tag = first.headers["etag"]
    again = call(live.port, "GET", "/main.dart.js", headers={"If-None-Match": f'"x", W/{tag}'})
    assert (again.status, again.body, again.headers["etag"]) == (304, b"", tag)
    assert "content-length" not in again.headers
    script.write_text("two!", encoding="utf-8")
    fresh = call(live.port, "GET", "/main.dart.js", headers={"If-None-Match": tag})
    assert (fresh.status, fresh.body) == (200, b"two!")


def test_a_directory_is_404(live: Live) -> None:
    (live.dist / "empty").mkdir()
    assert call(live.port, "GET", "/empty").status == 404
    assert call(live.port, "GET", "/_astro").status == 404
