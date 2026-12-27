"""TDD tests for Slice 5 bot language/quality summary line on media info cards."""
from __future__ import annotations

import sys
from pathlib import Path

BOT_DIR = str(Path(__file__).resolve().parents[1])
if BOT_DIR not in sys.path:
    sys.path.insert(0, BOT_DIR)


def test_format_media_languages_summary_orders_uz_ru_en_and_handles_empty():
    from utils.info_sender import format_media_languages_summary

    assert format_media_languages_summary([]) == ""
    assert format_media_languages_summary(None) == ""

    trs = [
        {"language": "Inglizcha", "quality": "1080p"},
        {"language": "Ruscha", "quality": "TS"},
        {"language": "O'zbekcha", "quality": "720p"},
        {"language": "O'zbekcha", "quality": "480p"},
    ]
    summary = format_media_languages_summary(trs)
    assert "UZ" in summary and "RU" in summary and "EN" in summary
    assert summary.index("UZ") < summary.index("RU") < summary.index("EN")
    assert "1080p" in summary

    ts_only = format_media_languages_summary([{"language": "Ruscha", "quality": "TS"}])
    assert "RU" in ts_only and "TS" in ts_only
