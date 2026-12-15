from datetime import datetime, timedelta, timezone

import pytest

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.smm import SmmClipJobModel
from app.infrastructure.db.models.translation import MovieTranslationModel
from scraper.smm_rubric_planner import (
    RUBRIC_MODES,
    digits_to_uz_2plus2_spoken,
    lat_to_uz_cyrillic_tts,
    pick_rubric_media,
    select_weekly_rubric,
)

TASHKENT_TZ = timezone(timedelta(hours=5))


def test_select_weekly_rubric_schedule_slots():
    # Daytime slots always pick ordinary 'scene'
    mon_day = datetime(2026, 11, 23, 11, 5, tzinfo=TASHKENT_TZ)
    assert select_weekly_rubric(mon_day, completed_today=[], completed_week=[]) == "scene"

    # Prime evening 21:00 slots rotate all 4 Golden Standard rubrics on Mon/Wed/Fri/Sun
    cases = [
        (datetime(2026, 11, 23, 21, 5, tzinfo=TASHKENT_TZ), "tavsiya"),
        (datetime(2026, 11, 24, 21, 5, tzinfo=TASHKENT_TZ), "scene"),
        (datetime(2026, 11, 25, 21, 5, tzinfo=TASHKENT_TZ), "bilasizmi"),
        (datetime(2026, 11, 27, 21, 5, tzinfo=TASHKENT_TZ), "yangiliklar"),
        (datetime(2026, 11, 29, 21, 5, tzinfo=TASHKENT_TZ), "kadr_ortida"),
    ]
    for dt, expected in cases:
        assert select_weekly_rubric(dt, completed_today=[], completed_week=[]) == expected

    # Never duplicate a rubric on the same day; catch up missed rubric if weekly slot empty
    mon_eve = datetime(2026, 11, 23, 21, 10, tzinfo=TASHKENT_TZ)
    assert select_weekly_rubric(mon_eve, completed_today=["tavsiya"], completed_week=["tavsiya"]) == "scene"
    assert set(RUBRIC_MODES) == {"tavsiya", "bilasizmi", "yangiliklar", "kadr_ortida"}


def test_digits_to_uz_2plus2_spoken_and_cyrillic_tts():
    assert digits_to_uz_2plus2_spoken("1012") == "o'n, o'n ikki"
    assert digits_to_uz_2plus2_spoken("3955") == "o'ttiz to'qqiz, ellik besh"
    assert digits_to_uz_2plus2_spoken("1091") == "o'n, to'qson bir"
    assert digits_to_uz_2plus2_spoken("0508") == "nol besh, nol sakkiz"

    cyr = lat_to_uz_cyrillic_tts("Yo'l to'liq o'zbek tilida qo'shildi. Shoshmang!")
    assert "ў" in cyr and "қ" in cyr and "ш" in cyr
    assert "йўл" in cyr.lower()
    assert "қўшилди" in cyr.lower()


@pytest.mark.asyncio
async def test_pick_rubric_media_selects_eligible_movie_by_rubric(db_session):
    m_old_gem = MovieModel(
        title="Muqaddima",
        code="A1012",
        short_code="1012",
        release_year=2010,
        imdb_rating=8.4,
        tmdb_id=27205,
        genres="Triller, Fantastika",
        publish_status="published",
    )
    m_new_prem = MovieModel(
        title="Yulduzlar sari",
        code="A3955",
        short_code="3955",
        release_year=2026,
        imdb_rating=8.1,
        tmdb_id=1359005,
        genres="Fantastika",
        publish_status="published",
    )
    db_session.add_all([m_old_gem, m_new_prem])
    await db_session.flush()
    db_session.add_all([
        MovieTranslationModel(movie_id=m_old_gem.id, language="O'zbek tilida", storage_channel_message_id=111),
        MovieTranslationModel(movie_id=m_new_prem.id, language="O'zbek tilida", storage_channel_message_id=222),
    ])
    await db_session.flush()

    prem = await pick_rubric_media(db_session, "yangiliklar")
    assert prem is not None and prem["movie_code"] == "3955"

    # Mark 3955 used -> bilasizmi must pick 1012
    db_session.add(SmmClipJobModel(movie_code="3955", title="Yulduzlar sari", media_id=m_new_prem.id, clip_mode="yangiliklar", status="completed"))
    await db_session.flush()

    gem = await pick_rubric_media(db_session, "bilasizmi")
    assert gem is not None and gem["movie_code"] == "1012"


