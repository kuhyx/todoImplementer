"""The app's pages: /usage and /usage/ are index.html (the app opens the page the URL names), every .html is stamped."""

import os
import subprocess
import sys
from compression import zstd
from pathlib import Path

import pytest
from httpfakes import Live, call

PACK = Path(__file__).resolve().parents[2] / "scripts" / "pack_page.py"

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


def test_a_held_board_read_names_the_build_and_ends_as_a_304(live: Live) -> None:
    first = call(live.port, "GET", "/api/board", headers={"If-None-Match": '"0"', "Prefer": "wait=1"})
    assert (first.status, first.headers["x-todoimpl-build"]) == (200, "abc1234")
    assert "use-as-dictionary" not in first.headers  # a page that does not ask for it keeps `no-cache`
    held = {"If-None-Match": first.headers["etag"], "Prefer": "delta, wait=1"}
    again = call(live.port, "GET", "/api/board", headers=held)
    assert (again.status, again.headers["x-todoimpl-build"]) == (304, "abc1234")


def test_a_page_built_again_from_the_same_bytes_is_still_a_304(live: Live) -> None:
    engine = live.dist / "canvaskit.wasm"
    engine.write_bytes(b"engine")
    tag = call(live.port, "GET", "/canvaskit.wasm").headers["etag"]
    os.utime(engine, ns=(1, 1))
    assert call(live.port, "GET", "/canvaskit.wasm", headers={"If-None-Match": tag}).status == 304


def test_a_packed_copy_goes_out_while_it_is_as_new_as_its_file(live: Live) -> None:
    script = live.dist / "main.dart.js"
    script.write_text("one " * 1000, encoding="utf-8")
    subprocess.run([sys.executable, PACK, live.dist], check=True, capture_output=True)
    takes = {"Accept-Encoding": "gzip, zstd"}
    small = call(live.port, "GET", "/main.dart.js", headers=takes)
    assert small.headers["content-encoding"] == "zstd"
    assert small.body == (live.dist / "main.dart.js.zst").read_bytes()
    assert zstd.decompress(small.body) == script.read_bytes()
    assert call(live.port, "GET", "/main.dart.js").body == script.read_bytes()
    script.write_text("two " * 1000, encoding="utf-8")
    os.utime(script, ns=(2**62, 2**62))
    assert zstd.decompress(call(live.port, "GET", "/main.dart.js", headers=takes).body) == script.read_bytes()
