"""
Concrete implementation of IMovieRepository.
"""
import logging
import re
from typing import Sequence
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

logger = logging.getLogger(__name__)

from app.domain.movies.entities import Movie
from app.domain.movies.repository import IMovieRepository
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.category import CategoryModel
from app.infrastructure.db.models.translation import MovieTranslationModel
from app.infrastructure.db.query_filters import (
    anime_condition,
    build_catalog_order_by,
    build_genre_conditions,
    build_genre_search_conditions,
    build_multilingual_title_conditions,
    exclude_adult_media,
    exclude_anime_media,
    non_anime_condition,
    published_only,
)


class MovieRepositoryImpl(IMovieRepository):
    def __init__(self, session: AsyncSession):
        self.session = session

    def _to_domain(self, model: MovieModel) -> Movie:
        entity = Movie.model_validate(model)
        if entity.translations:
            entity.translations.sort(key=lambda t: (t.part_number is None, t.part_number or 0, t.id or 0))
        return entity

    async def _next_short_code(self) -> str:
        """Return the next unused global numeric short_code."""
        from app.infrastructure.db.short_code_alloc import next_global_short_code

        return await next_global_short_code(self.session)

    async def create(self, movie: Movie, category_ids: list[int] | None = None, page_ids: list[int] | None = None) -> Movie:
        model = MovieModel(**movie.model_dump(exclude={"id", "created_at", "updated_at", "categories", "translations", "pages"}, exclude_unset=True))
        if not model.short_code:
            model.short_code = await self._next_short_code()
        
        if category_ids:
            result = await self.session.execute(select(CategoryModel).where(CategoryModel.id.in_(category_ids)))
            categories = result.scalars().all()
            model.categories = list(categories)
            
        if page_ids:
            from app.infrastructure.db.models.page import PageModel
            result = await self.session.execute(select(PageModel).where(PageModel.id.in_(page_ids)))
            pages = result.scalars().all()
            model.pages = list(pages)
            
        self.session.add(model)
        await self.session.flush()
        await self.session.refresh(model)

        # Automatic franchise canonical placement
        try:
            from app.core.franchise_canon import find_canon_match
            from app.infrastructure.db.models.collection import CollectionModel, CollectionItemModel
            canon_match = find_canon_match(model.tmdb_id, model.title)
            if not canon_match and model.original_title:
                canon_match = find_canon_match(model.tmdb_id, model.original_title)

            if canon_match:
                from app.core.franchise_canon import COLLECTION_SLUG_ALIASES
                f_slug, canon_item = canon_match
                candidate_slugs = COLLECTION_SLUG_ALIASES.get(f_slug, (f_slug,))
                col_res = await self.session.execute(
                    select(CollectionModel).where(CollectionModel.slug.in_(candidate_slugs)).limit(1)
                )
                col = col_res.scalar_one_or_none()
                if col:
                    ci_res = await self.session.execute(
                        select(CollectionItemModel).where(
                            CollectionItemModel.collection_id == col.id,
                            or_(
                                CollectionItemModel.movie_id == model.id,
                                CollectionItemModel.chronological_order == canon_item["chronological_order"],
                            ),
                        )
                    )
                    if not ci_res.scalar_one_or_none():
                        new_ci = CollectionItemModel(
                            collection_id=col.id,
                            movie_id=model.id,
                            chronological_order=canon_item["chronological_order"],
                            release_order=canon_item["release_order"],
                            timeline_event_desc=canon_item.get("timeline_event_desc"),
                            is_locked=False,
                        )
                        self.session.add(new_ci)
                        await self.session.flush()
        except Exception as e:
            logger.warning(f"Avtomatik franshiza kanonik joylashtirishda xatolik: {e}")

        return self._to_domain(model)

    async def get_by_id(self, movie_id: int, publish_status: str | None = None) -> Movie | None:
        stmt = select(MovieModel).options(
            selectinload(MovieModel.categories),
            selectinload(MovieModel.translations),
            selectinload(MovieModel.pages)
        ).where(MovieModel.id == movie_id)
        if publish_status == "published":
            stmt = published_only(stmt, MovieModel)
        elif publish_status is not None and publish_status != "all":
            stmt = stmt.where(MovieModel.publish_status == publish_status)
        result = await self.session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def get_by_code(self, code: str, publish_status: str | None = None) -> Movie | None:
        clean_code = code.strip()
        if not clean_code:
            return None

        def _base_stmt():
            stmt = select(MovieModel).options(
                selectinload(MovieModel.categories),
                selectinload(MovieModel.translations),
                selectinload(MovieModel.pages)
            )
            if publish_status == "published":
                stmt = published_only(stmt, MovieModel)
            elif publish_status is not None and publish_status != "all":
                stmt = stmt.where(MovieModel.publish_status == publish_status)
            return stmt

        stmt_primary = _base_stmt().where(
            or_(
                func.lower(MovieModel.code) == func.lower(clean_code),
                MovieModel.short_code == clean_code,
            )
        )
        model = (await self.session.execute(stmt_primary)).scalars().first()
        if model:
            return self._to_domain(model)

        if clean_code.isdigit() and len(clean_code) <= 9:
            from app.infrastructure.db.models.series import EpisodeModel

            ep_claim = (
                await self.session.execute(
                    select(EpisodeModel.id)
                    .where(or_(EpisodeModel.short_code == clean_code, EpisodeModel.code == clean_code))
                    .limit(1)
                )
            ).scalar_one_or_none()
            if ep_claim is not None:
                return None

            num_id = int(clean_code)
            if 0 < num_id <= 2_147_483_647:
                stmt_id = _base_stmt().where(MovieModel.id == num_id)
                model = (await self.session.execute(stmt_id)).scalars().first()
                if model:
                    return self._to_domain(model)

        return None


    async def get_by_source(self, chat_id: int, topic_id: int | None = None) -> Movie | None:
        if topic_id is None:
            raise ValueError("topic_id is mandatory for get_by_source")
        stmt = select(MovieModel).options(
            selectinload(MovieModel.categories),
            selectinload(MovieModel.translations),
            selectinload(MovieModel.pages)
        ).where(
            MovieModel.source_chat_id == chat_id,
            MovieModel.source_topic_id == topic_id
        )
        result = await self.session.execute(stmt)
        models = list(result.scalars().all())

        # Ham kino ham serial manbasi borligini tekshirish
        from app.infrastructure.db.models.source import SourceModel
        from app.infrastructure.db.session import async_session_factory
        from app.core.admission_gate import record_rejection

        stmt_s = select(SourceModel).where(
            SourceModel.chat_id == chat_id,
            SourceModel.topic_id == topic_id,
        )
        res_s = await self.session.execute(stmt_s)
        series_sources = list(res_s.scalars().all())

        if len(models) > 1 or (len(models) >= 1 and len(series_sources) >= 1):
            defect_msg = f"Ambiguous topic: multiple entities ({len(models)} movies, {len(series_sources)} series) found for chat_id={chat_id}, topic_id={topic_id}"
            try:
                async with async_session_factory() as reject_session:
                    await record_rejection(
                        session=reject_session,
                        media_type="movie",
                        source="auto_index",
                        source_key=f"{chat_id}:{topic_id}",
                        title=f"Ambiguous topic {chat_id}:{topic_id}",
                        payload={"chat_id": chat_id, "topic_id": topic_id, "movie_count": len(models), "series_count": len(series_sources)},
                        defects=[{"field": "topic_id", "defect": "ambiguous_topic", "reason": defect_msg}],
                        status="rejected"
                    )
                    await reject_session.commit()
            except Exception as e:
                logger.warning(f"Could not record rejection in independent session: {e}")
            raise ValueError(defect_msg)

        if len(models) == 0:
            return None
        return self._to_domain(models[0])

    async def search_by_title(
        self,
        title_query: str,
        skip: int = 0,
        limit: int = 20,
        publish_status: str | None = None,
        include_adult: bool = True,
    ) -> tuple[Sequence[Movie], int]:
        clean_q = str(title_query).strip()
        code_q = clean_q.lstrip("#").strip()
        conditions = build_multilingual_title_conditions(MovieModel, clean_q)
        conditions.extend(build_genre_search_conditions(MovieModel, clean_q))
        if code_q:
            conditions.append(MovieModel.code.ilike(f"%{code_q}%"))
            conditions.append(MovieModel.short_code == code_q)
            if code_q.isdigit():
                conditions.append(MovieModel.id == int(code_q))
        elif clean_q.isdigit():
            conditions.append(MovieModel.short_code == clean_q)
            conditions.append(MovieModel.id == int(clean_q))

        query = select(MovieModel).options(
            selectinload(MovieModel.categories),
            selectinload(MovieModel.translations),
            selectinload(MovieModel.pages)
        ).where(or_(*conditions))
        if publish_status == "published":
            query = published_only(query, MovieModel)
        elif publish_status is not None and publish_status != "all":
            query = query.filter(MovieModel.publish_status == publish_status)
        
        if not include_adult:
            query = exclude_adult_media(query, MovieModel)
        count_query = select(func.count()).select_from(query.subquery())
        total = await self.session.scalar(count_query)
        
        result = await self.session.execute(query.order_by(MovieModel.id.desc()).offset(skip).limit(limit))
        models = result.scalars().all()
        
        return [self._to_domain(m) for m in models], total or 0

    async def list_movies(
        self,
        skip: int = 0,
        limit: int = 20,
        category_id: int | None = None,
        page_id: int | None = None,
        exclude_paged: bool = False,
        publish_status: str | None = None,
        genre: str | None = None,
        year: int | None = None,
        search: str | None = None,
        sort: str | None = None,
        include_adult: bool = True,
        exclude_anime: bool = False,
        source_type: str | None = None,
    ) -> tuple[Sequence[Movie], int]:
        query = select(MovieModel).options(
            selectinload(MovieModel.categories),
            selectinload(MovieModel.translations),
            selectinload(MovieModel.pages)
        )
        if publish_status == "published":
            query = published_only(query, MovieModel)
        elif publish_status is not None and publish_status != "all":
            query = query.filter(MovieModel.publish_status == publish_status)

        if not include_adult:
            query = exclude_adult_media(query, MovieModel)

        if category_id:
            if category_id == 40:
                query = query.filter(
                    or_(MovieModel.categories.any(id=40), MovieModel.pages.any(id=5)),
                    non_anime_condition(MovieModel),
                )
            elif category_id == 2:
                query = query.filter(anime_condition(MovieModel))
            elif category_id == 22:
                query = query.filter(
                    or_(MovieModel.categories.any(id=22), MovieModel.pages.any(id=8)),
                    non_anime_condition(MovieModel),
                )
            else:
                query = query.filter(MovieModel.categories.any(id=category_id))

        if genre:
            genre_conds = build_genre_conditions(MovieModel, genre)
            if genre_conds:
                query = query.filter(or_(*genre_conds))

        if year:
            query = query.filter(MovieModel.release_year == year)

        if search:
            clean_s = search.strip()
            code_s = clean_s.lstrip("#").strip()
            s_conditions = build_multilingual_title_conditions(MovieModel, clean_s)
            s_conditions.extend(build_genre_search_conditions(MovieModel, clean_s))
            s_conditions.append(MovieModel.genres.ilike(f'%{clean_s}%'))
            if code_s:
                s_conditions.append(MovieModel.code.ilike(f'%{code_s}%'))
                s_conditions.append(MovieModel.short_code == code_s)
                if code_s.isdigit():
                    s_conditions.append(MovieModel.id == int(code_s))
            query = query.filter(or_(*s_conditions))

        if source_type and source_type != "all":
            query = query.filter(MovieModel.source_type == source_type)

        if page_id:
            if page_id == 5:
                query = query.filter(
                    or_(MovieModel.pages.any(id=5), MovieModel.categories.any(id=40)),
                    non_anime_condition(MovieModel),
                )
            elif page_id == 1:
                query = query.filter(anime_condition(MovieModel))
            elif page_id == 8:
                query = query.filter(
                    or_(MovieModel.pages.any(id=8), MovieModel.categories.any(id=22)),
                    non_anime_condition(MovieModel),
                )
            else:
                query = query.filter(MovieModel.pages.any(id=page_id))
        elif exclude_paged:
            query = query.filter(
                ~MovieModel.pages.any(),
                ~MovieModel.categories.any(CategoryModel.id.in_([2, 22, 40])),
                non_anime_condition(MovieModel),
            )

        if exclude_anime:
            query = exclude_anime_media(query, MovieModel)

        if not include_adult:
            query = exclude_adult_media(query, MovieModel)
        count_query = select(func.count()).select_from(query.subquery())
        total = await self.session.scalar(count_query)
        
        order_clause = build_catalog_order_by(MovieModel, sort)

        result = await self.session.execute(query.order_by(*order_clause).offset(skip).limit(limit))
        models = result.scalars().all()
        
        return [self._to_domain(m) for m in models], total or 0

    async def update(self, movie: Movie, category_ids: list[int] | None = None, page_ids: list[int] | None = None) -> Movie:
        model = await self.session.get(MovieModel, movie.id)
        if not model:
            raise ValueError(f"Movie with id {movie.id} not found")
            
        update_data = movie.model_dump(exclude={"id", "created_at", "updated_at", "categories", "translations", "pages"}, exclude_unset=True)
        for key, value in update_data.items():
            setattr(model, key, value)
            
        if category_ids is not None:
            result = await self.session.execute(select(CategoryModel).where(CategoryModel.id.in_(category_ids)))
            categories = result.scalars().all()
            model.categories = list(categories)
            
        if page_ids is not None:
            from app.infrastructure.db.models.page import PageModel
            result = await self.session.execute(select(PageModel).where(PageModel.id.in_(page_ids)))
            pages = result.scalars().all()
            model.pages = list(pages)
            
        await self.session.flush()
        await self.session.refresh(model)
        return self._to_domain(model)

    async def delete(self, movie_id: int) -> bool:
        model = await self.session.get(MovieModel, movie_id)
        if not model:
            return False
        await self.session.delete(model)
        await self.session.flush()
        return True

    async def add_translation(
        self,
        movie_id: int,
        language: str,
        telegram_file_id: str,
        storage_channel_message_id: int,
        allow_replace: bool = False,
        part_number: int | None = None,
        file_size_bytes: int | None = None,
        quality: str | None = None,
    ) -> Movie | None:
        from app.infrastructure.db.models.translation import EpisodeTranslationModel

        # 1. NO OVERWRITES: Mavjud tarjima ustiga yozmaslik (faqat allow_replace=True bo'lganda ruxsat etiladi)
        part_cond = (
            MovieTranslationModel.part_number.is_(None)
            if part_number is None
            else MovieTranslationModel.part_number == part_number
        )
        stmt = select(MovieTranslationModel).where(
            MovieTranslationModel.movie_id == movie_id,
            MovieTranslationModel.language == language,
            part_cond,
        )
        res = await self.session.execute(stmt)
        existing_tr = res.scalar_one_or_none()
        if not allow_replace and existing_tr and (existing_tr.telegram_file_id or existing_tr.storage_channel_message_id):
            raise ValueError(f"Mavjud kino tarjimasini almashtirish taqiqlangan (No overwrite): movie_id={movie_id}, lang={language}")

        # 2. CROSS-TITLE CHECK: Bir xil telegram_file_id yoki storage_channel_message_id boshqa nomga biriktirilgan bo'lmasligi kerak
        if telegram_file_id:
            other_m_stmt = select(MovieTranslationModel).where(
                MovieTranslationModel.telegram_file_id == telegram_file_id,
                MovieTranslationModel.movie_id != movie_id
            )
            other_m = (await self.session.execute(other_m_stmt)).scalar_one_or_none()
            if other_m:
                raise ValueError(f"Fayl boshqa kinoga biriktirilgan (attached to movie_id={other_m.movie_id}): file_id={telegram_file_id}")

            ep_stmt = select(EpisodeTranslationModel).where(
                EpisodeTranslationModel.telegram_file_id == telegram_file_id
            )
            ep_tr = (await self.session.execute(ep_stmt)).scalar_one_or_none()
            if ep_tr:
                raise ValueError(f"Fayl serial qismiga biriktirilgan (attached to episode_id={ep_tr.episode_id}): file_id={telegram_file_id}")

        if storage_channel_message_id:
            other_msg_stmt = select(MovieTranslationModel).where(
                MovieTranslationModel.storage_channel_message_id == storage_channel_message_id,
                MovieTranslationModel.movie_id != movie_id
            )
            other_msg = (await self.session.execute(other_msg_stmt)).scalar_one_or_none()
            if other_msg:
                raise ValueError(f"Xabar boshqa kinoga biriktirilgan (attached to movie_id={other_msg.movie_id}): msg_id={storage_channel_message_id}")

            ep_msg_stmt = select(EpisodeTranslationModel).where(
                EpisodeTranslationModel.storage_channel_message_id == storage_channel_message_id
            )
            ep_msg_tr = (await self.session.execute(ep_msg_stmt)).scalar_one_or_none()
            if ep_msg_tr:
                raise ValueError(f"Xabar serial qismiga biriktirilgan (attached to episode_id={ep_msg_tr.episode_id}): msg_id={storage_channel_message_id}")

        if existing_tr:
            existing_tr.telegram_file_id = telegram_file_id
            existing_tr.storage_channel_message_id = storage_channel_message_id
            if file_size_bytes is not None:
                existing_tr.file_size_bytes = file_size_bytes
            if quality is not None:
                existing_tr.quality = quality
        else:
            translation = MovieTranslationModel(
                movie_id=movie_id,
                language=language,
                part_number=part_number,
                file_size_bytes=file_size_bytes,
                quality=quality,
                telegram_file_id=telegram_file_id,
                storage_channel_message_id=storage_channel_message_id
            )
            self.session.add(translation)
        await self.session.flush()
        return await self.get_by_id(movie_id)

    async def update_translation(self, translation_id: int, language: str) -> bool:
        model = await self.session.get(MovieTranslationModel, translation_id)
        if not model:
            return False
        model.language = language
        await self.session.flush()
        return True

    async def delete_translation(self, translation_id: int) -> bool:
        model = await self.session.get(MovieTranslationModel, translation_id)
        if not model:
            return False
        await self.session.delete(model)
        await self.session.flush()
        return True
