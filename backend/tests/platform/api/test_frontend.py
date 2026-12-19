"""The built page is served at / when configured, behind the API routes."""

from pathlib import Path

import pytest
from app_world import World
from fastapi.testclient import TestClient

from loan_agent.application.mortgage_sample import SAMPLE_FILE


def built_page(dist: Path) -> None:
    """The files every build of the page carries: its index and the sample mortgage."""
    (dist / "index.html").write_text("<h1>page</h1>")
    (dist / SAMPLE_FILE).write_text("מסלול 1", encoding="utf-8")


def test_frontend_is_served_when_configured(tmp_path: Path, public_key: Path) -> None:
    built_page(tmp_path)
    with World().client(public_key, token=None, agent_frontend_dist=tmp_path) as client:
        assert client.get("/").text == "<h1>page</h1>"
        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/health").json() == {"status": "ok"}


def test_the_page_is_revalidated_on_every_load_and_its_assets_are_not(
    tmp_path: Path, public_key: Path
) -> None:
    built_page(tmp_path)
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-1a2b.js").write_text("run()")
    with World().client(public_key, token=None, agent_frontend_dist=tmp_path) as client:
        assert client.get("/").headers["cache-control"] == "no-cache"
        assert "cache-control" not in client.get("/assets/index-1a2b.js").headers


def test_a_plain_text_file_is_revalidated_on_every_load(tmp_path: Path, public_key: Path) -> None:
    built_page(tmp_path)
    with World().client(public_key, token=None, agent_frontend_dist=tmp_path) as client:
        assert client.get(f"/{SAMPLE_FILE}").headers["cache-control"] == "no-cache"


def test_missing_index_fails_startup(tmp_path: Path, public_key: Path) -> None:
    with pytest.raises(FileNotFoundError, match="AGENT_FRONTEND_DIST"):
        World().app(public_key, agent_frontend_dist=tmp_path)


def test_no_frontend_by_default(public_key: Path) -> None:
    with TestClient(World().app(public_key)) as client:
        assert client.get("/").status_code == 404
