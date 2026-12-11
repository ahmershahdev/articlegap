import argparse
import gzip
import json
import re
from http.client import HTTPConnection
from xml.etree import ElementTree


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke test a loopback Compose stack.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Use a port from 1 to 65535.")
    client = HTTPConnection("127.0.0.1", args.port, timeout=10)

    client.request("GET", "/healthz/")
    with client.getresponse() as response:
        assert response.status == 200
        assert json.load(response) == {"status": "ok"}
        assert "no-store" in response.headers["Cache-Control"]
    client.request("GET", "/")
    with client.getresponse() as response:
        assert response.status == 200
        assert response.headers["X-Frame-Options"] == "DENY"
        markup = response.read().decode()
        assert "Start run" in markup
    stylesheet = re.search(r'href="(/static/site/theme\.[a-f0-9]+\.css)"', markup)
    assert stylesheet is not None, "Missing fingerprinted theme stylesheet"
    client.request("GET", stylesheet[1], headers={"Accept-Encoding": "gzip"})
    with client.getresponse() as response:
        assert response.status == 200
        assert response.headers["Content-Encoding"] == "gzip"
        assert gzip.decompress(response.read())
    client.request("GET", "/sitemap.xml")
    with client.getresponse() as response:
        assert response.status == 200
        sitemap = ElementTree.fromstring(response.read())
        assert sitemap.find("{*}url/{*}loc") is not None
    client.request("GET", "/api/v1/runs/00000000-0000-4000-8000-000000000001/")
    with client.getresponse() as response:
        assert response.status == 404
        assert json.load(response) == {"error": "run_not_found"}
    client.close()
    print("Docker smoke passed: database, home, static compression, sitemap, API.")


if __name__ == "__main__":
    main()
