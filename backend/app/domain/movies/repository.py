"""
Movie repository interface.
"""
from abc import ABC, abstractmethod
from typing import Sequence

from app.domain.movies.entities import Movie


class IMovieRepository(ABC):
    @abstractmethod
    async def create(self, movie: Movie, category_ids: list[int] | None = None, page_ids: list[int] | None = None) -> Movie:
        pass

    @abstractmethod
    async def get_by_id(self, movie_id: int, publish_status: str | None = None) -> Movie | None:
        pass

    @abstractmethod
    async def get_by_code(self, code: str, publish_status: str | None = None) -> Movie | None:
        pass

    @abstractmethod
    async def get_by_source(self, chat_id: int, topic_id: int | None = None) -> Movie | None:
        pass

    @abstractmethod
    async def search_by_title(self, title_query: str, skip: int = 0, limit: int = 20, publish_status: str | None = None) -> tuple[Sequence[Movie], int]:
        """Returns a tuple of (movies, total_count)"""
        pass

    @abstractmethod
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
        exclude_anime: bool = False,
    ) -> tuple[Sequence[Movie], int]:
        """Returns a tuple of (movies, total_count)"""
        pass

    @abstractmethod
    async def update(self, movie: Movie, category_ids: list[int] | None = None, page_ids: list[int] | None = None) -> Movie:
        pass

    @abstractmethod
    async def delete(self, movie_id: int) -> bool:
        pass

    @abstractmethod
    async def add_translation(
        self,
        movie_id: int,
        language: str,
        telegram_file_id: str,
        storage_channel_message_id: int,
        part_number: int | None = None,
        file_size_bytes: int | None = None,
        quality: str | None = None,
    ) -> Movie | None:
        pass

    @abstractmethod
    async def delete_translation(self, translation_id: int) -> bool:
        pass
