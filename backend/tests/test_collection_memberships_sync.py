"""RED/GREEN tests for admin collection membership get & sync endpoints."""
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.collections import (
    SyncCollectionMembershipsRequest,
    get_item_collection_memberships_admin,
    sync_item_collection_memberships_admin,
)
from app.infrastructure.db.models.collection import CollectionItemModel, CollectionModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.session import Base


@pytest.mark.asyncio
async def test_get_and_sync_movie_collection_memberships():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            c1 = CollectionModel(name="Franshiza 1", slug="f1", is_franchise=True, category_type="franchise", is_active=True)
            c2 = CollectionModel(name="Franshiza 2", slug="f2", is_franchise=True, category_type="franchise", is_active=True)
            c3 = CollectionModel(name="Mavzu 3", slug="m3", is_franchise=False, category_type="theme", is_active=True)
            m1 = MovieModel(title="Film 1", code="FLM001", short_code="9101", release_year=2025, publish_status="pending")
            m2 = MovieModel(title="Film 2", code="FLM002", short_code="9102", release_year=2024, publish_status="published")
            session.add_all([c1, c2, c3, m1, m2])
            await session.commit()

            # Pre-existing item in c1 for m2 so order increments cleanly
            session.add(CollectionItemModel(collection_id=c1.id, movie_id=m2.id, chronological_order=1, release_order=1, is_locked=True))
            await session.commit()

            # 1. Initially m1 has no memberships
            initial = await get_item_collection_memberships_admin(
                movie_id=m1.id,
                series_id=None,
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert initial["collection_ids"] == []

            # 2. Sync adds m1 to c1 and c2 (deduping duplicates)
            res = await sync_item_collection_memberships_admin(
                payload=SyncCollectionMembershipsRequest(
                    movie_id=m1.id,
                    collection_ids=[c1.id, c2.id, c1.id],
                ),
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert res["added"] == 2
            assert res["removed"] == 0
            assert set(res["collection_ids"]) == {c1.id, c2.id}

            # Verify chronological_order in c1 incremented past existing m2
            c1_row = (
                await session.execute(
                    select(CollectionItemModel).where(
                        CollectionItemModel.collection_id == c1.id,
                        CollectionItemModel.movie_id == m1.id,
                    )
                )
            ).scalar_one()
            assert c1_row.chronological_order == 2
            assert c1_row.release_order == 2
            assert c1_row.is_locked is True

            # 3. Sync again replaces c2 with c3, keeping c1 untouched
            res2 = await sync_item_collection_memberships_admin(
                payload=SyncCollectionMembershipsRequest(
                    movie_id=m1.id,
                    collection_ids=[c1.id, c3.id],
                ),
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert res2["added"] == 1
            assert res2["removed"] == 1
            assert set(res2["collection_ids"]) == {c1.id, c3.id}

            # Verify get endpoint reflects updated state
            after = await get_item_collection_memberships_admin(
                movie_id=m1.id,
                series_id=None,
                db=session,
                admin={"id": 1, "role": "admin"},
            )
            assert set(after["collection_ids"]) == {c1.id, c3.id}

            # 4. Invalid request (neither movie_id nor series_id) raises 400
            with pytest.raises(HTTPException) as exc:
                await sync_item_collection_memberships_admin(
                    payload=SyncCollectionMembershipsRequest(collection_ids=[c1.id]),
                    db=session,
                    admin={"id": 1, "role": "admin"},
                )
            assert exc.value.status_code == 400

            # 5. Missing movie raises 404
            with pytest.raises(HTTPException) as exc_404:
                await sync_item_collection_memberships_admin(
                    payload=SyncCollectionMembershipsRequest(movie_id=999999, collection_ids=[c1.id]),
                    db=session,
                    admin={"id": 1, "role": "admin"},
                )
            assert exc_404.value.status_code == 404
    finally:
        await engine.dispose()
