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


def test_public_documentation_links_to_files_in_the_repository() -> None:
    root = Path(__file__).resolve().parents[1]
    for name in DOCS:
        document = root / name
        content = document.read_text(encoding="utf-8")
        links = re.findall(r'\]\(([^\s)]+)\)|\bsrc="([^"]+)"', content)
        for markdown, html in links:
            location = urlsplit(markdown or html)
            if location.path and not (location.scheme or location.netloc):
                path = document.parent / unquote(location.path)
                assert path.is_file(), f"{name}: missing {location.path}"
