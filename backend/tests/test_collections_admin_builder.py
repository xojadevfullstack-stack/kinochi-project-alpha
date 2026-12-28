"""RED/GREEN tests for admin collections detail, drag-drop reorder, and canon auto-fill."""
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.collections import (
    BatchCollectionItemEntry,
    BatchCollectionItemsRequest,
    CollectionCreate,
    ReorderCollectionItemsRequest,
    auto_fill_collection_from_canon,
    batch_add_items_to_collection,
    create_collection,
    get_collection_admin_detail,
    list_collections_admin,
    normalize_collection_category,
    reorder_collection_items,
)
from app.infrastructure.db.models.collection import CollectionItemModel, CollectionModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.session import Base


@pytest.mark.asyncio
async def test_admin_collection_detail_includes_drafts_reorder_and_autofill_canon():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            col = CollectionModel(
                name="Dyuna Olami",
                slug="dune",
                is_franchise=True,
                category_type="franchise",
                is_active=True,
            )
            m1 = MovieModel(
                title="Dyuna 1",
                code="DUNE01",
                short_code="8001",
                tmdb_id=438631,
                release_year=2021,
                publish_status="published",
            )
            m2 = MovieModel(
                title="Dyuna 2",
                code="DUNE02",
                short_code="8002",
                tmdb_id=693134,
                release_year=2024,
                publish_status="pending",
            )
            session.add_all([col, m1, m2])
            await session.commit()

            # 1. Auto-fill canon from CANON_FRANCHISES["dune"]
            res = await auto_fill_collection_from_canon(
                collection_id=col.id,
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert res["added"] == 2

            # Idempotent second run adds 0
            res2 = await auto_fill_collection_from_canon(
                collection_id=col.id,
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert res2["added"] == 0

            # 2. Admin detail includes draft/pending m2 as well
            detail = await get_collection_admin_detail(
                collection_id=col.id,
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert len(detail.items) == 2
            assert [it.movie.code for it in detail.items if it.movie] == ["DUNE01", "DUNE02"]

            # 3. Drag-and-drop reorder swaps chronological_order
            reversed_ids = [detail.items[1].id, detail.items[0].id]
            await reorder_collection_items(
                collection_id=col.id,
                payload=ReorderCollectionItemsRequest(item_ids=reversed_ids),
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            rows = (
                await session.execute(
                    select(CollectionItemModel)
                    .where(CollectionItemModel.collection_id == col.id)
                    .order_by(CollectionItemModel.chronological_order.asc())
                )
            ).scalars().all()
            assert [r.id for r in rows] == reversed_ids
            assert [r.chronological_order for r in rows] == [1, 2]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_admin_list_includes_inactive_normalizes_thematic_and_batch_adds():
    assert normalize_collection_category("thematic", True) == ("theme", False)
    assert normalize_collection_category("chronology", False) == ("chronology", True)
    assert normalize_collection_category("franchise", False) == ("franchise", False)

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            c_theme = await create_collection(
                data=CollectionCreate(
                    name="Qishki Filmlar",
                    slug="qishki-filmlar",
                    category_type="thematic",
                    is_franchise=True,
                    is_active=False,
                ),
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert c_theme.category_type == "theme"
            assert c_theme.is_franchise is False

            m1 = MovieModel(
                title="Uyda Yolg'iz 1",
                code="HOME01",
                short_code="9001",
                release_year=1990,
                publish_status="pending",
            )
            m2 = MovieModel(
                title="Uyda Yolg'iz 2",
                code="HOME02",
                short_code="9002",
                release_year=1992,
                publish_status="published",
            )
            session.add_all([m1, m2])
            await session.commit()

            batch_res = await batch_add_items_to_collection(
                collection_id=c_theme.id,
                payload=BatchCollectionItemsRequest(
                    items=[
                        BatchCollectionItemEntry(movie_id=m1.id, timeline_event_desc="1990"),
                        BatchCollectionItemEntry(movie_id=m2.id, timeline_event_desc="1992"),
                        BatchCollectionItemEntry(movie_id=m1.id, timeline_event_desc="dup"),
                    ]
                ),
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert batch_res["added"] == 2
            assert batch_res["skipped"] == 1

            admin_list = await list_collections_admin(
                category_type="theme",
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert len(admin_list) == 1
            assert admin_list[0].id == c_theme.id
            assert admin_list[0].is_active is False
            assert admin_list[0].items_count == 2
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_update_collection_item_resequences_without_duplicates_and_normalizes_detail():
    from app.api.v1.collections import CollectionItemUpdate, update_collection_item
    from app.infrastructure.db.models.collection import CollectionModel

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            col = CollectionModel(
                name="Legacy Themed",
                slug="legacy-themed",
                is_franchise=True,
                category_type="thematic",
                is_active=True,
                sort_order=1,
            )
            m1 = MovieModel(title="A", code="A1", short_code="9101", release_year=2001, publish_status="published")
            m2 = MovieModel(title="B", code="B1", short_code="9102", release_year=2002, publish_status="published")
            m3 = MovieModel(title="C", code="C1", short_code="9103", release_year=2003, publish_status="published")
            session.add_all([col, m1, m2, m3])
            await session.flush()

            it1 = CollectionItemModel(collection_id=col.id, movie_id=m1.id, chronological_order=1, release_order=1)
            it2 = CollectionItemModel(collection_id=col.id, movie_id=m2.id, chronological_order=2, release_order=2)
            it3 = CollectionItemModel(collection_id=col.id, movie_id=m3.id, chronological_order=3, release_order=3)
            session.add_all([it1, it2, it3])
            await session.commit()

            detail_before = await get_collection_admin_detail(
                collection_id=col.id,
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert detail_before.category_type == "theme"

            # Move item #3 to position #1 -> must re-sequence cleanly [3, 1, 2] -> [1, 2, 3], no duplicate #1!
            await update_collection_item(
                item_id=it3.id,
                data=CollectionItemUpdate(chronological_order=1),
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            detail_after = await get_collection_admin_detail(
                collection_id=col.id,
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert [it.movie.code for it in detail_after.items if it.movie] == ["C1", "A1", "B1"]
            assert [it.chronological_order for it in detail_after.items] == [1, 2, 3]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_reorder_syncs_release_order_for_franchise_but_preserves_for_chronology():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            c_fr = CollectionModel(name="Taxi", slug="taxi-test", is_franchise=True, category_type="franchise", is_active=True)
            c_ch = CollectionModel(name="MCU", slug="mcu-test", is_franchise=True, category_type="chronology", is_active=True)
            m1 = MovieModel(title="Taksi 3", code="TX3", short_code="9203", release_year=2003, publish_status="published")
            m2 = MovieModel(title="Taksi 4", code="TX4", short_code="9204", release_year=2007, publish_status="published")
            session.add_all([c_fr, c_ch, m1, m2])
            await session.flush()

            # Simulate Taksi 3 added late with stale release_order=5 while Taksi 4 has release_order=3
            fr_3 = CollectionItemModel(collection_id=c_fr.id, movie_id=m1.id, chronological_order=1, release_order=5)
            fr_4 = CollectionItemModel(collection_id=c_fr.id, movie_id=m2.id, chronological_order=2, release_order=3)
            ch_1 = CollectionItemModel(collection_id=c_ch.id, movie_id=m1.id, chronological_order=2, release_order=1)
            ch_2 = CollectionItemModel(collection_id=c_ch.id, movie_id=m2.id, chronological_order=1, release_order=2)
            session.add_all([fr_3, fr_4, ch_1, ch_2])
            await session.commit()

            # Reorder franchise: [Taksi 3, Taksi 4] -> BOTH chronological_order AND release_order must become [1, 2]
            await reorder_collection_items(
                collection_id=c_fr.id,
                payload=ReorderCollectionItemsRequest(item_ids=[fr_3.id, fr_4.id]),
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            fr_rows = (
                await session.execute(
                    select(CollectionItemModel)
                    .where(CollectionItemModel.collection_id == c_fr.id)
                    .order_by(CollectionItemModel.chronological_order.asc())
                )
            ).scalars().all()
            assert [(r.movie_id, r.chronological_order, r.release_order) for r in fr_rows] == [
                (m1.id, 1, 1),
                (m2.id, 2, 2),
            ]

            # Reorder chronology: [ch_2, ch_1] -> chronological_order updates to [1, 2], release_order stays [2, 1]
            await reorder_collection_items(
                collection_id=c_ch.id,
                payload=ReorderCollectionItemsRequest(item_ids=[ch_2.id, ch_1.id]),
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            ch_rows = (
                await session.execute(
                    select(CollectionItemModel)
                    .where(CollectionItemModel.collection_id == c_ch.id)
                    .order_by(CollectionItemModel.chronological_order.asc())
                )
            ).scalars().all()
            assert [(r.id, r.chronological_order, r.release_order) for r in ch_rows] == [
                (ch_2.id, 1, 2),
                (ch_1.id, 2, 1),
            ]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_movie_franchise_context_handles_multiple_collections_and_prefers_franchise():
    from app.api.v1.collections import get_movie_franchise_context
    from starlette.requests import Request

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            m1 = MovieModel(title="O'rgimchak odam", code="SPD1", short_code="8101", release_year=2002, publish_status="published")
            m2 = MovieModel(title="O'rgimchak odam 2", code="SPD2", short_code="8102", release_year=2004, publish_status="published")
            c_dir = CollectionModel(name="Sem Reymi", slug="sem-reymi", category_type="director", is_franchise=False, is_active=True)
            c_mcu = CollectionModel(name="MCU", slug="mcu", category_type="chronology", is_franchise=True, is_active=True)
            c_fr = CollectionModel(name="O'rgimchak odam", slug="spider-man", category_type="franchise", is_franchise=True, is_active=True)
            session.add_all([m1, m2, c_dir, c_mcu, c_fr])
            await session.flush()
            session.add_all([
                CollectionItemModel(collection_id=c_dir.id, movie_id=m1.id, chronological_order=1, release_order=1),
                CollectionItemModel(collection_id=c_mcu.id, movie_id=m1.id, chronological_order=2, release_order=2),
                CollectionItemModel(collection_id=c_fr.id, movie_id=m1.id, chronological_order=1, release_order=1),
                CollectionItemModel(collection_id=c_fr.id, movie_id=m2.id, chronological_order=2, release_order=2),
            ])
            await session.commit()

            req = Request({"type": "http", "method": "GET", "path": "/api/v1/collections/movie-context/SPD1", "headers": []})
            ctx = await get_movie_franchise_context(request=req, movie_code="SPD1", db=session)
            assert ctx.collection_slug == "spider-man"
            assert ctx.total_parts == 2
            assert ctx.next_item is not None and ctx.next_item.movie.code == "SPD2"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_movie_franchise_context_excludes_actor_director_theme_collections():
    from app.api.v1.collections import get_movie_franchise_context
    from fastapi import HTTPException
    from starlette.requests import Request

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            m1 = MovieModel(title="Interstellar", code="INTS1", short_code="8201", release_year=2014, publish_status="published")
            c_act = CollectionModel(name="Enn Xeteuey", slug="enn-xeteuey", category_type="actor", is_franchise=False, is_active=True)
            c_dir = CollectionModel(name="Kristofer Nolan", slug="nolan", category_type="director", is_franchise=False, is_active=True)
            c_th = CollectionModel(name="Kosmos", slug="kosmos", category_type="theme", is_franchise=False, is_active=True)
            session.add_all([m1, c_act, c_dir, c_th])
            await session.flush()
            session.add_all([
                CollectionItemModel(collection_id=c_act.id, movie_id=m1.id, chronological_order=1, release_order=1),
                CollectionItemModel(collection_id=c_dir.id, movie_id=m1.id, chronological_order=1, release_order=1),
                CollectionItemModel(collection_id=c_th.id, movie_id=m1.id, chronological_order=1, release_order=1),
            ])
            await session.commit()

            req = Request({"type": "http", "method": "GET", "path": "/api/v1/collections/movie-context/INTS1", "headers": []})
            with pytest.raises(HTTPException) as exc:
                await get_movie_franchise_context(request=req, movie_code="INTS1", db=session)
            assert exc.value.status_code == 404
    finally:
        await engine.dispose()
