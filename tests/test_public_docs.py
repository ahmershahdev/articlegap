import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

DOCS = (
    "README.md",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "docs/api.md",
    "docs/organiser-guide.md",
    "llms.txt",
    "llms-full.txt",
)
ROOT = Path(__file__).resolve().parents[1]


def test_public_documentation_links_to_files_in_the_repository() -> None:
    for name in DOCS:
        document = ROOT / name
        content = document.read_text(encoding="utf-8")
        links = re.findall(r'\]\(([^\s)]+)\)|\b(?:href|src)="([^"]+)"', content)
        for markdown, html in links:
            location = urlsplit(markdown or html)
            if location.path and not (location.scheme or location.netloc):
                path = document.parent / unquote(location.path)
                assert path.is_file(), f"{name}: missing {location.path}"


def test_readme_has_centered_branding_and_a_results_screenshot() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert '<h1 align="center">ArticleGap</h1>' in readme
    assert re.search(
        r'<p align="center">\s*<img\b[^>]*src="gaps/static/site/logo\.png"',
        readme,
    )
    assert re.search(r"!\[[^\]]+\]\(docs/screenshots/results\.webp\)", readme)
