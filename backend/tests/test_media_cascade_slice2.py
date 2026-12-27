"""TDD tests for Unified Autopilot Slice 2: language/quality cascade, sorting, and dynamic 2GB/4GB limit."""
from __future__ import annotations

import ast
import sys
from pathlib import Path


def test_movie_translation_model_has_no_duplicate_column_declarations():
    path = Path(__file__).resolve().parents[1] / "app" / "infrastructure" / "db" / "models" / "translation.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    movie_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MovieTranslationModel")
    seen: list[str] = []
    for node in movie_cls.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            seen.append(node.target.id)
    assert len(seen) == len(set(seen)), f"Duplicate column annotations found: {seen}"


def test_cascade_decision_keeps_languages_and_upgrades_ts_to_hd():
    from scraper.media_cascade import decide_translation_action, language_rank, quality_rank

    assert language_rank("O'zbekcha") < language_rank("Ruscha") < language_rank("Inglizcha")
    assert quality_rank("1080p") > quality_rank("720p") > quality_rank("480p") > quality_rank("TS") > quality_rank("240p")

    existing_ru_ts = [{"language": "Ruscha", "quality": "TS", "file_size_bytes": 500_000_000}]
    # Same language, higher quality -> upgrade
    assert decide_translation_action(existing_ru_ts, "Ruscha", "720p", 900_000_000) == "upgrade_quality"
    # New language (UZ arrives later) -> add alongside existing RU
    assert decide_translation_action(existing_ru_ts, "O'zbekcha", "720p", 950_000_000) == "add_language"
    # Same language & same quality -> skip
    assert decide_translation_action(existing_ru_ts, "Ruscha", "TS", 500_000_000) == "skip_duplicate"

    existing_uz_1080 = [{"language": "O'zbekcha", "quality": "1080p", "file_size_bytes": 1_600_000_000}]
    # Same language, lower quality -> skip
    assert decide_translation_action(existing_uz_1080, "O'zbekcha", "480p", 600_000_000) == "skip_lower_quality"
    # Different language, identical file size -> skip duplicate
    assert decide_translation_action(existing_uz_1080, "Ruscha", "1080p", 1_600_000_000) == "skip_duplicate"


def test_donor_max_file_bytes_supports_standard_premium_and_env_override(monkeypatch):
    from scraper.media_cascade import get_donor_max_file_bytes

    monkeypatch.delenv("MAX_DONOR_FILE_GB", raising=False)
    assert get_donor_max_file_bytes(is_premium=False) == 1990 * 1024 * 1024
    assert get_donor_max_file_bytes(is_premium=True) == 3980 * 1024 * 1024

    monkeypatch.setenv("MAX_DONOR_FILE_GB", "4")
    assert get_donor_max_file_bytes(is_premium=False) == 3980 * 1024 * 1024

    # Clamp anything above Telegram Premium max (4 GB)
    monkeypatch.setenv("MAX_DONOR_FILE_GB", "10")
    assert get_donor_max_file_bytes(is_premium=True) == 3980 * 1024 * 1024


def test_bot_sort_translations_orders_uz_ru_en_and_quality_desc():
    bot_dir = str(Path(__file__).resolve().parents[2] / "bot")
    if bot_dir not in sys.path:
        sys.path.insert(0, bot_dir)
    from keyboards.translations import _sort_translations

    items = [
        {"id": 1, "language": "Inglizcha", "quality": "1080p"},
        {"id": 2, "language": "Ruscha", "quality": "TS"},
        {"id": 3, "language": "O'zbekcha", "quality": "480p"},
        {"id": 4, "language": "O'zbekcha", "quality": "1080p"},
        {"id": 5, "language": "Ruscha", "quality": "720p"},
    ]
    sorted_ids = [t["id"] for t in _sort_translations(items)]
    assert sorted_ids == [4, 3, 5, 2, 1]


def test_donor_parser_allows_ts_leak_when_flag_enabled(monkeypatch):
    from scraper.telegram_channel_parser import parse_channel_video_post

    monkeypatch.setenv("ALLOW_TS_LEAKS", "true")
    parsed_ts = parse_channel_video_post(
        text="Yangi Film (2026) HDTS O'zbekcha",
        filename="yangi_film_2026_hdts.mp4",
        duration_sec=6000,
    )
    assert parsed_ts.get("skip_reason") is None
    assert parsed_ts["quality"] == "TS"

    monkeypatch.setenv("ALLOW_TS_LEAKS", "false")
    parsed_blocked = parse_channel_video_post(
        text="Yangi Film (2026) HDTS O'zbekcha",
        filename="yangi_film_2026_hdts.mp4",
        duration_sec=6000,
    )
    assert parsed_blocked["skip_reason"] == "camrip_or_ts"
