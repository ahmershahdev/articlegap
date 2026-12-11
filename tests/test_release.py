import tomllib
from pathlib import Path

from gaps.sources.http import USER_AGENT


def test_wikimedia_user_agent_identifies_the_release() -> None:
    root = Path(__file__).resolve().parents[1]
    with (root / "pyproject.toml").open("rb") as file:
        version = tomllib.load(file)["project"]["version"]
    assert USER_AGENT.split()[0] == f"ArticleGap/{version}"
