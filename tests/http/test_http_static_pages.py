"""The app's pages: /usage and /usage/ are index.html (the app opens the page the URL names), every .html is stamped."""

import base64
import hashlib
import html
import json
import os
import re
import subprocess
import sys
from compression import zstd
from pathlib import Path

import pytest
from httpfakes import Live, call

PACK = Path(__file__).resolve().parents[2] / "scripts" / "pack_page.py"

RELEASE = PACK.with_name("release_page.py")
MAIN = "main.dart.js"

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


def released(live: Live, script: str, engine: str = "engine") -> dict[str, object]:
    """Build a page of this script, release it and return what its `todoimpl-app` tag says."""
    for name, text in {
        "index.html": "<html><head></head><body>\n  // note\n  <p>x</p></body></html>",
        MAIN: script,
        "flutter_bootstrap.js": "start the app",
        "assets/FontManifest.json": "[]",
        "canvaskit/chromium/canvaskit.wasm": engine,
    }.items():
        file = live.dist / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
    for step in (PACK, RELEASE):
        subprocess.run([sys.executable, step, live.dist], check=True, capture_output=True)
    page = call(live.port, "GET", "/sessions").body.decode()
    assert "note" not in page
    tag = re.search(r'name="todoimpl-app" content="([^"]*)"', page)
    assert tag is not None
    return json.loads(html.unescape(tag[1]))


def test_a_release_is_held_for_good_and_the_next_one_comes_as_a_difference(live: Live) -> None:
    old_script = "".join(f"function f{i}(){{return {i * i}}}\n" for i in range(4000))
    old = released(live, old_script)
    path = f"/app-{old['app']}/{MAIN}"
    first = call(live.port, "GET", path, headers={"Accept-Encoding": "gzip, br, zstd"})
    assert first.headers["content-encoding"] in {"br", "zstd"}  # br where the program is installed
    assert first.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert first.headers["use-as-dictionary"] == f'match="/app-*/{MAIN}"'
    assert first.headers["x-size"] == str(len(old_script))

    new_script = old_script.replace("return 49}", "return 50}")
    new = released(live, new_script)
    assert new["older"] == {old["app"]: old["assets"]}
    assert (new["engine"], new["assets"]) == (old["engine"], old["assets"])  # not sent again
    assert call(live.port, "GET", path).body.decode() == old_script  # a page that holds it may still start it
    known = hashlib.sha256(old_script.encode()).digest()
    takes = {
        "Accept-Encoding": "gzip, br, zstd, dcz",
        "Available-Dictionary": f":{base64.b64encode(known).decode()}:",
    }
    small = call(live.port, "GET", f"/app-{new['app']}/{MAIN}", headers=takes)
    assert (small.headers["content-encoding"], small.body[8:40]) == ("dcz", known)
    assert len(small.body) < len(first.body) / 10
    book = zstd.ZstdDict(old_script.encode(), is_raw=True).as_prefix
    assert zstd.decompress(small.body[40:], zstd_dict=book).decode() == new_script
    takes["Available-Dictionary"] = ":bm90IG9uZQ==:"  # not a digest: the whole file
    whole = call(live.port, "GET", f"/app-{new['app']}/{MAIN}", headers=takes)
    assert whole.headers["content-encoding"] in {"br", "zstd"}


def test_a_release_path_gives_only_its_own_files(live: Live) -> None:
    said = released(live, "one")
    font = call(live.port, "GET", f"/assets-{said['assets']}/assets/FontManifest.json")
    assert (font.status, font.body) == (200, b"[]")
    wasm = "chromium/canvaskit.wasm"
    assert call(live.port, "GET", f"/engine-{said['engine']}/{wasm}").body == b"engine"
    (live.dist.parent / "secret").write_text("s", encoding="utf-8")
    for path in (
        f"/engine-{'0' * 12}/{wasm}",
        f"/assets-{'0' * 12}/assets/FontManifest.json",
        f"/app-{'0' * 12}/{MAIN}",
        f"/app-{said['app']}/../../secret",
        f"/app-{said['app']}/%2e%2e/%2e%2e/secret",
        f"/engine-{said['engine']}/%2e%2e/%2e%2e/secret",
        f"/app-{said['app']}",
    ):
        assert call(live.port, "GET", path).status == 404, path
    assert released(live, "one", "another engine")["older"] == {}  # an older app needs its own engine
