import gzip
from pathlib import Path

from django.conf.global_settings import STORAGES as DEFAULT_STORAGES
from django.core.management import call_command
from django.http import StreamingHttpResponse
from django.templatetags.static import static
from django.test import Client
from pytest_django.fixtures import Settings


def test_production_assets_are_compressed_and_change_url_on_edit(
    settings: Settings, tmp_path: Path
) -> None:
    inputs = tmp_path / "assets"
    inputs.mkdir()
    output = tmp_path / "collected"
    source = inputs / "app.css"
    content = b".example { color: #15362d; padding: 1rem; }\n" * 160
    source.write_bytes(content)

    settings.DEBUG = False
    settings.STATICFILES_DIRS = [inputs]
    settings.STATIC_ROOT = output
    settings.STATICFILES_FINDERS = [
        "django.contrib.staticfiles.finders.FileSystemFinder"
    ]
    settings.STORAGES = {
        **DEFAULT_STORAGES,
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        },
    }
    settings.MIDDLEWARE = ["whitenoise.middleware.WhiteNoiseMiddleware"]

    call_command("collectstatic", interactive=False, verbosity=0)
    first_url = static("app.css")
    assert first_url != "/static/app.css"
    client = Client()
    for encoding in ("gzip", "br"):
        response = client.get(
            first_url, secure=True, headers={"Accept-Encoding": encoding}
        )
        assert response.status_code == 200
        assert response.headers["Content-Encoding"] == encoding
        assert "Accept-Encoding" in response.headers["Vary"]
        assert "immutable" in response.headers["Cache-Control"]
        assert isinstance(response, StreamingHttpResponse)
        compressed = b"".join(response.streaming_content)
        if encoding == "gzip":
            assert gzip.decompress(compressed) == content
        else:
            assert compressed == (output / f"{Path(first_url).name}.br").read_bytes()

    source.write_bytes(content.replace(b"#15362d", b"#122e25"))
    call_command("collectstatic", interactive=False, clear=True, verbosity=0)
    assert static("app.css") != first_url
