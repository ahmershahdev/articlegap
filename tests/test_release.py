import tomllib
from pathlib import Path

from gaps.sources.http import USER_AGENT

ROOT = Path(__file__).resolve().parents[1]


def test_wikimedia_user_agent_identifies_the_release() -> None:
    with (ROOT / "pyproject.toml").open("rb") as file:
        version = tomllib.load(file)["project"]["version"]
    assert USER_AGENT.split()[0] == f"ArticleGap/{version}"


def test_dockerfile_uses_posix_heredoc_line_endings() -> None:
    assert b"\r" not in (ROOT / "Dockerfile").read_bytes()
