import argparse
import gzip
import json
import re
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke test a loopback Compose stack.")
    parser.add_argument("origin", nargs="?", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    origin = urlsplit(args.origin)
    if origin.scheme != "http" or origin.hostname not in {"127.0.0.1", "localhost"}:
        parser.error("Use the loopback HTTP address printed by docker compose.")

    with urlopen(urljoin(args.origin, "/healthz/"), timeout=10) as response:
        assert json.load(response) == {"status": "ok"}
        assert "no-store" in response.headers["Cache-Control"]
    with urlopen(urljoin(args.origin, "/"), timeout=10) as response:
        assert response.headers["X-Frame-Options"] == "DENY"
        markup = response.read().decode()
        assert "Start run" in markup
    stylesheet = re.search(r'href="([^"]*/site/theme\.[a-f0-9]+\.css)"', markup)
    assert stylesheet is not None, "Missing fingerprinted theme stylesheet"
    asset_url = urljoin(args.origin, stylesheet[1])
    assert urlsplit(asset_url).netloc == origin.netloc
    request = Request(asset_url, headers={"Accept-Encoding": "gzip"})
    with urlopen(request, timeout=10) as response:
        assert response.headers["Content-Encoding"] == "gzip"
        assert gzip.decompress(response.read())
    with urlopen(urljoin(args.origin, "/sitemap.xml"), timeout=10) as response:
        sitemap = ElementTree.fromstring(response.read())
        assert sitemap.find("{*}url/{*}loc") is not None
    missing = "/api/v1/runs/00000000-0000-4000-8000-000000000001/"
    try:
        urlopen(urljoin(args.origin, missing), timeout=10).close()
    except HTTPError as response:
        with response:
            assert response.code == 404
            assert json.load(response) == {"error": "run_not_found"}
    else:
        raise AssertionError("A missing run must return 404")
    print("Docker smoke passed: database, home, static compression, sitemap, API.")


if __name__ == "__main__":
    main()
