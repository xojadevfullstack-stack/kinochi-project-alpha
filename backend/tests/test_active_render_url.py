"""Regression checks ensuring retired Render URL (-9g6j) is replaced by Render A."""

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
ACTIVE_RENDER_URL = "https://kinochi-project-alpha.onrender.com"
RETIRED_RENDER_URL = "https://kinochi-project-alpha-9g6j.onrender.com"


def test_runtime_files_do_not_reference_retired_render_url():
    checked_paths = [
        REPO_ROOT / "website" / "lib" / "api.ts",
        REPO_ROOT / "admin-panel" / "lib" / "api.ts",
        REPO_ROOT / "admin-panel" / "next.config.mjs",
        REPO_ROOT / "backend" / "app" / "api" / "v1" / "posters.py",
        REPO_ROOT / "backend" / "app" / "api" / "v1" / "smm.py",
        REPO_ROOT / "bot" / "services" / "api_client.py",
        REPO_ROOT / "scraper" / "smm_pipeline.py",
        REPO_ROOT / "scraper" / "smm_worker.py",
    ]
    for path in checked_paths:
        text = path.read_text(encoding="utf-8")
        assert RETIRED_RENDER_URL not in text, f"Retired Render URL still present in {path}"
        assert ACTIVE_RENDER_URL in text, f"Active Render URL missing in {path}"


def test_posters_default_public_url_points_to_active_render_a(monkeypatch):
    from app.api.v1.posters import build_telegram_poster_url

    monkeypatch.delenv("PUBLIC_API_BASE_URL", raising=False)
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    url = build_telegram_poster_url("AgACAgIAAyEGAATgPfgXAATestFileId123456")
    assert url.startswith(f"{ACTIVE_RENDER_URL}/api/v1/posters/tg/")


def test_frontend_api_clients_normalize_missing_api_v1_suffix():
    for path in (
        REPO_ROOT / "website" / "lib" / "api.ts",
        REPO_ROOT / "admin-panel" / "lib" / "api.ts",
        REPO_ROOT / "admin-panel" / "next.config.mjs",
    ):
        text = path.read_text(encoding="utf-8")
        assert "/api/v1" in text
        assert "endsWith(\"/api/v1\")" in text or "endsWith('/api/v1')" in text