def test_select_daily_slot_mode_runs_two_rubrics_and_one_scene_daily():
    from scraper.smm_rubric_planner import select_daily_slot_mode

    for wd in range(7):
        dt_11 = datetime(2026, 11, 23 + wd, 11, 5, tzinfo=TASHKENT_TZ)
        dt_16 = datetime(2026, 11, 23 + wd, 16, 5, tzinfo=TASHKENT_TZ)
        dt_21 = datetime(2026, 11, 23 + wd, 21, 5, tzinfo=TASHKENT_TZ)
        m1 = select_daily_slot_mode(dt_11, completed_today=[])
        m2 = select_daily_slot_mode(dt_16, completed_today=[m1])
        m3 = select_daily_slot_mode(dt_21, completed_today=[m1, m2])
        assert m1 in RUBRIC_MODES
        assert m2 == "scene"
        assert m3 in RUBRIC_MODES and m3 != m1
        # Once morning already ran 1 rubric, repeated morning check returns scene (no infinite morning rubric)
        assert select_daily_slot_mode(dt_11, completed_today=[m1]) == "scene"
        # Once 2 rubrics already ran today, extra slot falls back to scene
        assert select_daily_slot_mode(dt_21, completed_today=[m1, m3]) == "scene"


@pytest.mark.asyncio
async def test_pick_rubric_media_blocks_low_imdb_trash_even_in_yangiliklar(db_session):
    from sqlalchemy import delete
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.smm import SmmClipJobModel
    from app.infrastructure.db.models.translation import MovieTranslationModel
    from scraper.smm_rubric_planner import pick_rubric_media

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(MovieTranslationModel))
    await db_session.execute(delete(MovieModel))

    low_1 = MovieModel(title="Eski Yashil", code="LOW1", short_code="9801", release_year=1990, imdb_rating=4.7, publish_status="published")
    low_2 = MovieModel(title="Ov Qil", code="LOW2", short_code="9802", release_year=1971, imdb_rating=6.2, publish_status="published")
    good = MovieModel(title="Yangi Hit", code="GOD1", short_code="9803", release_year=2025, imdb_rating=7.4, publish_status="published")
    db_session.add_all([low_1, low_2, good])
    await db_session.flush()
    db_session.add_all([
        MovieTranslationModel(movie_id=low_1.id, language="O'zbekcha", storage_channel_message_id=101),
        MovieTranslationModel(movie_id=low_2.id, language="O'zbekcha", storage_channel_message_id=102),
        MovieTranslationModel(movie_id=good.id, language="O'zbekcha", storage_channel_message_id=103),
    ])
    await db_session.commit()

    picked = await pick_rubric_media(db_session, "yangiliklar")
    assert picked is not None and picked["movie_code"] == "9803"
    db_session.add(SmmClipJobModel(movie_code="9803", title="Yangi Hit", media_id=good.id, media_type="movie", clip_mode="yangiliklar", status="completed"))
    await db_session.commit()

    assert await pick_rubric_media(db_session, "yangiliklar") is None

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(MovieTranslationModel))
    await db_session.execute(delete(MovieModel))
    await db_session.commit()


@pytest.mark.asyncio
async def test_pick_rubric_media_falls_back_to_scene_only_movie_without_rubric(db_session):
    from sqlalchemy import delete
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.smm import SmmClipJobModel
    from app.infrastructure.db.models.translation import MovieTranslationModel
    from scraper.smm_rubric_planner import pick_rubric_media

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(MovieTranslationModel))
    await db_session.execute(delete(MovieModel))

    movie = MovieModel(title="Scene Only Hit", code="SCN1", short_code="9810", release_year=2025, imdb_rating=8.4, tmdb_id=55501, publish_status="published")
    db_session.add(movie)
    await db_session.flush()
    db_session.add(MovieTranslationModel(movie_id=movie.id, language="O'zbekcha", storage_channel_message_id=201))
    db_session.add(SmmClipJobModel(movie_code="9810", title="Scene Only Hit", media_id=movie.id, media_type="movie", clip_mode="scene", status="completed"))
    await db_session.commit()

    picked = await pick_rubric_media(db_session, "bilasizmi")
    assert picked is not None and picked["movie_code"] == "9810"

    db_session.add(SmmClipJobModel(movie_code="9810", title="Scene Only Hit", media_id=movie.id, media_type="movie", clip_mode="bilasizmi", status="completed"))
    await db_session.commit()
    assert await pick_rubric_media(db_session, "bilasizmi") is None

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(MovieTranslationModel))
    await db_session.execute(delete(MovieModel))
    await db_session.commit()

